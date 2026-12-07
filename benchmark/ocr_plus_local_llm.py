import json
import re
import tempfile
import shutil
from typing import List, Optional
from fastapi import FastAPI, UploadFile, File, Form
from openai import OpenAI
from pydantic import BaseModel
from pix2text import Pix2Text
import sympy as sp
from latex2sympy2 import latex2sympy

# ==========================================
# 1. Initialize Local OCR & Local Text LLM
# ==========================================
# Pix2Text runs locally (Apache 2.0 license) to extract raw LaTeX from images
p2t = Pix2Text.from_config()

# Point to your local DeepSeek or Qwen-Coder server (Ollama / LM Studio / vLLM)
LOCAL_LLM_URL = "http://localhost:11434/v1"
LOCAL_LLM_MODEL = "deepseek-r1:latest"  # or "qwen2.5-coder:latest"

llm_client = OpenAI(base_url=LOCAL_LLM_URL, api_key="not-needed")
app = FastAPI(title="VCE & AP Math Validator (OCR + Local LLM + SymPy)")

# ==========================================
# 2. Data Schemas
# ==========================================
class StructuredMath(BaseModel):
    problem_latex: str
    student_steps_latex: List[str]
    final_answer_latex: str
    reference_solution_latex: str

class ValidationOutput(BaseModel):
    raw_ocr_text: str
    structured: StructuredMath
    step_checks: List[dict]
    final_answer_correct: bool
    feedback: str

# ==========================================
# 3. Stage 1: Image -> Raw LaTeX (Pix2Text)
# ==========================================
def extract_raw_latex(image_path: str) -> str:
    # Recognizes mixed printed/handwritten text and math formulas
    result = p2t.recognize(image_path, return_text=True)
    return result

# ==========================================
# 4. Stage 2: Raw OCR -> Clean JSON (DeepSeek / Qwen-Coder)
# ==========================================
LLM_PROMPT = """
You are a Grade 12 VCE (Mathematical Methods & Specialist) and AP Calculus math parser.
Below is raw OCR output (containing text and LaTeX) scanned from a student's handwritten math work.
OCR often introduces minor syntax glitches (e.g., broken braces or split lines).

Clean the LaTeX syntax WITHOUT fixing the student's actual mathematical mistakes, and return ONLY valid JSON:
{
  "problem_latex": "The math problem statement in clean LaTeX",
  "student_steps_latex": ["Step 1 in clean LaTeX", "Step 2 in clean LaTeX"],
  "final_answer_latex": "The student's final answer expression in LaTeX",
  "reference_solution_latex": "The exact correct final answer solved by you in LaTeX"
}

Rules:
- Preserve VCE notation like \\log_e(x) and \\text{cis}(\\theta).
- Do NOT correct errors in the student's math steps—preserve what they actually wrote.
- Output ONLY raw JSON (no <think> tags, no markdown fences).
"""

def parse_with_local_llm(raw_ocr: str) -> StructuredMath:
    response = llm_client.chat.completions.create(
        model=LOCAL_LLM_MODEL,
        temperature=0.0,
        messages=[
            {"role": "system", "content": LLM_PROMPT},
            {"role": "user", "content": f"Raw OCR Output:\n{raw_ocr}"}
        ]
    )
    content = response.choices[0].message.content.strip()
    # Strip DeepSeek <think>...</think> blocks if present
    content = re.sub(r"<think>.*?</think>", "", content, flags=re.DOTALL).strip()
    content = re.sub(r"^```json\s*|\s*```$", "", content, flags=re.MULTILINE).strip()
    return StructuredMath(**json.loads(content))

# ==========================================
# 5. Stage 3: SymPy Deterministic Judge
# ==========================================
x = sp.Symbol("x")

