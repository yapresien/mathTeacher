import base64
import io
import json
import re
import asyncio
from typing import List, Optional
from PIL import Image
from fastapi import FastAPI, UploadFile, File, Form
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.middleware.cors import CORSMiddleware
from openai import AsyncOpenAI
from pydantic import BaseModel
import sympy as sp
from latex2sympy2 import latex2sympy


from fastapi.staticfiles import StaticFiles

# ==========================================
# 1. Local Ollama Async Client
# ==========================================
OLLAMA_URL = "http://localhost:11434/v1"
VLM_MODEL = "qwen2.5vl:7b"

client = AsyncOpenAI(base_url=OLLAMA_URL, api_key="ollama")
app = FastAPI(title="VCE & AP MathTutor Prototype")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

app.mount("/static", StaticFiles(directory="static"), name="static")

# ==========================================
# 2. Data Models
# ==========================================
class WorkedStep(BaseModel):
    explanation: str
    latex: str

class ExtractedSolution(BaseModel):
    problem_type: str
    unsolved_problem_latex: str
    student_steps_latex: List[str]
    final_answer_latex: str
    reference_solution_latex: str
    targeted_hint: str
    worked_solution: List[WorkedStep]

class StepFeedback(BaseModel):
    step_number: int
    latex: str
    valid: bool
    message: str

class StudentReport(BaseModel):
    curriculum: str
    extracted: ExtractedSolution
    step_by_step: List[StepFeedback]
    final_answer_correct: bool
    overall_feedback: str

# ==========================================
# 3. Fast Image Optimization (Cuts VLM Latency 3x-5x)
# ==========================================
def optimize_image_for_vlm(raw_bytes: bytes, max_dim: int = 1536) -> str:
    img = Image.open(io.BytesIO(raw_bytes))
    if img.mode != "RGB":
        img = img.convert("RGB")
    img.thumbnail((max_dim, max_dim), Image.Resampling.LANCZOS)
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=85)
    return base64.b64encode(buf.getvalue()).decode("utf-8")
# ==========================================
# 4. Vision + Hint + Worked Solution Prompt
# ==========================================
SYSTEM_PROMPT = r"""
You are an encouraging Grade 12 VCE (Mathematical Methods & Specialist) and AP Calculus tutor.
Analyze the image containing a math problem and a student's handwritten work.

Return ONLY a valid JSON object with these exact keys:
{
  "problem_type": "DIFFERENTIATION | INTEGRATION | EQUATION | SIMPLIFICATION | ARITHMETIC",
  "unsolved_problem_latex": "ONLY the original question in clean LaTeX",
  "student_steps_latex": ["Line 1 written by student in LaTeX", "Line 2 in LaTeX"],
  "final_answer_latex": "Student's final answer in LaTeX",
  "reference_solution_latex": "Exact correct final answer in LaTeX",
  "targeted_hint": "Short supportive hint pointing to any mistake without giving away the whole solution.",
  "worked_solution": [
    {"explanation": "Brief step explanation", "latex": "Clean standalone LaTeX"}
  ]
}
Rules:
- Transcribe what the student ACTUALLY wrote, including any errors.
- Keep VCE notation (e.g. \log_e(x)) accurate.
- Standard trigonometric functions must be written as \sin, \cos, \tan. NEVER output \operatorname{cis} or cis unless complex numbers involving the imaginary unit i are explicitly written on the page.
- Always write fractions with braces: \frac{dy}{dP}, never \frac dydP.
- Keep worked_solution concise (2-4 clear steps).

"""

def safe_json_loads(raw_json_str: str) -> dict:
    # Escape single backslashes before letters matching JSON control escapes (\f, \t, \r, \b, \a)
    fixed = re.sub(r'(?<!\\)\\([ftrba][a-zA-Z]+)', r'\\\\\1', raw_json_str)
    # Escape any remaining invalid single backslashes (e.g. \s in \sin, \c in \cos, \l in \log)
    fixed = re.sub(r'(?<!\\)\\(?![\\/"bfnrtu])', r'\\\\', fixed)
    return json.loads(fixed)

# ==========================================
# 5. SymPy Validation Logic
# ==========================================
x = sp.Symbol("x")

def normalize_latex(s: str) -> str:
    s = s.replace(r"\left", "").replace(r"\right", "")
    s = re.sub(r"\\log_\{?e\}?", r"\\ln", s)
    s = re.sub(r"\\(?:text|operatorname)\{cis\}\(([^)]+)\)", r"(\\cos(\1) + i\\sin(\1))", s)
    s = re.sub(r"\\mathrm\{d\}([a-zA-Z])", r"d\1", s)
    s = re.sub(r"\+\s*[Cc]\s*$", "", s)
    return s.strip()


def parse_sympy(latex_str: str) -> Optional[sp.Basic]:
    try:
        norm = normalize_latex(latex_str)
        if "=" in norm and not norm.startswith("="):
            parts = norm.split("=")
            if len(parts) == 2 and any(lbl in parts[0] for lbl in ["y", "f", "dx", "dt"]):
                norm = parts[1].strip()
        return latex2sympy(norm)
    except Exception:
        return None

