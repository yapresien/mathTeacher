import re
from typing import List, Optional, Tuple
import sympy as sp
from latex2sympy2 import latex2sympy
from app.schemas import StepFeedback

x = sp.Symbol("x")


def normalize_latex(raw_latex: str) -> str:
    """Normalize VCE and AP Calculus LaTeX notations into SymPy-compatible forms."""
    cleaned = raw_latex.replace(r"\left", "").replace(r"\right", "")
    # VCE natural logarithm: \log_e(x) -> \ln(x)
    cleaned = re.sub(r"\\log_\{?e\}?", r"\\ln", cleaned)
    # VCE polar cis notation: cis(theta) -> cos(theta) + i*sin(theta)
    cleaned = re.sub(
        r"\\(?:text|operatorname)\{cis\}\(([^)]+)\)",
        r"(\\cos(\1) + i\\sin(\1))",
        cleaned,
    )
    # Standardize differentials and strip trailing arbitrary constants (+ C)
    cleaned = re.sub(r"\\mathrm\{d\}([a-zA-Z])", r"d\1", cleaned)
    cleaned = re.sub(r"\+\s*[Cc]\s*$", "", cleaned)
    return cleaned.strip()


def parse_sympy(latex_str: str) -> Optional[sp.Basic]:
    """Parse a LaTeX expression or equation into a SymPy symbolic object."""
    try:
        norm = normalize_latex(latex_str)
        if "=" in norm and not norm.startswith("="):
            parts = norm.split("=")
            if len(parts) == 2 and any(lbl in parts[0] for lbl in ["y", "f", "dx", "dt"]):
                norm = parts[1].strip()
        return latex2sympy(norm)
    except Exception:
        return None


def evaluate_steps(steps: List[str], problem_type: str) -> List[StepFeedback]:
    """Validate step-by-step mathematical transitions across student working lines."""
    parsed = [parse_sympy(step) for step in steps]
    feedback: List[StepFeedback] = []

    for i, curr in enumerate(parsed):
        if i == 0:
            feedback.append(
                StepFeedback(
                    step_number=1,
                    latex=steps[0],
                    valid=True,
                    message="Starting line",
                )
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
            if isinstance(prev, sp.Equality) and isinstance(curr, sp.Equality):
                is_valid = sp.simplify((prev.lhs - prev.rhs) - (curr.lhs - curr.rhs)) == 0
                msg = "Valid equation step" if is_valid else "Check equation balance"
            elif sp.simplify(prev - curr) == 0:
                is_valid, msg = True, "Valid simplification"
            elif sp.simplify(sp.diff(prev, x) - curr) == 0:
                is_valid, msg = True, "Valid differentiation"
            elif sp.simplify(sp.diff(curr, x) - prev) == 0:
                is_valid, msg = True, "Valid integration"
            elif problem_type == "ARITHMETIC":
                is_valid, msg = True, "Intermediate calculation"
            else:
                is_valid, msg = False, "Check this step — possible algebra or calculus slip"
        except Exception:
            is_valid, msg = True, "Symbolic transition"

        feedback.append(
            StepFeedback(
                step_number=i + 1,
                latex=steps[i],
                valid=is_valid,
                message=msg,
            )
        )

    return feedback


def check_final(
    student_latex: str,
    target_latex: str,
    curriculum: str,
) -> Tuple[bool, str]:
    """Verify the student's final answer against the reference solution under VCE or AP rules."""
    s_expr = parse_sympy(student_latex)
    t_expr = parse_sympy(target_latex)

    if s_expr is None or t_expr is None:
        return False, "Compare your final line with the worked solution below."

    try:
        if sp.simplify(s_expr - t_expr) == 0:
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

        return False, "Not quite there yet — check the hint below to spot where it went off track."
    except Exception:
        return False, "Check the hint and worked solution below."
