import base64
import json
import re
import time
from openai import OpenAI
from latex2sympy2 import latex2sympy

OLLAMA_URL = "http://localhost:11434/v1"
client = OpenAI(base_url=OLLAMA_URL, api_key="ollama")

EXTRACTION_PROMPT = """
Extract the math problem and the student's handwritten solution into strict JSON.
Return ONLY valid JSON with these exact keys:
{
  "problem_latex": "Problem statement in LaTeX",
  "student_steps_latex": ["Step 1 in LaTeX", "Step 2 in LaTeX"],
  "final_answer_latex": "Student's final answer in LaTeX",
  "reference_solution_latex": "Your exact solved final answer in LaTeX"
}
Preserve VCE notation (e.g. \\log_e(x), \\text{cis}(\\theta)) and transcribe what the student actually wrote without fixing their mistakes.
"""

SOLVER_PROMPT = """
You are a Grade 12 VCE Specialist Maths & AP Calculus BC solver.
Solve the given LaTeX problem and return ONLY valid JSON:
{
  "reference_solution_latex": "Exact final answer in LaTeX"
}
"""

def parse_llm_json(raw: str, label: str) -> dict:
    if not raw or not raw.strip():
        raise ValueError(f"[{label}] Model returned an empty response!")

    # Remove <think>...</think> blocks if present
    cleaned = re.sub(r"<think>.*?</think>", "", raw, flags=re.DOTALL).strip()

    # Extract the outermost JSON object { ... }
    match = re.search(r"\{.*\}", cleaned, flags=re.DOTALL)
    if not match:
        print(f"\n--- RAW OUTPUT FROM {label} ---\n{raw}\n---------------------------\n")
        raise ValueError(f"[{label}] No JSON object found in response.")

    try:
        return json.loads(match.group(0))
    except json.JSONDecodeError as e:
        print(f"\n--- INVALID JSON FROM {label} ---\n{match.group(0)}\n---------------------------\n")
        raise e

def check_sympy_parse(steps: list[str]) -> str:
    ok = 0
    for s in steps:
        try:
            norm = re.sub(r"\\log_\{?e\}?", r"\\ln", s.replace(r"\left", "").replace(r"\right", ""))
            if "=" in norm:
                norm = norm.split("=")[-1]
            latex2sympy(norm)
            ok += 1
        except Exception:
            pass
    return f"{ok}/{len(steps)} steps parsed in SymPy"

def run_benchmark(image_path: str):
    with open(image_path, "rb") as f:
        b64 = base64.b64encode(f.read()).decode("utf-8")

    # 1. Single-Step Qwen2.5-VL (with Ollama JSON mode)
    t0 = time.perf_counter()
    vlm_resp = client.chat.completions.create(
        model="qwen2.5vl:7b",
        temperature=0.0,
        response_format={"type": "json_object"},
        messages=[{
            "role": "user",
            "content": [
                {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b64}"}},
                {"type": "text", "text": EXTRACTION_PROMPT}
            ]
        }]
    )
    t_vlm = time.perf_counter() - t0
    vlm_data = parse_llm_json(vlm_resp.choices[0].message.content, "qwen2.5vl:7b")

    # 2. DeepSeek-R1:14b (Reference Solver)
    t1 = time.perf_counter()
    ds_resp = client.chat.completions.create(
        model="deepseek-r1:14b",
        temperature=0.0,
        response_format={"type": "json_object"},
        messages=[
            {"role": "system", "content": SOLVER_PROMPT},
            {"role": "user", "content": f"Problem: {vlm_data['problem_latex']}"}
        ]
    )
    t_ds = time.perf_counter() - t1
    ds_data = parse_llm_json(ds_resp.choices[0].message.content, "deepseek-r1:14b")

    report = {
        "qwen2.5vl_latency_sec": round(t_vlm, 2),
        "deepseek_r1_14b_latency_sec": round(t_ds, 2),
        "sympy_parse_rate": check_sympy_parse(vlm_data.get("student_steps_latex", [])),
        "extracted_work": vlm_data,
        "deepseek_reference_answer": ds_data.get("reference_solution_latex")
    }
    print(json.dumps(report, indent=2))

if __name__ == "__main__":
    run_benchmark("/home/master/myspace/projects/posFormer/data/M2E/images/99998.jpg")  # Replace with your test image path
