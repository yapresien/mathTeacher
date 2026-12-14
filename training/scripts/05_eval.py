import argparse
import json
import os
from pathlib import Path
import re
import sys
import time
from typing import Dict, List, Tuple
from openai import OpenAI
import sympy as sp

sys.path.append(str(Path(__file__).resolve().parents[2]))
from app.services.math_validator import parse_sympy, solve_reference_latex
from app.utils.xml_parser import extract_tag
from training.topics import differentiation as diff_topic
from training.topics.base import normalize_vce_log_notation

OLLAMA_URL = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434/v1")
client = OpenAI(base_url=OLLAMA_URL, api_key="ollama")

ACTION_RE = re.compile(
    r"\b(?:find|show|prove|differentiate|determine|calculate|evaluate|state|verify|obtain|deduce|hence|express)\b|\?",
    flags=re.IGNORECASE,
)

# Balanced test matrix: (expected_track, relation, method, marks)
BASE_CASES: List[Tuple[str, str, str, int]] = [
    ("METHODS", "explicit", "power_and_linearity", 2),
    ("METHODS", "explicit", "chain_rule", 2),
    ("METHODS", "explicit", "chain_rule", 3),
    ("METHODS", "explicit", "product_rule", 3),
    ("METHODS", "explicit", "quotient_rule", 3),
    ("METHODS", "explicit", "chain_rule + product_rule", 3),
    ("METHODS", "explicit", "chain_rule + quotient_rule", 4),
    ("METHODS", "explicit", "chain_rule", 4),
    ("METHODS", "explicit", "product_rule", 4),
    ("METHODS", "explicit", "chain_rule + product_rule", 5),
    ("SPECIALIST", "implicit", "implicit_relation", 3),
    ("SPECIALIST", "implicit", "implicit_relation + product_rule", 4),
    ("SPECIALIST", "implicit", "implicit_relation + chain_rule", 4),
    ("SPECIALIST", "parametric", "parametric_derivative", 3),
    ("SPECIALIST", "parametric", "parametric_derivative", 4),
    ("SPECIALIST", "inverse_relation", "reciprocal_derivative_rule", 3),
    ("SPECIALIST", "explicit", "inverse_circular_trig + chain_rule", 3),
    ("SPECIALIST", "explicit", "inverse_circular_trig + quotient_rule", 4),
    ("SPECIALIST", "explicit", "variable_base_and_exponent", 4),
    ("SPECIALIST", "implicit", "coupled_second_order_ode", 5),
]

def _strip_delims(expr: str) -> str:
    cleaned = re.sub(r"\\\(|\\\)|\\\[|\\\]|\$\$|\$", "", expr or "")
    return cleaned.strip()

def _sympy_equivalent(student_ans: str, target_ans: str) -> bool:
    s_expr = parse_sympy(student_ans)
    t_expr = parse_sympy(target_ans)
    if s_expr is None or t_expr is None:
        return False
    try:
        return sp.simplify(s_expr - t_expr) == 0
    except Exception:
        return False

def build_prompts(track: str, relation: str, method: str, marks: int) -> Tuple[str, str]:
    track_rule = diff_topic.build_track_instruction(track, relation, method)
    system_msg = (
        "You are an expert Grade 12 Mathematics teacher and exam writer.\n"
        "Always write natural logarithms as \\log_e(x) and exact values using surds, \\pi, and fractions.\n"
        f"{track_rule}\n"
        "Write ONLY the unsolved question prompt in <text> (1-2 sentences, inline math inside \\( ... \\)).\n"
        "Reply using ONLY <marks>, <text>, <latex>, and <answer> XML tags."
    )
    user_msg = (
        "Topic: Differentiation\n"
        f"Track: {track}\n"
        f"Relation: {relation}\n"
        f"Method: {method}\n"
        f"Marks: {marks}"
    )
    return system_msg, user_msg

