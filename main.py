import asyncio
import base64
import io
import json
import re
from typing import List, Optional
from PIL import Image, ImageOps, ImageChops
from fastapi import FastAPI, UploadFile, File, Form
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.cors import CORSMiddleware
from openai import AsyncOpenAI
from pydantic import BaseModel
import sympy as sp
from latex2sympy2 import latex2sympy

# ==========================================
# 1. Configuration (Local Ollama Qwen2.5-VL)
# ==========================================
OLLAMA_URL = "http://localhost:11434/v1"
VLM_MODEL = "qwen2.5vl:7b"

client = AsyncOpenAI(base_url=OLLAMA_URL, api_key="ollama")
app = FastAPI(title="MathMentor AI — VCE & AP Calculus Validator")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

app.mount("/static", StaticFiles(directory="static"), name="static")

@app.middleware("http")
async def no_cache_dev(request, call_next):
    response = await call_next(request)
    if request.url.path == "/" or request.url.path.startswith("/static"):
        response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
    return response

# ==========================================
# 2. Data Schemas
# ==========================================
class StepFeedback(BaseModel):
    step_number: int
    latex: str
    valid: bool
    message: str

class WorkedStep(BaseModel):
    explanation: str
    latex: str

class WorkedSolutionResponse(BaseModel):
    worked_solution: List[WorkedStep]

# ==========================================
# 3. Helpers (XML Tag Extraction & Auto-Crop)
# ==========================================
def extract_tag(text: str, tag: str, default: str = "") -> str:
    m = re.search(rf"<{tag}>(.*?)</{tag}>", text, flags=re.DOTALL | re.IGNORECASE)
    return m.group(1).strip() if m else default

def extract_all_tags(text: str, tag: str) -> List[str]:
    return [m.strip() for m in re.findall(rf"<{tag}>(.*?)</{tag}>", text, flags=re.DOTALL | re.IGNORECASE) if m.strip()]

def optimize_image_for_vlm(raw_bytes: bytes, max_dim: int = 896) -> str:
    img = Image.open(io.BytesIO(raw_bytes))
    img = ImageOps.exif_transpose(img).convert("RGB")

    # Auto-crop empty paper margins around handwriting
    bg = Image.new("RGB", img.size, img.getpixel((0, 0)))
    diff = ImageChops.difference(img, bg)
    bbox = diff.getbbox()
    if bbox:
        pad = 30
        left = max(0, bbox[0] - pad)
        top = max(0, bbox[1] - pad)
        right = min(img.width, bbox[2] + pad)
        bottom = min(img.height, bbox[3] + pad)
        img = img.crop((left, top, right, bottom))

    img.thumbnail((max_dim, max_dim), Image.Resampling.LANCZOS)
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=82)
    return base64.b64encode(buf.getvalue()).decode("utf-8")

# ==========================================
# 4. XML-Tagged Prompts (Zero JSON Escaping Issues)
# ==========================================
OCR_PROMPT = r"""
Transcribe the math problem and the student's handwritten lines from the image using ONLY these exact XML tags (no JSON, no markdown):

<type>DIFFERENTIATION</type>
<problem>ONLY the original question in clean LaTeX</problem>
<step>First handwritten line in LaTeX</step>
<step>Second handwritten line in LaTeX</step>
<final>Student's final answer in LaTeX</final>

Rules:
- Use one <step>...</step> tag per handwritten line.
- Transcribe what the student ACTUALLY wrote, including errors.
- Write trig as \sin, \cos, \tan (never cis unless imaginary i is explicitly written).
- Always brace fractions: \frac{dy}{dP}.
"""

SOLVE_AND_HINT_PROMPT = r"""
You are a Grade 12 VCE & AP Calculus tutor.
Given the problem and the student's steps, reply using ONLY these exact XML tags (no JSON):

<answer>Exact correct final answer in LaTeX</answer>
<hint>One concise, encouraging sentence pointing out any error (or praising their method if right).</hint>
"""

WORKED_SOLUTION_PROMPT = r"""
Solve the Grade 12 math problem step-by-step using ONLY these exact XML tags (maximum 4 steps, no JSON):

<worked_step>
<exp>Short explanation of this step</exp>
<latex>Clean standalone LaTeX</latex>
</worked_step>
"""

