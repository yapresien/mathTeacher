import json
from pathlib import Path
import random
from typing import Dict, List
import sympy as sp
from training.build_vce_dataset import build_staged_datasets
from training.generate_methods_sft import (
    _build_differentiation_rows,
    _build_exp_log_trig_rows,
    _build_functions_rows,
    _build_integration_rows,
    _build_probability_rows,
)

x, y, t = sp.symbols("x y t", real=True)

def _spec_row(topic: str, text: str, latex: str, answer: str) -> Dict[str, object]:
    return {
        "source": "sympy_vce_specialist",
        "topic": topic,
        "track": "SPECIALIST",
        "exam_type": "EXAM_1",
        "question_text": text,
        "question_latex": latex,
        "exact_answer_latex": answer,
    }

def _build_spec_functions_rows(rng: random.Random, n: int) -> List[Dict[str, object]]:
    rows: List[Dict[str, object]] = []
    while len(rows) < n:
        a = rng.choice([2, 3, 4, 5])
        b = rng.choice([1, 2, 3, 4])
        kind = len(rows) % 3
        if kind == 0:
            # Partial fractions over distinct linear factors
            expr = (a * x + b) / ((x - 1) * (x + 2))
            pf = sp.apart(expr, x)
            rows.append(
                _spec_row(
                    "functions_and_graphs",
                    rf"Resolve \({sp.latex(expr)}\) into partial fractions.",
                    sp.latex(expr),
                    sp.latex(pf),
                )
            )
        elif kind == 1:
            # Oblique asymptote of improper rational function
            num = x**2 + a * x + b
            q, _ = sp.div(num, x + 1, domain="QQ")
            rows.append(
                _spec_row(
                    "functions_and_graphs",
                    rf"Find the oblique asymptote of \(y = \frac{{{sp.latex(num)}}}{{x + 1}}\).",
                    rf"y = \frac{{{sp.latex(num)}}}{{x + 1}}",
                    rf"y = {sp.latex(q)}",
                )
            )
        else:
            # Semi-major axis of standard ellipse
            big = max(a, b + 2)
            small = min(a, b)
            rows.append(
                _spec_row(
                    "functions_and_graphs",
                    rf"Find the semi-major axis of the ellipse \(\frac{{x^2}}{{{big**2}}} + \frac{{y^2}}{{{small**2}}} = 1\).",
                    rf"\frac{{x^2}}{{{big**2}}} + \frac{{y^2}}{{{small**2}}} = 1",
                    str(big),
                )
            )
    return rows

def _build_spec_exp_log_trig_rows(rng: random.Random, n: int) -> List[Dict[str, object]]:
    rows: List[Dict[str, object]] = []
    exact_angles = [
        (sp.Rational(1, 2), sp.pi / 6),
        (sp.sqrt(2) / 2, sp.pi / 4),
        (sp.sqrt(3) / 2, sp.pi / 3),
        (-sp.Rational(1, 2), -sp.pi / 6),
        (-sp.sqrt(3) / 2, -sp.pi / 3),
    ]
    while len(rows) < n:
        kind = len(rows) % 2
        if kind == 0:
            val, ang = rng.choice(exact_angles)
            rows.append(
                _spec_row(
                    "exponentials_logs_and_trig",
                    rf"Evaluate \(\arcsin\left({sp.latex(val)}\right)\), giving an exact value in radians.",
                    rf"\arcsin\left({sp.latex(val)}\right)",
                    sp.latex(ang),
                )
            )
        else:
            r_val = rng.choice([2, 3, 4])
            rows.append(
                _spec_row(
                    "exponentials_logs_and_trig",
                    rf"Express \({r_val}\sqrt{{3}}\cos(x) + {r_val}\sin(x)\) in the form \(R\cos(x - \alpha)\) with \(R > 0\) and \(0 < \alpha < \frac{{\pi}}{{2}}\).",
                    rf"{r_val}\sqrt{{3}}\cos(x) + {r_val}\sin(x)",
                    rf"{2 * r_val}\cos\left(x - \frac{{\pi}}{{6}}\right)",
                )
            )
    return rows