def normalize_latex(s: str) -> str:
    s = s.replace(r"\left", "").replace(r"\right", "")
    s = re.sub(r"\\log_\{?e\}?", r"\\ln", s)
    s = re.sub(r"\\text\{cis\}\(([^)]+)\)", r"(\\cos(\1) + i\\sin(\1))", s)
    s = re.sub(r"\\mathrm\{d\}([a-zA-Z])", r"d\1", s)
    s = re.sub(r"\+\s*[Cc]\s*$", "", s)
    return s.strip()

def to_sympy(latex_str: str) -> Optional[sp.Basic]:
    try:
        norm = normalize_latex(latex_str)
        if "=" in norm:
            norm = norm.split("=")[-1].strip()
        return latex2sympy(norm)
    except Exception:
        return None

def validate_work(data: StructuredMath, curriculum: str, ground_truth: Optional[str]) -> tuple[list, bool, str]:
    parsed_steps = [to_sympy(step) for step in data.student_steps_latex]
    step_checks = []

    for i in range(1, len(parsed_steps)):
        prev, curr = parsed_steps[i - 1], parsed_steps[i]
        if prev is None or curr is None:
            step_checks.append({"step": i + 1, "status": "UNPARSED", "latex": data.student_steps_latex[i]})
            continue

        try:
            if sp.simplify(prev - curr) == 0:
                status = "VALID_ALGEBRA"
            elif sp.simplify(sp.diff(prev, x) - curr) == 0:
                status = "VALID_DERIVATIVE"
            elif sp.simplify(sp.diff(curr, x) - prev) == 0:
                status = "VALID_INTEGRAL"
            else:
                status = "POSSIBLE_ERROR"
        except Exception:
            status = "COMPLEX_STEP"

        step_checks.append({"step": i + 1, "status": status, "latex": data.student_steps_latex[i]})

    target_latex = ground_truth or data.reference_solution_latex
    s_final = to_sympy(data.final_answer_latex)
    t_final = to_sympy(target_latex)

    if s_final is None or t_final is None:
        return step_checks, False, "Could not parse final answer into symbolic expression."

    if sp.simplify(s_final - t_final) == 0:
        if curriculum.upper() == "VCE" and s_final.is_Float and not t_final.is_Float:
            return step_checks, False, "VCE Rule: Exact value required instead of decimal approximation."
        return step_checks, True, "Correct! Exact mathematical match."

    if curriculum.upper() == "AP":
        diff = abs(complex(s_final.evalf()) - complex(t_final.evalf()))
        if diff <= 0.0005:
            return step_checks, True, "Correct! Matches within AP Calculus 3-decimal tolerance."

    return step_checks, False, f"Incorrect. Expected {target_latex}, got {data.final_answer_latex}."

# ==========================================
# 6. FastAPI Endpoint
# ==========================================
@app.post("/validate", response_model=ValidationOutput)
async def validate_endpoint(
    image: UploadFile = File(...),
    curriculum: str = Form("VCE"),
    ground_truth_latex: str = Form(None)
):
    with tempfile.NamedTemporaryFile(delete=False, suffix=".jpg") as tmp:
        shutil.copyfileobj(image.file, tmp)
        tmp_path = tmp.name

    raw_ocr = extract_raw_latex(tmp_path)
    structured = parse_with_local_llm(raw_ocr)
    step_checks, is_correct, feedback = validate_work(
        structured, curriculum, ground_truth_latex if ground_truth_latex else None
    )

    return ValidationOutput(
        raw_ocr_text=raw_ocr,
        structured=structured,
        step_checks=step_checks,
        final_answer_correct=is_correct,
        feedback=feedback
    )


if __name__ == "__main__":
    TEST_IMAGE = "sample_vce_handwriting.jpg"  # Point to your handwritten image

    res_vlm = run_single_step_vlm(TEST_IMAGE, model_name="qwen2.5vl:7b")
    res_two_stage = run_two_stage_ocr_llm(TEST_IMAGE, llm_model="deepseek-r1:14b")

    print(json.dumps([res_vlm, res_two_stage], indent=2))
