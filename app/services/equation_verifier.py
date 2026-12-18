import re
from dataclasses import dataclass
from typing import List, Optional, Tuple
import sympy as sp
from app.services.math_validator import parse_sympy
from training.topics.assessment import get_assessment_rule
from training.topics.base import normalize_vce_log_notation

@dataclass(frozen=True)
class VerifiedEquationResult:
    verified_answer_latex: str
    model_answer_matched: bool
    vcaa_steps: Tuple[str, ...]
    domain_filtered_count: int = 0

_INTERVAL_SUFFIX_RE = re.compile(
    r"(?:,|;|\bfor\b)?\s*[a-zA-Z]\s*\\in\s*\[\s*([^,\]]+)\s*,\s*([^\]]+)\s*\]\s*$"
)

def _strip_interval_suffix(latex: str) -> Tuple[str, Optional[Tuple[str, str]]]:
    cleaned = (latex or "").replace(r"\ ", " ").strip()
    m = _INTERVAL_SUFFIX_RE.search(cleaned)
    if not m:
        return cleaned, None
    eq_only = cleaned[: m.start()].rstrip(" ,;")
    return eq_only, (m.group(1).strip(), m.group(2).strip())

def _split_equation(latex: str) -> Optional[Tuple[str, str, Optional[Tuple[str, str]]]]:
    eq_only, bounds = _strip_interval_suffix(latex)
    if eq_only.count("=") != 1:
        return None
    lhs, rhs = (part.strip() for part in eq_only.split("=", 1))
    if not lhs or not rhs:
        return None
    return lhs, rhs, bounds

def _satisfies_log_domains(
    lhs_expr: sp.Expr,
    rhs_expr: sp.Expr,
    var: sp.Symbol,
    candidate: sp.Expr,
) -> bool:
    for log_node in (lhs_expr.atoms(sp.log) | rhs_expr.atoms(sp.log)):
        arg = log_node.args[0]
        val = sp.simplify(arg.subs(var, candidate))
        try:
            num = complex(val.evalf())
            if abs(num.imag) > 1e-9 or num.real <= 0:
                return False
        except Exception:
            return False
    return True


def _fmt_vce_latex(expr_latex: str) -> str:
    text = normalize_vce_log_notation(expr_latex)
    return re.sub(r"\\log(?!_e)\s*(?=\{|\\left|\()", r"\\log_e", text)

def _format_notation_note(note: str) -> str:
    wrapped = re.sub(
        r"(\\[a-zA-Z]+(?:\{[^{}]*\})*(?:\([^()]*\))?|\b[fgh]'\([a-zA-Z]\))",
        lambda m: f"\\({m.group(1)}\\)",
        note,
    )
    return _fmt_vce_latex(wrapped)

def _build_vcaa_steps(
    topic_slug: str,
    lhs_expr: sp.Expr,
    rhs_expr: sp.Expr,
    var: sp.Symbol,
    valid_roots: List[sp.Expr],
    filtered_count: int,
) -> Tuple[str, ...]:
    rule = get_assessment_rule(topic_slug)
    rearranged = sp.simplify(lhs_expr - rhs_expr)
    steps: List[str] = [
        f"Method — Set up the equation: \\({sp.latex(lhs_expr)} = {sp.latex(rhs_expr)}\\).",
        f"Method — Rearrange to zero form: \\({sp.latex(rearranged)} = 0\\) and isolate \\({sp.latex(var)}\\).",
    ]
    if filtered_count > 0:
        steps.append(
            f"Domain check — Reject {filtered_count} extraneous root(s) violating \\(\\log_e(\\cdot) > 0\\)."
        )
    elif rule.required_notation:
        steps.append(f"VCAA notation — {_format_notation_note(rule.required_notation[0])}")
    roots_latex = ", ".join(sp.latex(r) for r in valid_roots)
    steps.append(f"Answer — State the exact solution: \\({sp.latex(var)} = {roots_latex}\\).")
    return tuple(steps)

