import re
from typing import List, Tuple
from training.topics.base import (
    TopicClassification,
    compute_rubric_marks,
    select_specialist_hint,
)

TOPIC_SLUG = "vectors"
TOPIC_LABEL = "Vectors & Vector Calculus"
TOPIC_FILTER_RE = re.compile(
    r"\b(?:vectors?|dot\s+product|scalar\s+product|cross\s+product|vector\s+product|unit\s+vector|scalar\s+resolute|vector\s+resolute|skew\s+lines?|normal\s+vector|position\s+vector)\b",
    flags=re.IGNORECASE,
)

SPECIALIST_PATTERNS: List[Tuple[str, str]] = [
    (
        "vector_products_and_projections",
        r"\b(?:dot\s+product|scalar\s+product|cross\s+product|vector\s+product|scalar\s+resolute|vector\s+resolute|orthogonal|perpendicular)\b|\\mathbf\{[ijk]\}|\\hat\{[ijk]\}",
    ),
    (
        "lines_and_planes_3d",
        r"\b(?:skew\s+lines?|equation\s+of\s+(?:the\s+)?plane|normal\s+vector|parallel\s+planes?)\b",
    ),
    (
        "vector_calculus",
        r"\b(?:position\s+vector|velocity\s+vector|acceleration\s+vector)\b|\\mathbf\{[rva]\}\s*\(\s*t\s*\)",
    ),
]

METHODS_SCOPE_RULE = (
    "VCAA Vectors and Vector Calculus belong to Specialist Mathematics Units 3 & 4 "
    "(i, j, k components, scalar/vector products, resolutes, 3D lines and planes, and r(t) calculus)."
)


def _detect_concepts(combined: str) -> List[str]:
    concepts: List[str] = []
    if re.search(r"\b(?:dot|scalar)\s+product|resolute\b", combined, flags=re.IGNORECASE):
        concepts.append("scalar_product_and_projection")
    if re.search(r"\b(?:cross|vector)\s+product\b", combined, flags=re.IGNORECASE):
        concepts.append("vector_product")
    if re.search(r"\b(?:plane|skew|normal\s+vector)\b", combined, flags=re.IGNORECASE):
        concepts.append("lines_and_planes_3d")
    if re.search(r"\b(?:position|velocity|acceleration)\s+vector\b|\\mathbf\{r\}\s*\(t\)", combined, flags=re.IGNORECASE):
        concepts.append("vector_calculus")
    return concepts or ["vector_algebra"]


def classify(question_text: str, question_latex: str, answer_latex: str = "") -> TopicClassification:
    combined = f"{question_text}\n{question_latex}\n{answer_latex}"
    reasons: List[str] = [
        reason
        for reason, pattern in SPECIALIST_PATTERNS
        if re.search(pattern, combined, flags=re.IGNORECASE | re.DOTALL)
    ]
    if not reasons:
        reasons.append("vector_products_and_projections")

    concepts = _detect_concepts(combined)
    relation = "vector_function" if "vector_calculus" in concepts else "vector_3d"
    marks = compute_rubric_marks(
        combined,
        len(concepts),
        True,
        r"\b(?:unit\s+vector|angle\s+between|distance|cartesian\s+equation)\b",
    )
    return TopicClassification(
        topic=TOPIC_LABEL,
        track="SPECIALIST",
        relation_form=relation,
        rule_composition=" + ".join(concepts[:3]),
        marks=marks,
        promoted_reasons=sorted(set(reasons)),
    )


SPECIALIST_METHOD_HINTS = {
    "vector_products_and_projections": (
        "Use 3D i, j, k vectors to compute a scalar product, cross product, angle, or vector resolute."
    ),
    "lines_and_planes_3d": (
        "Find the Cartesian equation of a plane from a point and normal vector or test line intersection."
    ),
    "vector_calculus": (
        "Differentiate or integrate a 2D/3D position or velocity vector r(t) to find exact speed or position."
    ),
}


def build_track_instruction(track: str, relation: str = "", method: str = "") -> str:
    return select_specialist_hint(
        SPECIALIST_METHOD_HINTS,
        relation,
        method,
        "use 3D i, j, k vectors, dot/cross products, projections, planes, or vector calculus r(t).",
    )