def _build_spec_differentiation_rows(rng: random.Random, n: int) -> List[Dict[str, object]]:
    rows: List[Dict[str, object]] = []
    while len(rows) < n:
        a = rng.choice([2, 3, 4, 5])
        b = rng.choice([2, 3, 4])
        kind = len(rows) % 3
        if kind == 0:
            expr = sp.asin(a * x)
            deriv = sp.simplify(sp.diff(expr, x))
            rows.append(
                _spec_row(
                    "differentiation",
                    rf"Differentiate \(y = \sin^{{-1}}({a}x)\) with respect to \(x\).",
                    rf"y = \sin^{{-1}}({a}x)",
                    sp.latex(deriv),
                )
            )
        elif kind == 1:
            c = rng.choice([5, 7, 9, 11])
            dydx = sp.simplify(-(2 * x + y) / (x + b * y ** (b - 1)))
            rows.append(
                _spec_row(
                    "differentiation",
                    rf"Find \(\frac{{dy}}{{dx}}\) for the implicit relation \(x^2 + xy + y^{b} = {c}\).",
                    rf"x^2 + xy + y^{b} = {c}",
                    sp.latex(dydx),
                )
            )
        else:
            xt = t**2 + a
            yt = t**3 - b * t
            dydx = sp.simplify(sp.diff(yt, t) / sp.diff(xt, t))
            rows.append(
                _spec_row(
                    "differentiation",
                    rf"Find \(\frac{{dy}}{{dx}}\) in terms of \(t\) for \(x = {sp.latex(xt)}\), \(y = {sp.latex(yt)}\).",
                    rf"x = {sp.latex(xt)}, y = {sp.latex(yt)}",
                    sp.latex(dydx),
                )
            )
    return rows

def _build_spec_integration_rows(rng: random.Random, n: int) -> List[Dict[str, object]]:
    rows: List[Dict[str, object]] = []
    while len(rows) < n:
        a = rng.choice([2, 3, 4])
        b = rng.choice([1, 2, 3])
        kind = len(rows) % 3
        if kind == 0:
            expr = x * sp.exp(a * x)
            anti = sp.simplify(sp.integrate(expr, x))
            rows.append(
                _spec_row(
                    "integration",
                    rf"Evaluate \(\int x e^{{{a}x}}\,dx\) using integration by parts.",
                    rf"\int x e^{{{a}x}}\,dx",
                    rf"{sp.latex(anti)} + c",
                )
            )
        elif kind == 1:
            val = sp.simplify(sp.integrate(1 / (a**2 + x**2), (x, 0, a)))
            rows.append(
                _spec_row(
                    "integration",
                    rf"Evaluate \(\int_{{0}}^{{{a}}} \frac{{1}}{{{a**2} + x^2}}\,dx\), giving an exact value.",
                    rf"\int_{{0}}^{{{a}}} \frac{{1}}{{{a**2} + x^2}}\,dx",
                    sp.latex(val),
                )
            )
        else:
            vol = sp.simplify(sp.pi * sp.integrate((a * x) ** 2, (x, 0, b)))
            rows.append(
                _spec_row(
                    "integration",
                    rf"Find the exact volume of the solid of revolution formed when \(y = {a}x\) is rotated about the \(x\)-axis for \(0 \le x \le {b}\).",
                    rf"\pi \int_{{0}}^{{{b}}} ({a}x)^2\,dx",
                    sp.latex(vol),
                )
            )
    return rows

def _build_spec_probability_rows(rng: random.Random, n: int) -> List[Dict[str, object]]:
    rows: List[Dict[str, object]] = []
    while len(rows) < n:
        a = rng.choice([2, 3, 4])
        b = rng.choice([1, 2, 3])
        vx = rng.choice([2, 4, 5])
        vy = rng.choice([3, 6, 7])
        kind = len(rows) % 2
        if kind == 0:
            total_var = a**2 * vx + b**2 * vy
            rows.append(
                _spec_row(
                    "probability_and_statistics",
                    rf"Given independent random variables \(X\) and \(Y\) with \(\operatorname{{Var}}(X) = {vx}\) and \(\operatorname{{Var}}(Y) = {vy}\), find \(\operatorname{{Var}}({a}X - {b}Y)\).",
                    rf"\operatorname{{Var}}({a}X - {b}Y)",
                    str(total_var),
                )
            )
        else:
            root_n = rng.choice([4, 5, 6, 8, 10])
            sigma = rng.choice([6, 8, 10, 12, 15])
            sd_bar = sp.Rational(sigma, root_n)
            rows.append(
                _spec_row(
                    "probability_and_statistics",
                    rf"By the Central Limit Theorem, find the exact standard deviation of the sample mean \(\bar{{X}}\) for sample size \(n = {root_n**2}\) and \(\sigma = {sigma}\).",
                    r"\bar{X}",
                    sp.latex(sd_bar),
                )
            )
    return rows