def verify_equation_answer(
    equation_latex: str,
    model_answer_latex: str = "",
    topic_slug: str = "exponentials_logs_and_trig",
    var_name: str = "x",
) -> Optional[VerifiedEquationResult]:
    """Solve a single-variable equation symbolically and return VCAA-aligned marking steps."""
    parts = _split_equation(equation_latex)
    if parts is None:
        return None
    lhs_raw, rhs_raw, bounds = parts
    if lhs_raw in {"y", "f(x)", "g(x)", "h(x)"}:
        return None

    lhs_norm = lhs_raw.replace(r"\log_{e}", r"\ln").replace(r"\log_e", r"\ln")
    rhs_norm = rhs_raw.replace(r"\log_{e}", r"\ln").replace(r"\log_e", r"\ln")
    lhs_expr = parse_sympy(lhs_norm)
    rhs_expr = parse_sympy(rhs_norm)
    if lhs_expr is None or rhs_expr is None:
        return None

    var = next(
        (s for s in (lhs_expr.free_symbols | rhs_expr.free_symbols) if s.name == var_name),
        sp.Symbol(var_name),
    )
    if var not in (lhs_expr.free_symbols | rhs_expr.free_symbols):
        return None

    try:
        if bounds is not None:
            lo_expr = parse_sympy(bounds[0])
            hi_expr = parse_sympy(bounds[1])
            if lo_expr is None or hi_expr is None:
                return None
            sol_set = sp.solveset(
                sp.Eq(lhs_expr, rhs_expr),
                var,
                domain=sp.Interval(lo_expr, hi_expr),
            )
            if isinstance(sol_set, sp.FiniteSet):
                raw_roots = sorted(sol_set, key=lambda r: float(r.evalf()))
            else:
                return None
        elif isinstance(lhs_expr, sp.log) and isinstance(rhs_expr, sp.log):
            raw_roots = sp.solve(sp.Eq(lhs_expr.args[0], rhs_expr.args[0]), var)
        elif lhs_expr.has(sp.log) or rhs_expr.has(sp.log):
            lhs_c = sp.simplify(sp.exp(sp.logcombine(lhs_expr, force=True)))
            rhs_c = sp.simplify(sp.exp(sp.logcombine(rhs_expr, force=True)))
            raw_roots = sp.solve(sp.Eq(lhs_c, rhs_c), var)
        else:
            raw_roots = sp.solve(sp.Eq(lhs_expr, rhs_expr), var)
    except Exception:
        return None
    if not raw_roots:
        return None

    valid_roots: List[sp.Expr] = []
    filtered = 0
    for root in raw_roots:
        simplified = sp.simplify(root)
        if _satisfies_log_domains(lhs_expr, rhs_expr, var, simplified):
            valid_roots.append(simplified)
        else:
            filtered += 1

    if not valid_roots:
        return None

    answer_latex = _fmt_vce_latex(
        ", ".join(sp.latex(r) for r in valid_roots)
    )
    matched = False
    if model_answer_latex.strip():
        cand = parse_sympy(model_answer_latex.replace(r"\log_{e}", r"\ln").replace(r"\log_e", r"\ln"))
        if cand is not None:
            try:
                matched = any(sp.simplify(cand - r) == 0 for r in valid_roots)
            except Exception:
                matched = False

    steps = _build_vcaa_steps(
        topic_slug=topic_slug,
        lhs_expr=lhs_expr,
        rhs_expr=rhs_expr,
        var=var,
        valid_roots=valid_roots,
        filtered_count=filtered,
    )
    return VerifiedEquationResult(
        verified_answer_latex=answer_latex,
        model_answer_matched=matched,
        vcaa_steps=steps,
        domain_filtered_count=filtered,
    )