# ==========================================
# 5. VCE & AP SymPy Validation Engine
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
# 6. Endpoints (UI, 3-Chunk Stream & On-Demand Solution)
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
            # PART 1: Fast Vision OCR -> XML Tags
            yield sse("status", {"step": 1, "total": 3, "message": "Part 1/3: Transcribing handwriting to LaTeX..."})
            b64_img = await asyncio.to_thread(optimize_image_for_vlm, raw_bytes)

            ocr_resp = await client.chat.completions.create(
                model=VLM_MODEL,
                temperature=0.0,
                max_tokens=600,
                extra_body={"keep_alive": "30m", "options": {"repeat_penalty": 1.15}},
                messages=[
                    {"role": "system", "content": OCR_PROMPT},
                    {
                        "role": "user",
                        "content": [
                            {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b64_img}"}},
                            {"type": "text", "text": "Transcribe the problem and each handwritten line."}
                        ]
                    }
                ]
            )
            ocr_raw = ocr_resp.choices[0].message.content or ""
            ocr_data = {
                "problem_type": extract_tag(ocr_raw, "type", "SIMPLIFICATION").upper(),
                "unsolved_problem_latex": extract_tag(ocr_raw, "problem"),
                "student_steps_latex": extract_all_tags(ocr_raw, "step"),
                "final_answer_latex": extract_tag(ocr_raw, "final"),
            }
            if not ocr_data["final_answer_latex"] and ocr_data["student_steps_latex"]:
                ocr_data["final_answer_latex"] = ocr_data["student_steps_latex"][-1]

            yield sse("part1_ocr", ocr_data)

            # PART 2: SymPy Step-by-Step Verification
            # PART 2: SymPy Step-by-Step Verification
            yield sse("status", {"step": 2, "total": 3, "message": "Part 2/3: Checking calculus steps with SymPy..."})
            steps_eval = evaluate_steps(ocr_data["student_steps_latex"], ocr_data["problem_type"])
            yield sse("part2_steps", {"step_by_step": [s.model_dump() for s in steps_eval]})

            # PART 3: Reference Answer + Targeted Hint (Text-Only)
            yield sse("status", {"step": 3, "total": 3, "message": "Part 3/3: Verifying final answer & generating tutor hint..."})
            hint_resp = await client.chat.completions.create(
                model=VLM_MODEL,
                temperature=0.1,
                max_tokens=400,
                extra_body={"keep_alive": "30m", "options": {"repeat_penalty": 1.15}},
                messages=[
                    {"role": "system", "content": SOLVE_AND_HINT_PROMPT},
                    {
                        "role": "user",
                        "content": (
                            f"Curriculum: {curriculum}\n"
                            f"Problem: {ocr_data['unsolved_problem_latex']}\n"
                            f"Student steps: {ocr_data['student_steps_latex']}\n"
                            f"Student final: {ocr_data['final_answer_latex']}"
                        )
                    }
                ]
            )
            hint_raw = hint_resp.choices[0].message.content or ""
            ref_ans = extract_tag(hint_raw, "answer")
            tutor_hint = extract_tag(hint_raw, "hint", "Check your algebraic and calculus steps carefully.")

            is_correct, summary = check_final(ocr_data["final_answer_latex"], ref_ans, curriculum)

            yield sse("part3_verdict", {
                "final_answer_correct": is_correct,
                "overall_feedback": summary,
                "reference_solution_latex": ref_ans,
                "targeted_hint": tutor_hint
            })

        except Exception as e:
            yield sse("error", {"message": str(e)})

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"}
    )

@app.post("/worked-solution", response_model=WorkedSolutionResponse)
async def get_worked_solution(
    problem_latex: str = Form(...),
    curriculum: str = Form("VCE")
):
    resp = await client.chat.completions.create(
        model=VLM_MODEL,
        temperature=0.1,
        max_tokens=800,
        extra_body={"keep_alive": "30m", "options": {"repeat_penalty": 1.15}},
        messages=[
            {"role": "system", "content": WORKED_SOLUTION_PROMPT},
            {"role": "user", "content": f"Curriculum: {curriculum}. Problem: {problem_latex}"}
        ]
    )
    raw = resp.choices[0].message.content or ""
    blocks = extract_all_tags(raw, "worked_step") or extract_all_tags(raw, "step")
    steps = []
    for i, b in enumerate(blocks):
        exp = extract_tag(b, "exp") or extract_tag(b, "explanation") or f"Step {i+1}"
        ltx = extract_tag(b, "latex") or b
        if ltx:
            steps.append(WorkedStep(explanation=exp, latex=ltx))

    if not steps:
        print("\n=== RAW WORKED SOLUTION OUTPUT ===\n", raw, "\n==================================\n")
    return WorkedSolutionResponse(worked_solution=steps)
