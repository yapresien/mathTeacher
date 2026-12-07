import base64
import json
import re
import time
from openai import OpenAI
# from pix2text import Pix2Text
import sympy as sp
from latex2sympy2 import latex2sympy

OLLAMA_URL = "http://localhost:11434/v1"
client = OpenAI(base_url=OLLAMA_URL, api_key="ollama")

# Initialize Pix2Text once for Pipeline B
p2t = Pix2Text.from_config()

PROMPT_TEMPLATE = """
Extract the math problem and the student's handwritten solution into strict JSON.
Return ONLY raw JSON with these exact keys (no markdown fences, no <think> tags):
{
  "problem_latex": "Problem statement in LaTeX",
  "student_steps_latex": ["Step 1 in LaTeX", "Step 2 in LaTeX"],
  "final_answer_latex": "Student's final answer in LaTeX",
  "reference_solution_latex": "Your exact solved final answer in LaTeX"
}
Preserve VCE notation (e.g. \\log_e(x), \\text{cis}(\\theta)) and transcribe what the student actually wrote without fixing their mistakes.
"""

def clean_json_output(raw: str) -> dict:
    no_think = re.sub(r"<think>.*?</think>", "", raw, flags=re.DOTALL).strip()
    no_fences = re.sub(r"^```json\s*|\s*```$", "", no_think, flags=re.MULTILINE).strip()
    return json.loads(no_fences)

def count_sympy_parseable(steps: list[str]) -> str:
    valid = 0
    for s in steps:
        try:
            norm = re.sub(r"\\log_\{?e\}?", r"\\ln", s.replace(r"\left", "").replace(r"\right", ""))
            if "=" in norm:
                norm = norm.split("=")[-1]
            latex2sympy(norm)
            valid += 1
        except Exception:
            pass
    return f"{valid}/{len(steps)} steps parsed cleanly"

# ==========================================
# Pipeline A: Single-Step Native VLM
# ==========================================
def run_single_step_vlm(image_path: str, model_name: str = "qwen2.5vl:7b") -> dict:
    t0 = time.perf_counter()
    with open(image_path, "rb") as f:
        b64 = base64.b64encode(f.read()).decode("utf-8")

    resp = client.chat.completions.create(
        model=model_name,
        temperature=0.0,
        messages=[{
            "role": "user",
            "content": [
                {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b64}"}},
                {"type": "text", "text": PROMPT_TEMPLATE}
            ]
        }]
    )
    elapsed = time.perf_counter() - t0
    parsed = clean_json_output(resp.choices[0].message.content)
    return {
        "pipeline": f"Single-Step VLM ({model_name})",
        "latency_sec": round(elapsed, 2),
        "parse_rate": count_sympy_parseable(parsed.get("student_steps_latex", [])),
        "output": parsed
    }

# ==========================================
# Pipeline B: Two-Stage Pix2Text + DeepSeek
# ==========================================
def run_two_stage_ocr_llm(image_path: str, llm_model: str = "deepseek-r1:latest") -> dict:
    t0 = time.perf_counter()
    raw_ocr = p2t.recognize(image_path, return_text=True)
    t_ocr = time.perf_counter() - t0

    t1 = time.perf_counter()
    resp = client.chat.completions.create(
        model=llm_model,
        temperature=0.0,
        messages=[
            {"role": "system", "content": PROMPT_TEMPLATE},
            {"role": "user", "content": f"Raw OCR text:\n{raw_ocr}"}
        ]
    )
    t_llm = time.perf_counter() - t1
    parsed = clean_json_output(resp.choices[0].message.content)
    return {
        "pipeline": f"Two-Stage (Pix2Text [{t_ocr:.2f}s] + {llm_model} [{t_llm:.2f}s])",
        "latency_sec": round(t_ocr + t_llm, 2),
        "parse_rate": count_sympy_parseable(parsed.get("student_steps_latex", [])),
        "output": parsed
    }

if __name__ == "__main__":
    TEST_IMAGE = "sample_vce_handwriting.jpg"  # Replace with your test photo

    res_vlm = run_single_step_vlm(TEST_IMAGE, "qwen2.5vl:7b")
    res_two_stage = run_two_stage_ocr_llm(TEST_IMAGE, "deepseek-r1:latest")

    print(json.dumps([res_vlm, res_two_stage], indent=2))