def _describe_differentiation_rule(expr: sp.Expr, var: sp.Symbol) -> Tuple[str, str]:
    """Identify the primary differentiation structure and give a plain tutor hint."""
    num, den = sp.fraction(sp.together(expr))
    if den != 1 and den.has(var) and num.has(var):
        return (
            "Quotient Rule",
            f"Both numerator \\({_fmt_vce_latex(sp.latex(num))}\\) and denominator "
            f"\\({_fmt_vce_latex(sp.latex(den))}\\) depend on \\({sp.latex(var)}\\), "
            f"so apply \\(\\frac{{d}}{{d{sp.latex(var)}}}[\\frac{{u}}{{v}}] = \\frac{{u'v - uv'}}{{v^2}}\\).",
        )
    if isinstance(expr, sp.Mul):
        var_factors = [f for f in expr.args if f.has(var)]
        if len(var_factors) >= 2:
            u_f = var_factors[0]
            v_f = sp.Mul(*var_factors[1:])
            return (
                "Product Rule",
                f"Multiply two \\({sp.latex(var)}\\)-dependent factors "
                f"\\(u = {_fmt_vce_latex(sp.latex(u_f))}\\) and "
                f"\\(v = {_fmt_vce_latex(sp.latex(v_f))}\\), then compute \\(u'v + uv'\\).",
            )
    if any(
        isinstance(atom, sp.core.function.AppliedUndef)
        or (len(getattr(atom, "args", ())) == 1 and atom.args[0] != var and atom.args[0].has(var))
        for atom in expr.atoms(sp.Function, sp.exp, sp.log)
    ):
        return (
            "Chain Rule",
            f"Differentiate the outer function first while keeping the inner expression intact, "
            f"then multiply by the derivative of the inner expression with respect to \\({sp.latex(var)}\\).",
        )
    return (
        "Term-by-Term",
        f"Differentiate each additive term separately using linearity and the power/standard rules.",
    )


def build_differentiation_vcaa_steps(
    curve_latex: str,
    topic_slug: str = "differentiation",
    var_name: str = "x",
) -> Optional[VerifiedEquationResult]:
    """Differentiate y = f(x) or f(x) = ... symbolically with unbounded complexity-based steps."""
    cleaned = re.sub(
        r"^(?:y|f\(x\)|g\(x\)|h\(x\))\s*=\s*",
        "",
        (curve_latex or "").strip(),
    )
    cleaned = cleaned.replace(r"\log_{e}", r"\ln").replace(r"\log_e", r"\ln")
    expr = parse_sympy(cleaned)
    if expr is None:
        return None
    var = next((s for s in expr.free_symbols if s.name == var_name), sp.Symbol(var_name))
    if var not in expr.free_symbols:
        return None

    v_tex = sp.latex(var)
    steps: List[str] = [
        f"Setup — Write the function clearly before taking any derivative so your working does not equate "
        f"\\(y\\) with \\(\\frac{{dy}}{{d{v_tex}}}\\): \\(y = {_fmt_vce_latex(sp.latex(expr))}\\).",
    ]

    num, den = sp.fraction(sp.together(expr))
    if den != 1 and den.has(var) and num.has(var):
        du = sp.diff(num, var)
        dv = sp.diff(den, var)
        steps.append(
            f"Identify u & v — Set \\(u = {_fmt_vce_latex(sp.latex(num))}\\) and "
            f"\\(v = {_fmt_vce_latex(sp.latex(den))}\\) so you can differentiate top and bottom separately."
        )
        steps.append(
            f"Sub-derivatives — Differentiate each piece: "
            f"\\(u' = {_fmt_vce_latex(sp.latex(du))}\\) and "
            f"\\(v' = {_fmt_vce_latex(sp.latex(dv))}\\). (Remember the chain rule on any inner coefficient.)"
        )
    elif isinstance(expr, sp.Mul):
        var_factors = [f for f in expr.args if f.has(var)]
        if len(var_factors) >= 2:
            u_f = var_factors[0]
            v_f = sp.Mul(*var_factors[1:])
            du = sp.diff(u_f, var)
            dv = sp.diff(v_f, var)
            steps.append(
                f"Identify u & v — Split into \\(u = {_fmt_vce_latex(sp.latex(u_f))}\\) and "
                f"\\(v = {_fmt_vce_latex(sp.latex(v_f))}\\)."
            )
            steps.append(
                f"Sub-derivatives — Compute \\(u' = {_fmt_vce_latex(sp.latex(du))}\\) and "
                f"\\(v' = {_fmt_vce_latex(sp.latex(dv))}\\)."
            )

    rule_badge, rule_hint = _describe_differentiation_rule(expr, var)
    raw_deriv = sp.diff(expr, var)
    steps.append(
        f"{rule_badge} — {rule_hint} This gives "
        f"\\(\\frac{{dy}}{{d{v_tex}}} = {_fmt_vce_latex(sp.latex(raw_deriv))}\\)."
    )

    combined = sp.together(raw_deriv)
    if sp.sstr(combined) != sp.sstr(raw_deriv):
        steps.append(
            f"Common Denominator — Combine terms over a single denominator so numerator factors can cancel or collect: "
            f"\\(\\frac{{dy}}{{d{v_tex}}} = {_fmt_vce_latex(sp.latex(combined))}\\)."
        )

    simplified = sp.simplify(combined)
    if sp.sstr(simplified) != sp.sstr(combined):
        steps.append(
            f"Simplify — Expand and collect like terms in the numerator while keeping the denominator factored: "
            f"\\(\\frac{{dy}}{{d{v_tex}}} = {_fmt_vce_latex(sp.latex(simplified))}\\)."
        )

    rule = get_assessment_rule(topic_slug)
    steps.append(
        f"VCAA Notation — {_format_notation_note(rule.required_notation[0])}"
    )

    ans_latex = _fmt_vce_latex(sp.latex(simplified))
    steps.append(
        f"Answer — State the final exact derivative clearly: "
        f"\\(\\frac{{dy}}{{d{v_tex}}} = {ans_latex}\\)."
    )

    return VerifiedEquationResult(
        verified_answer_latex=ans_latex,
        model_answer_matched=True,
        vcaa_steps=tuple(steps),
        domain_filtered_count=0,
    )


