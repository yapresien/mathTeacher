import re
from typing import List, Tuple
from training.topics.base import (
    COMPLEX_NOTATION_RE,
    PARAMETRIC_XY_RE,
    PARTIAL_FRACTIONS_RE,
    TopicClassification,
    compute_rubric_marks,
    select_specialist_hint,
)

TOPIC_SLUG = "functions_and_graphs"
TOPIC_LABEL = "Functions & Graphs"
TOPIC_FILTER_RE = re.compile(
    r"\b(?:functions_and_graphs|functions?|graphs?|domains?|ranges?|inverses?|composites?|transformations?|dilations?|reflections?|translations?|asymptotes?|polynomials?|cubics?|quartics?|parabolas?|hyperbolas?|truncus|hybrid|piecewise|complex|cis|argand)\b",
    flags=re.IGNORECASE,
)

SPECIALIST_PATTERNS: List[Tuple[str, str]] = [
    ("complex_numbers", COMPLEX_NOTATION_RE),
    ("partial_fractions", PARTIAL_FRACTIONS_RE),
    (
        "oblique_or_rational_function",
        r"\b(?:oblique|slant)\s+asymptote\b|\\frac\s*\{[^}]*x\^\{?[23]\}?[^}]*\}\s*\{[^}]*x[^}]*\}",
    ),
    (
        "reciprocal_or_modulus_graph",
        r"\by\s*=\s*\\frac\s*\{\s*1\s*\}\s*\{\s*f\(x\)\s*\}|\by\s*=\s*(?:\\left)?\|\s*f\(x\)\s*(?:\\right)?\||\by\s*=\s*f\((?:\\left)?\|\s*x\s*(?:\\right)?\|\)",
    ),
    (
        "conic_sections",
        r"\b(?:ellipse|semi-major|semi-minor|foci|focus|eccentricity)\b|\\frac\s*\{\s*x\^2\s*\}\s*\{[^}]+\}\s*[+-]\s*\\frac\s*\{\s*y\^2\s*\}\s*\{[^}]+\}\s*=\s*1",
    ),
    ("parametric_curve", PARAMETRIC_XY_RE),
]

METHODS_SCOPE_RULE = (
    "METHODS scope ONLY: polynomial, power, square root, basic rectangular hyperbola/truncus, hybrid, "
    "composite, and inverse functions plus linear transformations (NO complex numbers/cis, NO partial fractions, "
    "NO oblique asymptotes, NO ellipses/conics, NO |f(x)| or 1/f(x) sketching)."
)


def _detect_concepts(combined: str) -> List[str]:
    concepts: List[str] = []
    if re.search(r"\b(?:domain|range|maximal)\b", combined, flags=re.IGNORECASE):
        concepts.append("domain_and_range")
    if re.search(r"f\^\{\s*-1\s*\}|\binverse\b", combined, flags=re.IGNORECASE):
        concepts.append("inverse_function")
    if re.search(r"f\s*\(\s*g\s*\(|g\s*\(\s*f\s*\(|\bcomposite\b", combined, flags=re.IGNORECASE):
        concepts.append("composite_function")
    if re.search(r"\b(?:dilation|reflection|translation|transform)\w*\b", combined, flags=re.IGNORECASE):
        concepts.append("transformations")
    if re.search(r"\b(?:asymptote|hyperbola|truncus)\b", combined, flags=re.IGNORECASE):
        concepts.append("asymptotes")
    if re.search(r"\b(?:factor|remainder|cubic|quartic|polynomial|turning\s+point)\b", combined, flags=re.IGNORECASE):
        concepts.append("polynomial_algebra")
    return concepts or ["function_analysis"]


def classify(question_text: str, question_latex: str, answer_latex: str = "") -> TopicClassification:
    combined = f"{question_text}\n{question_latex}\n{answer_latex}"
    reasons: List[str] = []

    relation_form = "explicit"
    if re.search(r"\b(?:hybrid|piecewise)\b|\\begin\{cases\}", combined, flags=re.IGNORECASE):
        relation_form = "piecewise"
    elif re.search(r"\b(?:inverse|f\^\{-1\})\b", combined, flags=re.IGNORECASE):
        relation_form = "inverse"

    for reason, pattern in SPECIALIST_PATTERNS:
        if re.search(pattern, combined, flags=re.IGNORECASE | re.DOTALL):
            if reason == "parametric_curve":
                relation_form = "parametric"
            elif reason == "conic_sections":
                relation_form = "implicit_conic"
            reasons.append(reason)

    track = "SPECIALIST" if reasons else "METHODS"
    concepts = _detect_concepts(combined)
    marks = compute_rubric_marks(
        combined,
        len(concepts),
        track == "SPECIALIST",
        r"\b(?:sketch|asymptote|intersection|restrict)\w*\b",
    )

    return TopicClassification(
        topic=TOPIC_LABEL,
        track=track,
        relation_form=relation_form,
        rule_composition=" + ".join(concepts[:3]),
        marks=marks,
        promoted_reasons=sorted(set(reasons)),
    )


SPECIALIST_METHOD_HINTS = {
    "complex_numbers": (
        "Ask the student to convert a complex number z = a + bi to polar r cis(\\theta) form, find roots, "
        "or apply De Moivre's theorem."
    ),
    "partial_fractions": (
        "Express a rational function P(x)/Q(x) into partial fractions or determine its oblique and vertical asymptotes."
    ),
    "oblique_or_rational_function": (
        "Give a rational function with numerator degree exceeding denominator degree by 1 and find its oblique asymptote."
    ),
    "reciprocal_or_modulus_graph": (
        "Given y = f(x), determine key features (asymptotes, invariant points, cusps) of y = 1/f(x) or y = |f(x)|."
    ),
    "conic_sections": (
        "Write an ellipse or hyperbola in standard form and find its centre, vertices, and asymptotes."
    ),
}


def build_track_instruction(track: str, relation: str = "", method: str = "") -> str:
    if track.upper() == "METHODS":
        return (
            "METHODS scope ONLY: focus on maximal domain/range, inverse functions f^{-1}(x), composite functions "
            "f(g(x)), transformations, polynomial factor/remainder theorems, or hyperbola/truncus asymptotes. "
            "NEVER include complex numbers (i, cis), partial fractions, oblique asymptotes, or ellipses."
        )
    return select_specialist_hint(
        SPECIALIST_METHOD_HINTS,
        relation,
        method,
        "include complex numbers (a + bi or r cis \\theta), partial fractions, "
        "rational functions with oblique asymptotes, conic sections, or reciprocal/modulus transformations.",
    )
