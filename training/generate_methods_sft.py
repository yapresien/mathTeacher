import json
from pathlib import Path
import random
from typing import Dict, List
import sympy as sp
from training.build_vce_dataset import build_staged_datasets

x = sp.Symbol("x", real=True)

def _row(topic: str, text: str, latex: str, answer: str) -> Dict[str, object]:
    return {
        "source": "sympy_vce_methods",
        "topic": topic,
        "track": "METHODS",
        "exam_type": "EXAM_1",
        "question_text": text,
        "question_latex": latex,
        "exact_answer_latex": answer,
    }

def _build_functions_rows(rng: random.Random, n: int) -> List[Dict[str, object]]:
    rows: List[Dict[str, object]] = []
    while len(rows) < n:
        a = rng.choice([2, 3, 4, 5])
        b = rng.choice([1, 2, 3, 5, 7])
        kind = len(rows) % 3
        if kind == 0:
            expr = a * x - b
            inv = sp.simplify((x + b) / a)
            rows.append(
                _row(
                    "functions_and_graphs",
                    rf"Find the rule for the inverse function \(f^{{-1}}(x)\) of \(f(x) = {sp.latex(expr)}\).",
                    rf"f(x) = {sp.latex(expr)}",
                    sp.latex(inv),
                )
            )
        elif kind == 1:
            bound = sp.Rational(a * b, a)
            rad = a * bound - a * x
            rows.append(
                _row(
                    "functions_and_graphs",
                    rf"Find the maximal domain of \(f(x) = \sqrt{{{sp.latex(rad)}}}\).",
                    rf"f(x) = \sqrt{{{sp.latex(rad)}}}",
                    rf"(-\infty, {sp.latex(bound)}]",
                )
            )
        else:
            c = rng.choice([1, 2, 3, 4])
            rows.append(
                _row(
                    "functions_and_graphs",
                    rf"State the equation of the vertical asymptote of \(y = \frac{{{a}}}{{x - {c}}} + {b}\).",
                    rf"y = \frac{{{a}}}{{x - {c}}} + {b}",
                    rf"x = {c}",
                )
            )
    return rows

def _build_exp_log_trig_rows(rng: random.Random, n: int) -> List[Dict[str, object]]:
    rows: List[Dict[str, object]] = []
    while len(rows) < n:
        k = rng.choice([2, 3, 4, 5])
        m = rng.choice([3, 5, 7, 9])
        kind = len(rows) % 3
        if kind == 0:
            ans = sp.log(m) / k
            rows.append(
                _row(
                    "exponentials_logs_and_trig",
                    rf"Solve \(e^{{{k}x}} = {m}\) for \(x\), giving an exact answer.",
                    rf"e^{{{k}x}} = {m}",
                    sp.latex(ans),
                )
            )
        elif kind == 1:
            p = rng.choice([1, 2, 3])
            ans = sp.simplify((sp.exp(p) + m) / k)
            rows.append(
                _row(
                    "exponentials_logs_and_trig",
                    rf"Solve \(\log_e({k}x - {m}) = {p}\) for \(x\), giving an exact answer.",
                    rf"\log_e({k}x - {m}) = {p}",
                    sp.latex(ans),
                )
            )
        else:
            period = sp.simplify(2 * sp.pi / k)
            rows.append(
                _row(
                    "exponentials_logs_and_trig",
                    rf"Find the exact period of \(y = {m}\sin({k}x)\).",
                    rf"y = {m}\sin({k}x)",
                    sp.latex(period),
                )
            )
    return rows

def _build_differentiation_rows(rng: random.Random, n: int) -> List[Dict[str, object]]:
    rows: List[Dict[str, object]] = []
    while len(rows) < n:
        a = rng.choice([2, 3, 4, 5])
        b = rng.choice([2, 3, 4])
        c = rng.choice([1, 2, 3, 5])
        kind = len(rows) % 4
        if kind == 0:
            expr = a * x**b - c * x + 4
            deriv = sp.diff(expr, x)
            rows.append(
                _row(
                    "differentiation",
                    rf"Differentiate \(y = {sp.latex(expr)}\) with respect to \(x\).",
                    rf"y = {sp.latex(expr)}",
                    sp.latex(deriv),
                )
            )
        elif kind == 1:
            expr = sp.exp(a * x) * sp.sin(b * x)
            deriv = sp.factor(sp.diff(expr, x))
            rows.append(
                _row(
                    "differentiation",
                    rf"Differentiate \(f(x) = {sp.latex(expr)}\) with respect to \(x\).",
                    rf"f(x) = {sp.latex(expr)}",
                    sp.latex(deriv),
                )
            )
        elif kind == 2:
            expr = x**b * sp.log(a * x)
            deriv = sp.simplify(sp.diff(expr, x))
            rows.append(
                _row(
                    "differentiation",
                    rf"Differentiate \(y = x^{b}\log_e({a}x)\) with respect to \(x\).",
                    rf"y = x^{b}\log_e({a}x)",
                    sp.latex(deriv),
                )
            )
        else:
            expr = sp.cos(b * x) / (x**2 + c)
            deriv = sp.simplify(sp.diff(expr, x))
            rows.append(
                _row(
                    "differentiation",
                    rf"Differentiate \(y = {sp.latex(expr)}\) with respect to \(x\).",
                    rf"y = {sp.latex(expr)}",
                    sp.latex(deriv),
                )
            )
    return rows

