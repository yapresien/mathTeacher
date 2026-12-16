from training.topics import get_topic_module
from training.topics.assessment import get_assessment_rule
import re
from typing import List, Optional, Tuple
import sympy as sp
from latex2sympy2 import latex2sympy
from app.schemas import StepFeedback

x, y = sp.symbols("x y")

def normalize_latex(raw_latex: str) -> str:
    """Normalize VCE, CBSE, and AP Calculus LaTeX notations into SymPy-compatible forms."""
    cleaned = re.sub(r"\\\(|\\\)|\\\[|\\\]|\$\$|\$", "", raw_latex or "")
    cleaned = cleaned.replace(r"\left", "").replace(r"\right", "")
    cleaned = re.sub(r"\\log_\{?e\}?\s*([a-zA-Z0-9]+)", r"\\ln(\1)", cleaned)
    cleaned = re.sub(r"\\log_\{?e\}?", r"\\ln", cleaned)
    cleaned = re.sub(
        r"\\(?:text|operatorname)\{cis\}\(([^)]+)\)",
        r"(\\cos(\1) + i\\sin(\1))",
        cleaned,
    )
    cleaned = re.sub(r"\\mathrm\{d\}([a-zA-Z])", r"d\1", cleaned)
    cleaned = re.sub(r"\+\s*[Cc]\s*$", "", cleaned)
    # Prevent latex2sympy from treating e^{2x}(...) or )(...) as a function call
    cleaned = re.sub(r"(\^[0-9a-zA-Z\{\}]+)\s*\(", r"\1*(", cleaned)
    cleaned = re.sub(r"\)\s*\(", r")*(", cleaned)
    return cleaned.strip()

def parse_sympy(latex_str: str) -> Optional[sp.Basic]:
    """Parse a LaTeX expression or equation into a SymPy symbolic object."""
    try:
        norm = normalize_latex(latex_str)
        if not norm:
            return None
        if "=" in norm and not norm.startswith("="):
            parts = norm.split("=")
            # Strip only an exact function/derivative label ("y = ...", "f(x) = ...",
            # "\frac{dy}{dx} = ..."). Previously any LHS containing the letter "y"
            # was stripped, mangling implicit relations like "x^2 + xy + y^2 = 7"
            # into just "7".
            lhs_label = r"(?:y|f\(x\)|g\(x\)|h\(x\)|[a-zA-Z]'\(x\)|\\frac\{d[A-Za-z]\}\{d[A-Za-z]\})"
            if len(parts) == 2 and re.fullmatch(lhs_label, parts[0].strip()):
                norm = parts[1].strip()
        return latex2sympy(norm)
    except Exception:
        return None

def solve_reference_latex(problem_latex: str, problem_type: str) -> Optional[str]:
    """Compute an exact SymPy reference answer so the hint and reference box always agree."""
    expr = parse_sympy(problem_latex)
    if expr is None:
        return None
    try:
        ptype = (problem_type or "").upper()
        if isinstance(expr, sp.Equality) and ptype == "DIFFERENTIATION":
            if y in expr.free_symbols and x in expr.free_symbols:
                return sp.latex(sp.simplify(sp.idiff(expr.lhs - expr.rhs, y, x)))
            return sp.latex(sp.simplify(sp.diff(expr.rhs, x)))
        if ptype == "DIFFERENTIATION":
            return sp.latex(sp.simplify(sp.diff(expr, x)))
        if ptype == "INTEGRATION":
            return sp.latex(sp.simplify(sp.integrate(expr, x)))
    except Exception:
        return None
    return None

def _check_transition(
    prev: sp.Basic, curr: sp.Basic, problem_type: str
) -> Tuple[bool, str]:
    if isinstance(prev, sp.Equality) and isinstance(curr, sp.Equality):
        ok = sp.simplify((prev.lhs - prev.rhs) - (curr.lhs - curr.rhs)) == 0
        return ok, ("Valid equation step" if ok else "Check equation balance")
    if sp.simplify(prev - curr) == 0:
        return True, "Valid simplification"
    if sp.simplify(sp.diff(prev, x) - curr) == 0:
        return True, "Valid differentiation"
    if sp.simplify(sp.diff(curr, x) - prev) == 0:
        return True, "Valid integration"
    if prev != 0 and curr != 0 and sp.simplify(prev * curr - 1) == 0:
        return True, "Valid reciprocal rule (dy/dx = 1 / (dx/dy))"
    if (problem_type or "").upper() == "ARITHMETIC":
        return True, "Intermediate calculation"
    return False, "Check this step — possible algebra or calculus slip"

def evaluate_steps(
    steps: List[str],
    problem_type: str,
    problem_latex: str = "",
) -> List[StepFeedback]:
    """Validate every step, including Step 1 against the Detected Problem."""
    parsed = [parse_sympy(step) for step in steps]
    prob_expr = parse_sympy(problem_latex) if problem_latex else None
    feedback: List[StepFeedback] = []

    for i, curr in enumerate(parsed):
        if i == 0:
            if prob_expr is not None and curr is not None:
                try:
                    ok, msg = _check_transition(prob_expr, curr, problem_type)
                except Exception:
                    ok, msg = True, "Starting line"
            else:
                ok, msg = True, "Starting line"
            feedback.append(
                StepFeedback(step_number=1, latex=steps[0], valid=ok, message=msg)
            )
            continue

        prev = parsed[i - 1]
        if prev is None or curr is None:
            feedback.append(
                StepFeedback(
                    step_number=i + 1,
                    latex=steps[i],
                    valid=True,
                    message="Notation step",
                )
            )
            continue

        try:
            ok, msg = _check_transition(prev, curr, problem_type)
        except Exception:
            ok, msg = True, "Symbolic transition"

        feedback.append(
            StepFeedback(step_number=i + 1, latex=steps[i], valid=ok, message=msg)
        )

    return feedback


