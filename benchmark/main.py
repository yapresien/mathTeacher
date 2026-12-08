import base64
import json
import re
from typing import List, Optional
from fastapi import FastAPI, UploadFile, File, Form, HTTPException
from openai import OpenAI
from pydantic import BaseModel
import sympy as sp
from latex2sympy2 import latex2sympy

# ==========================================
# 1. Configuration (Local Ollama Qwen2.5-VL)
# ==========================================
OLLAMA_URL = "http://localhost:11434/v1"
VLM_MODEL = "qwen2.5vl:7b"

client = OpenAI(base_url=OLLAMA_URL, api_key="ollama")
app = FastAPI(title="VCE & AP Calculus Handwriting Validator")

# ==========================================
# 2. API Schemas
# ==========================================
class ExtractedSolution(BaseModel):
    problem_type: str                 # "DIFFERENTIATION", "INTEGRATION", "EQUATION", "SIMPLIFICATION", "ARITHMETIC"
    unsolved_problem_latex: str
    student_steps_latex: List[str]
    final_answer_latex: str
    reference_solution_latex: str

class StepFeedback(BaseModel):
    step_number: int
    latex: str
    valid: bool
    rule_matched: str
    message: str

class GradingReport(BaseModel):
    curriculum: str
    extracted: ExtractedSolution
    step_by_step: List[StepFeedback]
    final_answer_correct: bool
    overall_feedback: str

def safe_json_loads(raw_json_str: str) -> dict:
    # 1. Escape single backslashes before letters matching JSON control escapes (\f, \t, \r, \b, \a)
    fixed = re.sub(r'(?<!\\)\\([ftrba][a-zA-Z]+)', r'\\\\\1', raw_json_str)
    # 2. Escape any remaining invalid single backslashes (e.g. \s in \sin, \c in \cos, \l in \log)
    fixed = re.sub(r'(?<!\\)\\(?![\\/"bfnrtu])', r'\\\\', fixed)
    return json.loads(fixed)

# ==========================================
# 3. Vision Extraction Prompt
# ==========================================
def extract_from_image(image_bytes: bytes, mime_type: str) -> ExtractedSolution:
    b64 = base64.b64encode(image_bytes).decode("utf-8")
    resp = client.chat.completions.create(
        model=VLM_MODEL,
        temperature=0.0,
        response_format={"type": "json_object"},
        messages=[
            {"role": "system", "content": SYSTEM_PROMPT},
            {
                "role": "user",
                "content": [
                    {"type": "image_url", "image_url": {"url": f"data:{mime_type};base64,{b64}"}},
                    {"type": "text", "text": "Extract the unsolved problem, every handwritten step, and the final answer."}
                ]
            }
        ]
    )
    raw = resp.choices[0].message.content.strip()
    match = re.search(r"\{.*\}", raw, flags=re.DOTALL)
    if not match:
        raise ValueError("Failed to extract JSON from vision model.")
    return ExtractedSolution(**json.loads(match.group(0)))

# ==========================================
# 4. VCE / AP Symbolic Validation Engine
# ==========================================
x = sp.Symbol("x")

def normalize_latex(s: str) -> str:
    s = s.replace(r"\left", "").replace(r"\right", "")
    # VCE log_e(x) -> ln(x)
    s = re.sub(r"\\log_\{?e\}?", r"\\ln", s)
    # VCE cis(theta) -> cos(theta) + i*sin(theta)
    s = re.sub(r"\\text\{cis\}\(([^)]+)\)", r"(\\cos(\1) + i\\sin(\1))", s)
    # Clean dx and trailing "+ C"
    s = re.sub(r"\\mathrm\{d\}([a-zA-Z])", r"d\1", s)
    s = re.sub(r"\+\s*[Cc]\s*$", "", s)
    return s.strip()

def parse_sympy(latex_str: str) -> Optional[sp.Basic]:
    try:
        norm = normalize_latex(latex_str)
        # If equation like "f'(x) = 2x" or "y = x^2", take RHS unless solving an equation
        if "=" in norm and not norm.startswith("="):
            parts = norm.split("=")
            if len(parts) == 2 and any(lbl in parts[0] for lbl in ["y", "f", "dx", "dt"]):
                norm = parts[1].strip()
        return latex2sympy(norm)
    except Exception:
        return None