def evaluate_case(model: str, idx: int, case: Tuple[str, str, str, int]) -> Dict:
    expected_track, relation, method, marks = case
    sys_msg, usr_msg = build_prompts(expected_track, relation, method, marks)

    t0 = time.perf_counter()
    resp = client.chat.completions.create(
        model=model,
        temperature=0.4,
        max_tokens=500,
        extra_body={"think": False, "options": {"repeat_penalty": 1.25, "frequency_penalty": 0.10}},
        messages=[
            {"role": "system", "content": sys_msg},
            {"role": "user", "content": usr_msg},
        ],
    )
    latency = round(time.perf_counter() - t0, 2)
    raw = resp.choices[0].message.content or ""

    q_text = extract_tag(raw, "text", "").strip()
    q_latex = _strip_delims(extract_tag(raw, "latex", ""))
    ans_latex = _strip_delims(extract_tag(raw, "answer", ""))

    # 1. XML & prompt validity
    has_tags = bool(q_text and (q_latex or "\\(" in q_text) and ans_latex)
    no_placeholder = "question prompt with any inline math" not in q_text.lower()
    has_verb = bool(ACTION_RE.search(q_text))
    xml_ok = has_tags and no_placeholder and has_verb

    # 2. No answer leak in <latex>
    norm_q = re.sub(r"\s+", "", q_latex).lower()
    norm_a = re.sub(r"\s+", "", ans_latex).lower()
    no_leak = not (norm_q and norm_a and (norm_q == norm_a or (len(norm_q) >= 4 and norm_q in norm_a)))

    # 3. VCE notation check (\log_e preferred over \ln)
    notation_ok = "\\ln" not in f"{q_text} {q_latex} {ans_latex}"

    # 4. Track classification check via closed-world allowlist
    cls = diff_topic.classify(
        normalize_vce_log_notation(q_text),
        normalize_vce_log_notation(q_latex),
        normalize_vce_log_notation(ans_latex),
    )
    track_ok = cls.track == expected_track

    # 5. SymPy symbolic derivative check (for pure derivative-function prompts)
    sympy_checked = False
    sympy_ok = None
    pure_deriv = bool(
        re.search(r"\b(?:differentiate|derivative|gradient\s+function|dy/dx|f'\(x\))\b", q_text, flags=re.IGNORECASE)
    )
    has_followup = bool(
        re.search(r"\b(?:at|where|when|point|coordinate|tangent|normal|stationary|turning|maximum|minimum|show|prove)\b|x\s*=", q_text, flags=re.IGNORECASE)
    )
    show_m = re.search(
        r"show\s+that\s+\\\(\s*(?:\\frac\{dy\}\{dx\}|f\'\(x\)|y\')\s*=\s*(.*?)\\\)",
        q_text,
        flags=re.IGNORECASE | re.DOTALL,
    )
    if q_latex and show_m:
        ref = solve_reference_latex(q_latex, "DIFFERENTIATION")
        if ref:
            sympy_checked = True
            sympy_ok = _sympy_equivalent(show_m.group(1), ref)
    elif q_latex and pure_deriv and not has_followup:
        ref = solve_reference_latex(q_latex, "DIFFERENTIATION")
        if ref:
            sympy_checked = True
            sympy_ok = _sympy_equivalent(ans_latex, ref)

    return {
        "case_id": idx,
        "expected_track": expected_track,
        "predicted_track": cls.track,
        "promoted_reasons": cls.promoted_reasons,
        "relation": relation,
        "method": method,
        "requested_marks": marks,
        "latency_s": latency,
        "xml_ok": xml_ok,
        "no_leak": no_leak,
        "notation_ok": notation_ok,
        "track_ok": track_ok,
        "sympy_checked": sympy_checked,
        "sympy_ok": sympy_ok,
        "question_text": q_text,
        "question_latex": q_latex,
        "answer_latex": ans_latex,
    }

def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", default="mathmentor-differentiation:8b")
    parser.add_argument("--repeats", type=int, default=1, help="Multiplier over the 20 base cases (e.g. 2 = 40 cases)")
    parser.add_argument("--output", default="training/artifacts/differentiation/eval_report.jsonl")
    args = parser.parse_args()

    cases = BASE_CASES * max(1, args.repeats)
    out_path = Path(args.output)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    results: List[Dict] = []
    print(f"Running {len(cases)} Differentiation eval cases against '{args.model}'...\n")

    with out_path.open("w", encoding="utf-8") as f:
        for i, case in enumerate(cases, start=1):
            rec = evaluate_case(args.model, i, case)
            results.append(rec)
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
            status = "PASS" if (rec["xml_ok"] and rec["no_leak"] and rec["track_ok"] and rec["sympy_ok"] is not False) else "FAIL"
            print(
                f"[{i:02d}/{len(cases):02d}] {status} | exp={rec['expected_track']:10s} got={rec['predicted_track']:10s} "
                f"| xml={int(rec['xml_ok'])} leak_free={int(rec['no_leak'])} sympy={rec['sympy_ok']} ({rec['latency_s']}s)"
            )

    print("\n=== Differentiation Eval Scorecard ===")
    for bucket in ["METHODS", "SPECIALIST", "OVERALL"]:
        sub = results if bucket == "OVERALL" else [r for r in results if r["expected_track"] == bucket]
        n = len(sub)
        xml_rate = sum(r["xml_ok"] for r in sub) / n * 100
        leak_rate = sum(r["no_leak"] for r in sub) / n * 100
        not_rate = sum(r["notation_ok"] for r in sub) / n * 100
        trk_rate = sum(r["track_ok"] for r in sub) / n * 100
        sym_sub = [r for r in sub if r["sympy_checked"]]
        sym_rate = (sum(bool(r["sympy_ok"]) for r in sym_sub) / len(sym_sub) * 100) if sym_sub else 100.0
        avg_lat = sum(r["latency_s"] for r in sub) / n
        print(
            f"{bucket:10s} (n={n:2d}) | XML: {xml_rate:5.1f}% | No-Leak: {leak_rate:5.1f}% | "
            f"log_e: {not_rate:5.1f}% | Track: {trk_rate:5.1f}% | SymPy ({len(sym_sub)}): {sym_rate:5.1f}% | Avg: {avg_lat:.2f}s"
        )
    print(f"\nDetailed report saved to {out_path}")

if __name__ == "__main__":
    main()