def _build_integration_rows(rng: random.Random, n: int) -> List[Dict[str, object]]:
    rows: List[Dict[str, object]] = []
    while len(rows) < n:
        a = rng.choice([2, 3, 4, 5])
        b = rng.choice([1, 2, 3])
        kind = len(rows) % 3
        if kind == 0:
            expr = a * x**b + b
            anti = sp.integrate(expr, x)
            rows.append(
                _row(
                    "integration",
                    rf"Find an antiderivative of \(f(x) = {sp.latex(expr)}\).",
                    rf"\int ({sp.latex(expr)})\,dx",
                    rf"{sp.latex(anti)} + c",
                )
            )
        elif kind == 1:
            val = sp.simplify(sp.integrate(sp.exp(a * x), (x, 0, b)))
            rows.append(
                _row(
                    "integration",
                    rf"Evaluate \(\int_{{0}}^{{{b}}} e^{{{a}x}}\,dx\), giving an exact answer.",
                    rf"\int_{{0}}^{{{b}}} e^{{{a}x}}\,dx",
                    sp.latex(val),
                )
            )
        else:
            area = sp.simplify(sp.integrate(a * x**2, (x, 0, b)))
            rows.append(
                _row(
                    "integration",
                    rf"Find the exact area bounded by \(y = {a}x^2\), the \(x\)-axis, and \(x = {b}\).",
                    rf"\int_{{0}}^{{{b}}} {a}x^2\,dx",
                    sp.latex(area),
                )
            )
    return rows

def _build_probability_rows(rng: random.Random, n: int) -> List[Dict[str, object]]:
    rows: List[Dict[str, object]] = []
    while len(rows) < n:
        trials = rng.choice([8, 10, 12, 15, 20, 25])
        num = rng.choice([1, 2, 3, 4])
        den = rng.choice([5, 8, 10])
        if num >= den:
            continue
        p = sp.Rational(num, den)
        kind = len(rows) % 2
        if kind == 0:
            mean = sp.simplify(trials * p)
            rows.append(
                _row(
                    "probability_and_statistics",
                    rf"For \(X \sim \operatorname{{Bi}}({trials}, {sp.latex(p)})\), find the exact expected value \(E(X)\).",
                    rf"X \sim \operatorname{{Bi}}({trials}, {sp.latex(p)})",
                    sp.latex(mean),
                )
            )
        else:
            var = sp.simplify(trials * p * (1 - p))
            rows.append(
                _row(
                    "probability_and_statistics",
                    rf"For \(X \sim \operatorname{{Bi}}({trials}, {sp.latex(p)})\), find the exact variance \(\operatorname{{Var}}(X)\).",
                    rf"X \sim \operatorname{{Bi}}({trials}, {sp.latex(p)})",
                    sp.latex(var),
                )
            )
    return rows

def generate_clean_methods_sft(
    out_dir: Path = Path("data/sft"),
    per_topic: int = 80,
    seed: int = 42,
) -> Dict[str, object]:
    """Generate SymPy-exact Methods items and gate them into staged SFT JSONL."""
    rng = random.Random(seed)
    candidates: List[Dict[str, object]] = []
    candidates.extend(_build_functions_rows(rng, per_topic * 2))
    candidates.extend(_build_exp_log_trig_rows(rng, per_topic * 2))
    candidates.extend(_build_differentiation_rows(rng, per_topic * 2))
    candidates.extend(_build_integration_rows(rng, per_topic * 2))
    candidates.extend(_build_probability_rows(rng, per_topic * 2))

    n1, n2, counts = build_staged_datasets(
        candidates,
        out_dir=out_dir,
        max_per_topic_track=per_topic,
        seed=seed,
    )
    return {"stage1_methods": n1, "stage2_mixed": n2, "gated": counts}

if __name__ == "__main__":
    report = generate_clean_methods_sft()
    print(json.dumps(report, indent=2))