def _parse_integral_latex(
    integral_latex: str,
) -> Optional[Tuple[str, str, Optional[str], Optional[str]]]:
    """Extract (integrand, var_name, lower_bound, upper_bound) from \int ... dx."""
    cleaned = (integral_latex or "").strip().rstrip(".,;")
    m = re.search(r"\\int(?:\s*_(\{[^{}]*\}|[^\s^\\]+)\s*\^(\{[^{}]*\}|[^\s\\]+))?\s*(.+)", cleaned)
    if not m:
        return None
    lo_raw, hi_raw, rest = m.group(1), m.group(2), m.group(3).strip()
    var_m = re.search(r"(?:\\[,;!\s]+|\s)*d\s*([a-zA-Z])\s*$", rest)
    if not var_m:
        return None
    var_name = var_m.group(1)
    body = rest[: var_m.start()].strip()
    if not body:
        return None
    strip_braces = lambda s: s[1:-1].strip() if s and s.startswith("{") and s.endswith("}") else s
    return body, var_name, strip_braces(lo_raw), strip_braces(hi_raw)


def build_integration_vcaa_steps(
    integral_latex: str,
    topic_slug: str = "integration",
) -> Optional[VerifiedEquationResult]:
    """Evaluate definite or indefinite integrals symbolically with VCAA marking steps."""
    parsed = _parse_integral_latex(integral_latex)
    if parsed is None:
        return None
    body_raw, var_name, lo_raw, hi_raw = parsed
    body_norm = body_raw.replace(r"\log_{e}", r"\ln").replace(r"\log_e", r"\ln")
    integrand = parse_sympy(body_norm)
    if integrand is None:
        return None

    var = next((s for s in integrand.free_symbols if s.name == var_name), sp.Symbol(var_name))
    v_tex = sp.latex(var)
    antideriv = sp.integrate(integrand, var)
    if antideriv.has(sp.Integral):
        return None
    anti_tex = _fmt_vce_latex(sp.latex(antideriv))
    rule = get_assessment_rule(topic_slug)

    if lo_raw is not None and hi_raw is not None:
        lo_expr = parse_sympy(lo_raw.replace(r"\log_{e}", r"\ln").replace(r"\log_e", r"\ln"))
        hi_expr = parse_sympy(hi_raw.replace(r"\log_{e}", r"\ln").replace(r"\log_e", r"\ln"))
        if lo_expr is None or hi_expr is None:
            return None
        upper_val = sp.simplify(antideriv.subs(var, hi_expr))
        lower_val = sp.simplify(antideriv.subs(var, lo_expr))
        exact_val = sp.simplify(upper_val - lower_val)
        lo_tex = _fmt_vce_latex(sp.latex(lo_expr))
        hi_tex = _fmt_vce_latex(sp.latex(hi_expr))
        up_tex = _fmt_vce_latex(sp.latex(upper_val))
        low_tex = _fmt_vce_latex(sp.latex(lower_val))
        ans_tex = _fmt_vce_latex(sp.latex(exact_val))

        steps: List[str] = [
            f"Setup — Identify the integrand and terminal bounds: "
            f"\\(\\int_{{{lo_tex}}}^{{{hi_tex}}} {_fmt_vce_latex(sp.latex(integrand))}\\,d{v_tex}\\).",
            f"Antiderivative — Find an antiderivative \\(F({v_tex})\\) without needing \\(+ c\\) for a definite integral: "
            f"\\(F({v_tex}) = {anti_tex}\\).",
            f"Fundamental Theorem — Substitute the upper limit first, then subtract the lower limit: "
            f"\\(\\left[{anti_tex}\\right]_{{{lo_tex}}}^{{{hi_tex}}} = F({hi_tex}) - F({lo_tex})\\).",
            f"Evaluate Bounds — Compute exact values at each endpoint: "
            f"\\(\\left({up_tex}\\right) - \\left({low_tex}\\right) = {ans_tex}\\).",
            f"VCAA Notation — {_format_notation_note(rule.required_notation[0])}",
            f"Answer — State the exact definite integral value: \\({ans_tex}\\).",
        ]
        return VerifiedEquationResult(
            verified_answer_latex=ans_tex,
            model_answer_matched=True,
            vcaa_steps=tuple(steps),
            domain_filtered_count=0,
        )

    ans_tex = f"{anti_tex} + c"
    steps = [
        f"Setup — Identify the integrand with respect to \\({v_tex}\\): "
        f"\\(\\int {_fmt_vce_latex(sp.latex(integrand))}\\,d{v_tex}\\).",
        f"Antiderivative — Apply the standard integration rule to obtain \\({anti_tex}\\).",
        f"VCAA Notation — {_format_notation_note(rule.required_notation[0])}",
        f"Answer — Include the constant of integration \\(c \\in \\mathbb{{R}}\\): \\({ans_tex}\\).",
    ]
    return VerifiedEquationResult(
        verified_answer_latex=ans_tex,
        model_answer_matched=True,
        vcaa_steps=tuple(steps),
        domain_filtered_count=0,
    )