def _build_spec_logic_and_proof_rows(rng: random.Random, n: int) -> List[Dict[str, object]]:
    rows: List[Dict[str, object]] = []
    k_sym = sp.Symbol("k", integer=True)
    while len(rows) < n:
        kind = len(rows) % 3
        if kind == 0:
            coeff = rng.choice([2, 3, 4, 5])
            offset = rng.choice([1, 2, 3])
            expr = sp.expand((coeff * k_sym + offset) ** 2 - offset**2)
            factored = sp.factor(expr / coeff)
            rows.append(
                _spec_row(
                    "logic_and_proof",
                    rf"For a direct divisibility proof with \(n = {coeff}k + {offset}\) (\(k \in \mathbb{{Z}}\)), express \(\frac{{n^2 - {offset**2}}}{{{coeff}}}\) in terms of \(k\).",
                    rf"\frac{{({coeff}k + {offset})^2 - {offset**2}}}{{{coeff}}}",
                    sp.latex(factored),
                )
            )
        elif kind == 1:
            m = rng.choice([2, 3, 4, 5])
            n0 = rng.choice([1, 2, 3])
            base_val = m * n0 * (n0 + 1) // 2
            rows.append(
                _spec_row(
                    "logic_and_proof",
                    rf"In a proof by mathematical induction for \(\sum_{{r=1}}^{{n}} {m}r = \frac{{{m}n(n + 1)}}{{2}}\), evaluate the base case at \(n = {n0}\).",
                    rf"\sum_{{r=1}}^{{{n0}}} {m}r",
                    str(base_val),
                )
            )
        else:
            a = rng.choice([3, 5, 7])
            b = rng.choice([2, 4, 6])
            even_expr = sp.expand((2 * k_sym + a) ** 2 + b)
            half_expr = sp.simplify(even_expr / 2)
            rows.append(
                _spec_row(
                    "logic_and_proof",
                    rf"Using the contrapositive with an odd integer \(n = 2k + {a}\) (\(k \in \mathbb{{Z}}\)), write \(\frac{{n^2 + {b}}}{{2}}\) in terms of \(k\).",
                    rf"\frac{{(2k + {a})^2 + {b}}}{{2}}",
                    sp.latex(half_expr),
                )
            )
    return rows

def _build_spec_vectors_rows(rng: random.Random, n: int) -> List[Dict[str, object]]:
    rows: List[Dict[str, object]] = []
    comps = [-3, -2, -1, 1, 2, 3, 4]
    while len(rows) < n:
        kind = len(rows) % 3
        a = sp.Matrix([rng.choice(comps), rng.choice(comps), rng.choice(comps)])
        b = sp.Matrix([rng.choice(comps), rng.choice(comps), rng.choice(comps)])
        if b.norm() == 0:
            continue
        if kind == 0:
            dot_val = a.dot(b)
            rows.append(
                _spec_row(
                    "vectors",
                    rf"Find the dot product of \(\mathbf{{a}} = ({a[0]}, {a[1]}, {a[2]})\) and \(\mathbf{{b}} = ({b[0]}, {b[1]}, {b[2]})\).",
                    rf"({a[0]}, {a[1]}, {a[2]}) \cdot ({b[0]}, {b[1]}, {b[2]})",
                    sp.latex(dot_val),
                )
            )
        elif kind == 1:
            cross_vec = a.cross(b)
            rows.append(
                _spec_row(
                    "vectors",
                    rf"Find the cross product \(\mathbf{{a}} \times \mathbf{{b}}\) for \(\mathbf{{a}} = ({a[0]}, {a[1]}, {a[2]})\) and \(\mathbf{{b}} = ({b[0]}, {b[1]}, {b[2]})\).",
                    rf"({a[0]}, {a[1]}, {a[2]}) \times ({b[0]}, {b[1]}, {b[2]})",
                    rf"({cross_vec[0]}, {cross_vec[1]}, {cross_vec[2]})",
                )
            )
        else:
            scalar_res = sp.simplify(a.dot(b) / b.norm())
            rows.append(
                _spec_row(
                    "vectors",
                    rf"Find the exact scalar resolute of \(\mathbf{{a}} = ({a[0]}, {a[1]}, {a[2]})\) in the direction of \(\mathbf{{b}} = ({b[0]}, {b[1]}, {b[2]})\).",
                    rf"\frac{{\mathbf{{a}} \cdot \mathbf{{b}}}}{{|\mathbf{{b}}|}}",
                    sp.latex(scalar_res),
                )
            )
    return rows

def generate_mixed_vce_sft(
    out_dir: Path = Path("data/sft"),
    per_topic_track: int = 80,
    seed: int = 42,
) -> Dict[str, object]:
    """Generate SymPy-exact Stage 1 (METHODS) and Stage 2 (METHODS + SPECIALIST) datasets."""
    rng = random.Random(seed)
    candidates: List[Dict[str, object]] = []

    for builder in (
        _build_functions_rows,
        _build_exp_log_trig_rows,
        _build_differentiation_rows,
        _build_integration_rows,
        _build_probability_rows,
        _build_spec_functions_rows,
        _build_spec_exp_log_trig_rows,
        _build_spec_differentiation_rows,
        _build_spec_integration_rows,
        _build_spec_probability_rows,
        _build_spec_logic_and_proof_rows,
        _build_spec_vectors_rows,
    ):
        candidates.extend(builder(rng, per_topic_track * 2))

    n1, n2, counts = build_staged_datasets(
        candidates,
        out_dir=out_dir,
        max_per_topic_track=per_topic_track,
        seed=seed,
    )
    return {"stage1_methods": n1, "stage2_mixed": n2, "gated": counts}

if __name__ == "__main__":
    report = generate_mixed_vce_sft()
    print(json.dumps(report, indent=2))
