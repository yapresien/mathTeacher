import re
from typing import List, Tuple
from training.topics.base import (
    INVERSE_CIRCULAR_TRIG_RE,
    PARTIAL_FRACTIONS_RE,
    TopicClassification,
    compute_rubric_marks,
    select_specialist_hint,
)

TOPIC_SLUG = "integration"
TOPIC_LABEL = "Integration"
TOPIC_FILTER_RE = re.compile(
    r"\b(?:integrat\w*|antideriv\w*|primitive|definite|area\s+under|area\s+between|average\s+value|kinematics|displacement|velocity|volume|solid\s+of\s+revolution|differential\s+equation)\b",
    flags=re.IGNORECASE,
)

SPECIALIST_PATTERNS: List[Tuple[str, str]] = [
    (
        "integration_by_substitution",
        r"\bsubstitution\b|\\int[^\n]*\b[xt]\s*(?:\\sqrt|\(|e\^\{[^}]*[xt]\^2)",
    ),
    (
        "integration_by_parts",
        r"\b(?:by\s+parts|reduction\s+formula)\b|\\int[^\n]*(?:x\s*(?:e\^|\\sin|\\cos|\\log_e)|\\log_e\s*\(x\))",
    ),
    (
        "inverse_circular_integral",
        rf"{INVERSE_CIRCULAR_TRIG_RE}|\\int[^\n]*\\frac\s*\{{[^}}]+\}}\s*\{{\s*(?:\\sqrt\s*\{{[^}}]*-\s*x\^2|[^}}]*\+\s*x\^2)",
    ),
    (
        "partial_fractions_integral",
        rf"{PARTIAL_FRACTIONS_RE}|\\int[^\n]*\\frac\s*\{{[^}}]+\}}\s*\{{\s*\([^)]+\)\s*\([^)]+\)",
    ),
    (
        "trig_power_integral",
        r"\\int[^\n]*\\(?:sin|cos)\s*\^\s*\{?[234]\}?",
    ),
    (
        "solid_of_revolution_or_arc_length",
        r"\b(?:solid\s+of\s+revolution|surface\s+(?:area\s+)?of\s+revolution|rotated\s+about|volume\s+formed|arc\s+length)\b|\\pi\s*\\int",
    ),
    (
        "differential_equation",
        r"\b(?:differential\s+equation|separating\s+variables|slope\s+fields?|direction\s+fields?|euler['’]?s\s+method|logistic)\b|\\frac\s*\{\s*dy\s*\}\s*\{\s*dx\s*\}\s*=.*\by\b",
    ),
]

METHODS_SCOPE_RULE = (
    "METHODS scope ONLY: antiderivatives of polynomials, (ax+b)^n, e^{kx}, 1/(ax+b), \\sin(kx), \\cos(kx), "
    "definite integrals, area under/between curves, average value, and straight-line kinematics "
    "(NO substitution, NO integration by parts, NO partial fractions, NO inverse trig integrals, NO volumes of revolution, NO DEs)."
)


def _detect_rules(combined: str) -> List[str]:
    rules: List[str] = []
    if re.search(r"\\int_\{", combined):
        rules.append("definite_integral")
    else:
        rules.append("antiderivative")
    if re.search(r"\b(?:area|region|bounded)\b", combined, flags=re.IGNORECASE):
        rules.append("area_calculation")
    if re.search(r"\baverage\s+value\b", combined, flags=re.IGNORECASE):
        rules.append("average_value")
    if re.search(r"\b(?:velocity|displacement|acceleration|particle)\b", combined, flags=re.IGNORECASE):
        rules.append("kinematics")
    return rules


def classify(question_text: str, question_latex: str, answer_latex: str = "") -> TopicClassification:
    combined = f"{question_text}\n{question_latex}\n{answer_latex}"
    reasons: List[str] = []

    relation_form = "definite" if re.search(r"\\int_\{", combined) else "indefinite"

    for reason, pattern in SPECIALIST_PATTERNS:
        if re.search(pattern, combined, flags=re.IGNORECASE | re.DOTALL):
            if reason == "differential_equation":
                relation_form = "differential_equation"
            elif reason == "solid_of_revolution_or_arc_length":
                relation_form = "geometric_integral"
            reasons.append(reason)

    track = "SPECIALIST" if reasons else "METHODS"
    rules = _detect_rules(combined)
    marks = compute_rubric_marks(
        combined,
        len(rules),
        track == "SPECIALIST",
        r"\b(?:area\s+between|intersect|exact\s+area|volume)\b",
    )

    return TopicClassification(
        topic=TOPIC_LABEL,
        track=track,
        relation_form=relation_form,
        rule_composition=" + ".join(rules[:3]),
        marks=marks,
        promoted_reasons=sorted(set(reasons)),
    )


SPECIALIST_METHOD_HINTS = {
    "integration_by_substitution": (
        "Give an integral requiring u-substitution (e.g., \\int x \\sqrt{x^2 + 1}\\,dx) and ask for the exact value or antiderivative."
    ),
    "integration_by_parts": (
        "Ask the student to evaluate an integral such as \\int x e^{2x}\\,dx or \\int x \\cos(x)\\,dx using integration by parts."
    ),
    "inverse_circular_integral": (
        "Give a definite or indefinite integral yielding \\sin^{-1} or \\tan^{-1} (e.g., \\int_0^1 \\frac{1}{1+x^2}\\,dx)."
    ),
    "solid_of_revolution_or_arc_length": (
        "Find the exact volume of the solid formed when a region is rotated 2\\pi radians about the x-axis or y-axis."
    ),
    "differential_equation": (
        "Solve a separable first-order differential equation dy/dx = f(x)g(y) with an initial condition."
    ),
}


def build_track_instruction(track: str, relation: str = "", method: str = "") -> str:
    if track.upper() == "METHODS":
        return (
            "METHODS scope ONLY: integrate linear combinations of x^n, (ax+b)^n, e^{kx}, 1/(ax+b), \\sin(kx), and \\cos(kx), "
            "or find definite integrals, area under/between curves, average value, or displacement from velocity. "
            "NEVER use u-substitution, integration by parts, partial fractions, inverse trig integrals, volumes of revolution, or DEs."
        )
    return select_specialist_hint(
        SPECIALIST_METHOD_HINTS,
        relation,
        method,
        "use integration by substitution, integration by parts, partial fractions, "
        "inverse circular integrals, solids of revolution (\\pi \\int y^2\\,dx), or separable differential equations.",
    )