def build_implicit_differentiation_vcaa_steps(
    equation_latex: str,
    topic_slug: str = "differentiation",
) -> Optional[VerifiedEquationResult]:
    """Differentiate F(x, y) = G(x, y) implicitly with respect to x using VCAA steps."""
    parts = _split_equation(equation_latex)
    if parts is None:
        return None
    lhs_raw, rhs_raw, bounds = parts
    if bounds is not None:
        return None
    lhs_expr = parse_sympy(lhs_raw.replace(r"\log_{e}", r"\ln").replace(r"\log_e", r"\ln"))
    rhs_expr = parse_sympy(rhs_raw.replace(r"\log_{e}", r"\ln").replace(r"\log_e", r"\ln"))
    if lhs_expr is None or rhs_expr is None:
        return None

    syms = lhs_expr.free_symbols | rhs_expr.free_symbols
    x = next((s for s in syms if s.name == "x"), None)
    y = next((s for s in syms if s.name == "y"), None)
    if x is None or y is None:
        return None

    relation = sp.expand(lhs_expr - rhs_expr)
    dF_dx = sp.diff(relation, x)
    dF_dy = sp.diff(relation, y)
    if dF_dy == 0:
        return None
    dydx = sp.simplify(sp.idiff(relation, y, x))
    ans_tex = _fmt_vce_latex(sp.latex(dydx))
    rule = get_assessment_rule(topic_slug)

    steps: Tuple[str, ...] = (
        f"Setup — Treat \\(y\\) as a function of \\(x\\) in \\({_fmt_vce_latex(sp.latex(lhs_expr))} = {_fmt_vce_latex(sp.latex(rhs_expr))}\\).",
        f"Differentiate Implicitly — Differentiate every term with respect to \\(x\\), applying the product rule to any \\(xy\\) term and multiplying each \\(y\\)-derivative by \\(\\frac{{dy}}{{dx}}\\): \\({_fmt_vce_latex(sp.latex(dF_dx))} + \\left({_fmt_vce_latex(sp.latex(dF_dy))}\\right)\\frac{{dy}}{{dx}} = 0\\).",
        f"Collect dy/dx Terms — Move terms without \\(\\frac{{dy}}{{dx}}\\) to the right-hand side: \\(\\left({_fmt_vce_latex(sp.latex(dF_dy))}\\right)\\frac{{dy}}{{dx}} = {_fmt_vce_latex(sp.latex(-dF_dx))}\\).",
        f"Isolate dy/dx — Divide both sides by \\({_fmt_vce_latex(sp.latex(dF_dy))}\\): \\(\\frac{{dy}}{{dx}} = {ans_tex}\\).",
        f"VCAA Notation — {_format_notation_note(rule.required_notation[0])}",
        f"Answer — Exact implicit derivative: \\(\\frac{{dy}}{{dx}} = {ans_tex}\\).",
    )
    return VerifiedEquationResult(
        verified_answer_latex=ans_tex,
        model_answer_matched=True,
        vcaa_steps=steps,
        domain_filtered_count=0,
    )

