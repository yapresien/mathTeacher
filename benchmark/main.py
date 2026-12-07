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

# ==========================================
# 3. Vision Extraction Prompt
# ==========================================
SYSTEM_PROMPT = """
You are an expert Grade 12 VCE (Mathematical Methods & Specialist) and AP Calculus handwriting parser.
Analyze the uploaded image containing a math problem and a student's handwritten solution.

Return ONLY a valid JSON object with these exact keys:
{
  "problem_type": "One of: DIFFERENTIATION, INTEGRATION, EQUATION, SIMPLIFICATION, ARITHMETIC",
  "unsolved_problem_latex": "ONLY the original question/problem statement in LaTeX (do NOT include the student's answer here)",
  "student_steps_latex": ["Line 1 written by student in LaTeX", "Line 2 written by student in LaTeX"],
  "final_answer_latex": "The student's final answer expression in LaTeX",
  "reference_solution_latex": "The exact correct final answer solved by you in LaTeX"
}

Strict Rules:
- Preserve VCE notation accurately: \\log_e(x), \\text{cis}(\\theta), \\frac{dy}{dx}, f'(x).
- Transcribe what the student ACTUALLY wrote, including any algebraic or sign mistakes. Do NOT auto-correct their work.
- Keep unsolved_problem_latex strictly limited to the question prompt.
"""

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