def grade_steps(steps: List[str], problem_type: str) -> List[StepFeedback]:
    parsed = [parse_sympy(s) for s in steps]
    feedback_list = []

    for i, curr in enumerate(parsed):
        if i == 0:
            feedback_list.append(StepFeedback(
                step_number=1, latex=steps[0], valid=True,
                rule_matched="INITIAL_LINE", message="Starting expression."
            ))
            continue

        prev = parsed[i - 1]
        if prev is None or curr is None:
            feedback_list.append(StepFeedback(
                step_number=i + 1, latex=steps[i], valid=False,
                rule_matched="UNPARSED", message="Could not parse step into symbolic math."
            ))
            continue

        try:
            # Handle equations (LHS = RHS)
            if isinstance(prev, sp.Equality) and isinstance(curr, sp.Equality):
                valid = (sp.simplify((prev.lhs - prev.rhs) - (curr.lhs - curr.rhs)) == 0)
                rule = "EQUATION_EQUIVALENCE" if valid else "EQUATION_MISMATCH"
                msg = "Valid equation transformation." if valid else "Equation is not equivalent to previous line."
            # Handle expressions
            elif sp.simplify(prev - curr) == 0:
                valid, rule, msg = True, "ALGEBRAIC_EQUIVALENCE", "Valid simplification/expansion."
            elif sp.simplify(sp.diff(prev, x) - curr) == 0:
                valid, rule, msg = True, "DIFFERENTIATION", "Valid derivative with respect to x."
            elif sp.simplify(sp.diff(curr, x) - prev) == 0:
                valid, rule, msg = True, "INTEGRATION", "Valid antiderivative with respect to x."
            elif problem_type == "ARITHMETIC":
                valid, rule, msg = True, "ARITHMETIC_PARTIAL", "Intermediate arithmetic line."
            else:
                valid, rule, msg = False, "STEP_ERROR", "Step does not follow algebraically or via differentiation/integration."
        except Exception as e:
            valid, rule, msg = False, "EVAL_ERROR", f"Symbolic check failed: {str(e)}"

        feedback_list.append(StepFeedback(
            step_number=i + 1, latex=steps[i], valid=valid, rule_matched=rule, message=msg
        ))

    return feedback_list

def grade_final(student_latex: str, target_latex: str, curriculum: str) -> tuple[bool, str]:
    s_expr = parse_sympy(student_latex)
    t_expr = parse_sympy(target_latex)

    if s_expr is None or t_expr is None:
        return False, "Could not parse final answer into symbolic form."

    try:
        if sp.simplify(s_expr - t_expr) == 0:
            if curriculum.upper() == "VCE" and s_expr.is_Float and not t_expr.is_Float:
                return False, "VCE Rule: Exact value required (surds, pi, or log_e) rather than a decimal."
            return True, "Correct! Exact mathematical match."

        if curriculum.upper() == "AP":
            diff = abs(complex(s_expr.evalf()) - complex(t_expr.evalf()))
            if diff <= 0.0005:
                return True, "Correct! Within AP Calculus 3-decimal-place tolerance."

        return False, f"Incorrect. Expected {target_latex}, got {student_latex}."
    except Exception as e:
        return False, f"Comparison error: {str(e)}"