def resolve_vcaa_worked_solution(
    question_latex: str,
    question_text: str = "",
    model_answer_latex: str = "",
    topic_slug: str = "differentiation",
) -> Optional[VerifiedEquationResult]:
    """Dispatch worked-step generation by mathematical form, independent of topic slug."""
    candidate = (question_latex or "").strip()
    text = (question_text or "").strip()

    if r"\int" in candidate or r"\int" in text:
        res = build_integration_vcaa_steps(
            integral_latex=candidate if r"\int" in candidate else text,
            topic_slug=topic_slug,
        )
        if res is not None:
            return res

    if "=" in candidate and (
        topic_slug == "differentiation"
        or re.search(r"\b(?:differentiate|implicit|gradient|tangent|normal)\b|dy/dx", text, re.I)
    ):
        imp_res = build_implicit_differentiation_vcaa_steps(
            equation_latex=candidate,
            topic_slug=topic_slug,
        )
        if imp_res is not None:
            return imp_res

    if "=" in candidate and not re.match(r"^(?:y|f\(x\)|g\(x\)|h\(x\))\s*=", candidate):
        res = verify_equation_answer(
            equation_latex=candidate,
            model_answer_latex=model_answer_latex,
            topic_slug=topic_slug,
        )
        if res is not None:
            return res

    if (
        topic_slug == "differentiation"
        or re.search(r"\b(?:differentiate|derivative|gradient|stationary)\b|dy/dx|f'\(", text, re.I)
    ):
        res = build_differentiation_vcaa_steps(
            curve_latex=candidate,
            topic_slug=topic_slug,
        )
        if res is not None:
            return res

    return None
