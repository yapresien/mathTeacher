import re
from typing import List, Tuple
from training.topics.base import (
    INVERSE_CIRCULAR_TRIG_RE,
    RECIPROCAL_TRIG_ANY_RE,
    TopicClassification,
    compute_rubric_marks,
    select_specialist_hint,
)

TOPIC_SLUG = "exponentials_logs_and_trig"
TOPIC_LABEL = "Exponentials, Logs & Trig"
TOPIC_FILTER_RE = re.compile(
    r"\b(?:exp\w*|log\w*|index|indices|trig\w*|circular|sin|cos|tan|sec|csc|cot|arcsin|arccos|arctan|radian|amplitude|period)\b",
    flags=re.IGNORECASE,
)

SPECIALIST_PATTERNS: List[Tuple[str, str]] = [
    ("inverse_circular_trig", INVERSE_CIRCULAR_TRIG_RE),
    ("reciprocal_trig", RECIPROCAL_TRIG_ANY_RE),
    (
        "compound_or_double_angle",
        r"\\(?:sin|cos|tan)\s*\(\s*(?:2[x\theta]|3[x\theta])\s*\)\s*=|\\(?:sin|cos|tan)\s*\(\s*[A-Za-z]\s*[+-]\s*[A-Za-z]\s*\)|\b(?:compound|double)[- ]angle\b",
    ),
    (
        "linear_trig_combination",
        r"\bR\s*\\(?:cos|sin)\s*\(\s*[x\theta]\s*[+-]\s*\\alpha\s*\)",
    ),
]

METHODS_SCOPE_RULE = (
    "METHODS scope ONLY: index/log_e laws, exponential and logarithmic equations/graphs, and circular functions "
    "(\\sin, \\cos, \\tan) with exact values, period/amplitude, and radian general solutions (NO \\arcsin/\\arccos/\\arctan, "
    "NO \\sec/\\csc/\\cot, NO compound/double-angle identities, NO R\\cos(x - \\alpha))."
)


def _detect_concepts(combined: str) -> List[str]:
    concepts: List[str] = []
    if re.search(r"\\log_e|\bln\b|\blog\b", combined, flags=re.IGNORECASE):
        concepts.append("logarithm_laws")
    if re.search(r"e\^|\bexponential\b|\bindex\b", combined, flags=re.IGNORECASE):
        concepts.append("exponential_equations")
    if re.search(r"\\(?:sin|cos|tan)\b", combined, flags=re.IGNORECASE):
        concepts.append("circular_functions")
    if re.search(r"\b(?:general\s+solution|solve\s+for|0\s*\\le|2\\pi)\b", combined, flags=re.IGNORECASE):
        concepts.append("equation_solving")
    if re.search(r"\b(?:period|amplitude|asymptote|range|domain)\b", combined, flags=re.IGNORECASE):
        concepts.append("graph_features")
    return concepts or ["transcendental_algebra"]


def classify(question_text: str, question_latex: str, answer_latex: str = "") -> TopicClassification:
    combined = f"{question_text}\n{question_latex}\n{answer_latex}"
    reasons: List[str] = []

    relation_form = "transcendental"
    if re.search(r"\\(?:sin|cos|tan|sec|csc|cot|arcsin|arccos|arctan)\b", combined, flags=re.IGNORECASE):
        relation_form = "trigonometric"
    elif re.search(r"\\log_e", combined, flags=re.IGNORECASE):
        relation_form = "logarithmic"
    elif re.search(r"e\^", combined, flags=re.IGNORECASE):
        relation_form = "exponential"

    for reason, pattern in SPECIALIST_PATTERNS:
        if re.search(pattern, combined, flags=re.IGNORECASE | re.DOTALL):
            if reason == "inverse_circular_trig":
                relation_form = "inverse_circular"
            reasons.append(reason)

    track = "SPECIALIST" if reasons else "METHODS"
    concepts = _detect_concepts(combined)
    marks = compute_rubric_marks(
        combined,
        len(concepts),
        track == "SPECIALIST",
        r"\b(?:general\s+solution|exact\s+value|asymptote)\b",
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
    "inverse_circular_trig": (
        "Ask the student to evaluate exact values, find maximal domain/range, or solve equations involving "
        "\\sin^{-1}, \\cos^{-1}, or \\tan^{-1}."
    ),
    "reciprocal_trig": (
        "Include \\sec, \\csc, or \\cot in an identity proof or trigonometric equation over a restricted domain."
    ),
    "compound_or_double_angle": (
        "Require double-angle or compound-angle identities (e.g., \\cos(2x) = 2\\cos^2(x) - 1) to simplify or solve."
    ),
    "linear_trig_combination": (
        "Express a\\cos(x) + b\\sin(x) in the form R\\cos(x - \\alpha) with R > 0 and 0 < \\alpha < \\pi/2."
    ),
}


def build_track_instruction(track: str, relation: str = "", method: str = "") -> str:
    if track.upper() == "METHODS":
        return (
            "METHODS scope ONLY: use base-e exponentials e^{kx}, natural logarithms \\log_e(g(x)) (always write \\log_e, "
            "never \\ln), and circular functions \\sin(nx), \\cos(nx), \\tan(nx) over radian intervals. "
            "NEVER use \\sin^{-1}, \\cos^{-1}, \\tan^{-1}, \\sec, \\csc, \\cot, or double-angle identities."
        )
    return select_specialist_hint(
        SPECIALIST_METHOD_HINTS,
        relation,
        method,
        "use inverse circular functions (\\sin^{-1}, \\cos^{-1}, \\tan^{-1}), "
        "reciprocal trig (\\sec, \\csc, \\cot), compound/double-angle identities, or R\\cos(x - \\alpha) form.",
    )