_DEDUCTION_MESSAGES = {
    "missing_domain_restriction": "VCAA check: state the maximal or restricted domain in interval notation.",
    "asymptote_not_equation": "VCAA check: write asymptotes as equations (e.g., x = a, y = b), not bare numbers.",
    "missing_conjugate_root": "VCAA check: include complex conjugate roots for real-coefficient polynomials.",
    "extraneous_log_root": "VCAA check: reject roots where the argument of \\log_e is <= 0.",
    "degree_instead_of_radian": "VCAA check: give circular function solutions in radians.",
    "decimal_in_exam1": "VCAA check: keep exact values (surds, π, fractions, or \\log_e) in Exam 1.",
    "missing_inner_derivative": "VCAA check: multiply by the inner derivative when applying the chain rule.",
    "omitted_implicit_dydx": "VCAA check: attach dy/dx to every differentiated y-term.",
    "show_that_step_gap": "VCAA check: show each algebraic step explicitly in 'show that' questions.",
    "missing_constant_of_integration": "VCAA check: include + c on indefinite antiderivatives.",
    "unconverted_substitution_bounds": "VCAA check: update definite integral terminals after substitution.",
    "signed_integral_as_area": "VCAA check: split signed regions at x-intercepts so area is non-negative.",
    "missing_context_conclusion": "VCAA check: state a contextual conclusion after comparing the p-value.",
    "sample_mean_sd_error": "VCAA check: use σ / sqrt(n) for the standard deviation of the sample mean.",
    "premature_rounding": "VCAA check: retain full precision until the final rounding step.",
}

def _topic_deduction_note(topic: str, student_latex: str, target_latex: str) -> str:
    slug = get_topic_module(topic).TOPIC_SLUG
    checks = get_assessment_rule(slug).deduction_checks
    s_txt = (student_latex or "").strip()
    t_txt = (target_latex or "").strip()

    if "missing_constant_of_integration" in checks:
        if re.search(r"[+-]\s*c\b", t_txt, flags=re.IGNORECASE) and not re.search(
            r"[+-]\s*c\b", s_txt, flags=re.IGNORECASE
        ):
            return _DEDUCTION_MESSAGES["missing_constant_of_integration"]
    if "asymptote_not_equation" in checks:
        if re.search(r"\b[xy]\s*=", t_txt) and "=" not in s_txt:
            return _DEDUCTION_MESSAGES["asymptote_not_equation"]

    for code in checks:
        if code in _DEDUCTION_MESSAGES:
            return _DEDUCTION_MESSAGES[code]
    return ""

def check_final(
    student_latex: str,
    target_latex: str,
    curriculum: str,
    topic: str = "differentiation",
) -> Tuple[bool, str]:
    student_clean = re.sub(
        r"^(?:\\frac\{d[a-zA-Z]\}\{d[a-zA-Z]\}|[a-zA-Z]'\([a-zA-Z]\)|[a-zA-Z]')\s*=\s*",
        "",
        (student_latex or "").strip(),
    )
    target_clean = re.sub(
        r"^(?:\\frac\{d[a-zA-Z]\}\{d[a-zA-Z]\}|[a-zA-Z]'\([a-zA-Z]\)|[a-zA-Z]')\s*=\s*",
        "",
        (target_latex or "").strip(),
    )
    """Verify the student's final answer against the reference solution under board rules."""
    s_expr = parse_sympy(student_clean)
    t_expr = parse_sympy(target_clean)

    if s_expr is None or t_expr is None:
        return False, "Compare your final line with the worked solution below."

    try:
        if sp.simplify(s_expr - t_expr) == 0:
            if (
                curriculum.upper() == "VCE"
                and get_topic_module(topic).TOPIC_SLUG == "integration"
                and re.search(r"[+-]\s*c\b", target_latex or "", flags=re.IGNORECASE)
                and not re.search(r"[+-]\s*c\b", student_latex or "", flags=re.IGNORECASE)
            ):
                return False, _DEDUCTION_MESSAGES["missing_constant_of_integration"]
            if (
                curriculum.upper() == "VCE"
                and get_topic_module(topic).TOPIC_SLUG == "functions_and_graphs"
                and re.search(r"\b[xy]\s*=", target_latex or "")
                and "=" not in (student_latex or "")
            ):
                return False, _DEDUCTION_MESSAGES["asymptote_not_equation"]
            if curriculum.upper() == "VCE" and s_expr.is_Float and not t_expr.is_Float:
                return (
                    False,
                    "Almost! VCE requires an exact value (surds, π, or log_e) rather than a decimal.",
                )
            return True, "Spot on! Your final answer is mathematically exact."

        if curriculum.upper() == "AP":
            diff = abs(complex(s_expr.evalf()) - complex(t_expr.evalf()))
            if diff <= 0.0005:
                return True, "Correct! Matches within AP Calculus 3-decimal-place accuracy."

        note = _topic_deduction_note(topic, student_latex, target_latex) if curriculum.upper() == "VCE" else ""
        base = "Not quite there yet — check the hint below to spot where it went off track."
        return False, f"{base} {note}".strip()
    except Exception:
        return False, "Check the hint and worked solution below."