def evaluate_steps(steps: List[str], problem_type: str) -> List[StepFeedback]:
    parsed = [parse_sympy(s) for s in steps]
    out = []
    for i, curr in enumerate(parsed):
        if i == 0:
            out.append(StepFeedback(step_number=1, latex=steps[0], valid=True, message="Starting line"))
            continue
        prev = parsed[i - 1]
        if prev is None or curr is None:
            out.append(StepFeedback(step_number=i + 1, latex=steps[i], valid=True, message="Notation step"))
            continue
        try:
            if isinstance(prev, sp.Equality) and isinstance(curr, sp.Equality):
                ok = sp.simplify((prev.lhs - prev.rhs) - (curr.lhs - curr.rhs)) == 0
                msg = "Valid equation step" if ok else "Check equation balance"
            elif sp.simplify(prev - curr) == 0:
                ok, msg = True, "Valid simplification"
            elif sp.simplify(sp.diff(prev, x) - curr) == 0:
                ok, msg = True, "Valid differentiation"
            elif sp.simplify(sp.diff(curr, x) - prev) == 0:
                ok, msg = True, "Valid integration"
            elif problem_type == "ARITHMETIC":
                ok, msg = True, "Intermediate calculation"
            else:
                ok, msg = False, "Check this step — possible algebra or calculus slip"
        except Exception:
            ok, msg = True, "Symbolic transition"
        out.append(StepFeedback(step_number=i + 1, latex=steps[i], valid=ok, message=msg))
    return out

def check_final(student_latex: str, target_latex: str, curriculum: str) -> tuple[bool, str]:
    s_expr = parse_sympy(student_latex)
    t_expr = parse_sympy(target_latex)
    if s_expr is None or t_expr is None:
        return False, "Compare your final line with the worked solution below."
    try:
        if sp.simplify(s_expr - t_expr) == 0:
            if curriculum.upper() == "VCE" and s_expr.is_Float and not t_expr.is_Float:
                return False, "Almost! VCE requires an exact value (surds, π, or log_e) rather than a decimal."
            return True, "Spot on! Your final answer is mathematically exact."
        if curriculum.upper() == "AP":
            if abs(complex(s_expr.evalf()) - complex(t_expr.evalf())) <= 0.0005:
                return True, "Correct! Matches within AP Calculus 3-decimal-place accuracy."
        return False, "Not quite there yet — check the hint below to spot where it went off track."
    except Exception:
        return False, "Check the hint and worked solution below."

# ==========================================
# 6. Routes (UI + Live Streaming Validation)
# ==========================================
@app.get("/")
async def serve_ui():
    return FileResponse("index.html")

@app.post("/validate-stream")
async def validate_stream(
    image: UploadFile = File(...),
    curriculum: str = Form("VCE")
):
    raw_bytes = await image.read()

    async def event_generator():
        def sse(event_type: str, payload: dict) -> str:
            return f"event: {event_type}\ndata: {json.dumps(payload)}\n\n"

        try:
            # Stage 1: Resize & compress image
            yield sse("status", {"step": 1, "total": 3, "message": "Compressing & optimizing handwriting photo..."})
            await asyncio.sleep(0.05)
            b64_img = await asyncio.to_thread(optimize_image_for_vlm, raw_bytes)

            # Stage 2: Call local Qwen2.5-VL asynchronously
            yield sse("status", {"step": 2, "total": 3, "message": "Reading handwriting & generating hints with Qwen2.5-VL..."})
            resp = await client.chat.completions.create(
                model=VLM_MODEL,
                temperature=0.1,
                response_format={"type": "json_object"},
                messages=[
                    {"role": "system", "content": SYSTEM_PROMPT},
                    {
                        "role": "user",
                        "content": [
                            {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b64_img}"}},
                            {"type": "text", "text": f"Curriculum: {curriculum}. Transcribe work, give a hint, and provide a worked solution."}
                        ]
                    }
                ]
            )
            raw_text = resp.choices[0].message.content.strip()
            match = re.search(r"\{.*\}", raw_text, flags=re.DOTALL)
            if not match:
                raise ValueError("Model returned invalid JSON format.")
            extracted = ExtractedSolution(**safe_json_loads(match.group(0))) 

            # Stage 3: SymPy deterministic verification
            yield sse("status", {"step": 3, "total": 3, "message": "Verifying calculus & algebra steps with SymPy..."})
            await asyncio.sleep(0.05)
            steps = evaluate_steps(extracted.student_steps_latex, extracted.problem_type)
            is_correct, summary = check_final(extracted.final_answer_latex, extracted.reference_solution_latex, curriculum)

            report = StudentReport(
                curriculum=curriculum.upper(),
                extracted=extracted,
                step_by_step=steps,
                final_answer_correct=is_correct,
                overall_feedback=summary
            )
            yield sse("complete", report.model_dump())

        except Exception as e:
            yield sse("error", {"message": str(e)})

    return StreamingResponse(event_generator(), media_type="text/event-stream")