# ==========================================
# 5. FastAPI Endpoint
# ==========================================
@app.post("/validate", response_model=GradingReport)
async def validate_handwriting(
    image: UploadFile = File(...),
    curriculum: str = Form("VCE"),          # "VCE" or "AP"
    ground_truth_latex: str = Form(None)    # Optional DB ground truth
):
    try:
        img_bytes = await image.read()
        extracted = extract_from_image(img_bytes, image.content_type or "image/jpeg")
        target = ground_truth_latex.strip() if ground_truth_latex else extracted.reference_solution_latex
        steps = grade_steps(extracted.student_steps_latex, extracted.problem_type)
        is_correct, summary = grade_final(extracted.final_answer_latex, target, curriculum)

        return GradingReport(
            curriculum=curriculum.upper(),
            extracted=extracted,
            step_by_step=steps,
            final_answer_correct=is_correct,
            overall_feedback=summary
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


OCR_PROMPT = r"""
Transcribe the math problem and the student's handwritten lines from the image into compact JSON:
{
  "problem_type": "DIFFERENTIATION | INTEGRATION | EQUATION | SIMPLIFICATION | ARITHMETIC",
  "unsolved_problem_latex": "Question in clean LaTeX",
  "student_steps_latex": ["Line 1 LaTeX", "Line 2 LaTeX"],
  "final_answer_latex": "Student final answer LaTeX"
}
Rules:
- Transcribe what the student ACTUALLY wrote, including errors.
- Write trig as \sin, \cos, \tan (never cis unless imaginary i is written).
- Always brace fractions: \frac{dy}{dP}.
"""

SOLVE_AND_HINT_PROMPT = r"""
You are a Grade 12 VCE & AP Calculus tutor.
Given the problem and the student's transcribed steps in LaTeX, return ONLY compact JSON:
{
  "reference_solution_latex": "Exact correct final answer in LaTeX",
  "targeted_hint": "One concise, encouraging sentence pointing out any error (or praising their method if right)."
}
"""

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
            # -------------------------------------------------
            # PART 1: Image Optimization + Fast Vision OCR
            # -------------------------------------------------
            yield sse("status", {"step": 1, "total": 3, "message": "Part 1/3: Transcribing handwriting to LaTeX..."})
            b64_img = await asyncio.to_thread(optimize_image_for_vlm, raw_bytes)

            ocr_resp = await client.chat.completions.create(
                model=VLM_MODEL,
                temperature=0.0,
                max_tokens=800,
                response_format={"type": "json_object"},
                extra_body={"keep_alive": "30m"},
                messages=[
                    {"role": "system", "content": OCR_PROMPT},
                    {
                        "role": "user",
                        "content": [
                            {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b64_img}"}},
                            {"type": "text", "text": "Transcribe the problem and student steps into LaTeX JSON."}
                        ]
                    }
                ]
            )
            ocr_match = re.search(r"\{.*\}", ocr_resp.choices[0].message.content, flags=re.DOTALL)
            ocr_data = safe_json_loads(ocr_match.group(0))

            # Stream Part 1 immediately so the UI renders the problem & student steps right away!
            yield sse("part1_ocr", ocr_data)

            # -------------------------------------------------
            # PART 2: SymPy Step-by-Step Verification
            # -------------------------------------------------
            yield sse("status", {"step": 2, "total": 3, "message": "Part 2/3: Checking calculus steps with SymPy..."})
            steps_eval = evaluate_steps(ocr_data.get("student_steps_latex", []), ocr_data.get("problem_type", "SIMPLIFICATION"))
            yield sse("part2_steps", {"step_by_step": [s.model_dump() for s in steps_eval]})

            # -------------------------------------------------
            # PART 3: Reference Answer + Targeted Hint (Text-Only, Super Fast)
            # -------------------------------------------------
            yield sse("status", {"step": 3, "total": 3, "message": "Part 3/3: Verifying final answer & generating tutor hint..."})
            hint_resp = await client.chat.completions.create(
                model=VLM_MODEL,
                temperature=0.1,
                max_tokens=600,
                response_format={"type": "json_object"},
                extra_body={"keep_alive": "30m"},
                messages=[
                    {"role": "system", "content": SOLVE_AND_HINT_PROMPT},
                    {
                        "role": "user",
                        "content": json.dumps({
                            "curriculum": curriculum,
                            "problem": ocr_data.get("unsolved_problem_latex"),
                            "student_steps": ocr_data.get("student_steps_latex"),
                            "student_final": ocr_data.get("final_answer_latex")
                        })
                    }
                ]
            )
            hint_match = re.search(r"\{.*\}", hint_resp.choices[0].message.content, flags=re.DOTALL)
            hint_data = safe_json_loads(hint_match.group(0))

            is_correct, summary = check_final(
                ocr_data.get("final_answer_latex", ""),
                hint_data.get("reference_solution_latex", ""),
                curriculum
            )

            yield sse("part3_verdict", {
                "final_answer_correct": is_correct,
                "overall_feedback": summary,
                "reference_solution_latex": hint_data.get("reference_solution_latex", ""),
                "targeted_hint": hint_data.get("targeted_hint", "")
            })

        except Exception as e:
            yield sse("error", {"message": str(e)})

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"}
    )
