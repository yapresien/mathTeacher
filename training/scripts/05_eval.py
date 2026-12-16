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
from training.build_vce_dataset import build_system_prompt, build_user_prompt
from training.topics import get_topic_module
from training.topics.base import TopicClassification, normalize_vce_log_notation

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

CASES_BY_TOPIC: Dict[str, List[Tuple[str, str, str, int]]] = {
    "differentiation": BASE_CASES,
    "functions_and_graphs": [
        ("METHODS", "explicit", "domain_and_range", 2),
        ("METHODS", "inverse", "inverse_function", 3),
        ("METHODS", "explicit", "composite_function", 3),
        ("METHODS", "explicit", "asymptotes", 3),
        ("SPECIALIST", "explicit", "complex_numbers", 3),
        ("SPECIALIST", "explicit", "partial_fractions", 4),
        ("SPECIALIST", "implicit_conic", "conic_sections", 4),
    ],
    "exponentials_logs_and_trig": [
        ("METHODS", "exponential", "exponential_equations", 2),
        ("METHODS", "logarithmic", "logarithm_laws", 3),
        ("METHODS", "trigonometric", "circular_functions", 3),
        ("METHODS", "trigonometric", "equation_solving", 3),
        ("SPECIALIST", "inverse_circular", "inverse_circular_trig", 3),
        ("SPECIALIST", "trigonometric", "reciprocal_trig", 3),
        ("SPECIALIST", "trigonometric", "compound_or_double_angle", 4),
        ("SPECIALIST", "trigonometric", "linear_trig_combination", 4),
    ],
    "integration": [
        ("METHODS", "indefinite", "antiderivative", 2),
        ("METHODS", "definite", "definite_integral", 3),
        ("METHODS", "definite", "area_calculation", 3),
        ("METHODS", "definite", "average_value", 3),
        ("SPECIALIST", "indefinite", "integration_by_substitution", 4),
        ("SPECIALIST", "indefinite", "integration_by_parts", 4),
        ("SPECIALIST", "definite", "inverse_circular_integral", 3),
        ("SPECIALIST", "differential_equation", "differential_equation", 4),
    ],
    "probability_and_statistics": [
        ("METHODS", "discrete", "binomial_distribution", 3),
        ("METHODS", "continuous", "continuous_pdf", 3),
        ("METHODS", "continuous", "normal_distribution", 3),
        ("METHODS", "inferential", "statistical_inference", 3),
        ("SPECIALIST", "discrete", "linear_combination_of_rvs", 3),
        ("SPECIALIST", "inferential", "sample_mean_and_clt", 3),
        ("SPECIALIST", "inferential", "confidence_interval_for_mean", 4),
        ("SPECIALIST", "inferential", "hypothesis_testing", 4),
    ],
    "logic_and_proof": [
        ("SPECIALIST", "deductive_proof", "direct_proof", 2),
        ("SPECIALIST", "deductive_proof", "mathematical_induction", 3),
        ("SPECIALIST", "deductive_proof", "proof_by_contrapositive", 3),
        ("SPECIALIST", "deductive_proof", "proof_by_contradiction", 4),
    ],
    "vectors": [
        ("SPECIALIST", "vector_3d", "vector_algebra", 2),
        ("SPECIALIST", "vector_3d", "scalar_product_and_projection", 3),
        ("SPECIALIST", "vector_3d", "vector_product", 3),
        ("SPECIALIST", "vector_function", "vector_calculus", 4),
        ("SPECIALIST", "vector_3d", "lines_and_planes_3d", 4),
    ],
}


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

def build_prompts(
    topic_slug: str, track: str, relation: str, method: str, marks: int
) -> Tuple[str, str]:
    topic_mod = get_topic_module(topic_slug)
    cls = TopicClassification(
        topic=topic_mod.TOPIC_LABEL,
        track=track,
        relation_form=relation,
        rule_composition=method,
        marks=marks,
        promoted_reasons=[],
    )
    return (
        build_system_prompt(topic_slug, track, relation, method),
        build_user_prompt(cls),
    )

def evaluate_case(model: str, idx: int, case: Tuple[str, str, str, int], topic_slug: str = "differentiation") -> Dict:
    expected_track, relation, method, marks = case
    topic_mod = get_topic_module(topic_slug)
    sys_msg, usr_msg = build_prompts(topic_slug, expected_track, relation, method, marks)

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
    cls = topic_mod.classify(
        normalize_vce_log_notation(q_text),
        normalize_vce_log_notation(q_latex),
        normalize_vce_log_notation(ans_latex),
    )
    track_ok = cls.track == expected_track

    # 5. SymPy symbolic check (differentiation reference, or indefinite integration)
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
    if topic_slug == "differentiation" and q_latex and show_m:
        ref = solve_reference_latex(q_latex, "DIFFERENTIATION")
        if ref:
            sympy_checked = True
            sympy_ok = _sympy_equivalent(show_m.group(1), ref)
    elif topic_slug == "differentiation" and q_latex and pure_deriv and not has_followup:
        ref = solve_reference_latex(q_latex, "DIFFERENTIATION")
        if ref:
            sympy_checked = True
            sympy_ok = _sympy_equivalent(ans_latex, ref)
    elif (
        topic_slug == "integration"
        and q_latex
        and "\\int" in q_latex
        and not re.search(r"\\int_\{", q_latex)
    ):
        _m = re.match(r"\s*\\int\s+(.+?)\s*(?:\\,\s*dx|dx)\s*$", q_latex)
        ref = solve_reference_latex(_m.group(1) if _m else q_latex, "INTEGRATION")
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
    parser.add_argument("--topic", default="differentiation")
    parser.add_argument(
        "--model",
        default=None,
        help="Defaults to mathmentor-differentiation:8b for differentiation, else mathmentor-vce:8b-r1-gen-val",
    )
    parser.add_argument("--repeats", type=int, default=1, help="Multiplier over the base cases for the topic")
    parser.add_argument("--output", default=None)
    args = parser.parse_args()

    topic_slug = get_topic_module(args.topic).TOPIC_SLUG
    model = args.model or (
        "mathmentor-differentiation:8b"
        if topic_slug == "differentiation"
        else "mathmentor-vce:8b-r1-gen-val"
    )
    cases = CASES_BY_TOPIC[topic_slug] * max(1, args.repeats)
    out_path = Path(args.output or f"training/artifacts/{topic_slug}/eval_report.jsonl")
    out_path.parent.mkdir(parents=True, exist_ok=True)

    results: List[Dict] = []
    print(f"Running {len(cases)} {topic_slug} eval cases against '{model}'...\n")

    with out_path.open("w", encoding="utf-8") as f:
        for i, case in enumerate(cases, start=1):
            rec = evaluate_case(model, i, case, topic_slug=topic_slug)
            results.append(rec)
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
            status = "PASS" if (rec["xml_ok"] and rec["no_leak"] and rec["track_ok"] and rec["sympy_ok"] is not False) else "FAIL"
            print(
                f"[{i:02d}/{len(cases):02d}] {status} | exp={rec['expected_track']:10s} got={rec['predicted_track']:10s} "
                f"| xml={int(rec['xml_ok'])} leak_free={int(rec['no_leak'])} sympy={rec['sympy_ok']} ({rec['latency_s']}s)"
            )

    print(f"\n=== {topic_slug} Eval Scorecard ===")
    buckets = [b for b in ["METHODS", "SPECIALIST"] if any(r["expected_track"] == b for r in results)]
    for bucket in buckets + ["OVERALL"]:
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
