import re
from typing import List, Tuple
from training.topics.base import (
    TopicClassification,
    compute_rubric_marks,
    select_specialist_hint,
)

TOPIC_SLUG = "logic_and_proof"
TOPIC_LABEL = "Logic & Proof"
TOPIC_FILTER_RE = re.compile(
    r"\b(?:logic_and_proof|proofs?|prove|induction|contrapositive|contradiction|counterexample|divisible|divisibility|pseudocode|iff|if\s+and\s+only\s+if)\b",
    flags=re.IGNORECASE,
)

SPECIALIST_PATTERNS: List[Tuple[str, str]] = [
    (
        "mathematical_induction",
        r"\b(?:mathematical\s+induction|by\s+induction|inductive\s+(?:step|hypothesis)|base\s+case)\b",
    ),
    (
        "contradiction_or_contrapositive",
        r"\b(?:contradiction|contrapositive)\b",
    ),
    (
        "direct_or_divisibility_proof",
        r"\b(?:divisible\s+by|parity|even\s+integer|odd\s+integer|irrational|if\s+and\s+only\s+if|iff)\b",
    ),
    (
        "pseudocode_algorithm",
        r"\b(?:pseudocode|algorithm|while\s+loop|for\s+loop|trace\s+table)\b",
    ),
]

METHODS_SCOPE_RULE = (
    "VCAA Logic & Proof belongs to Specialist Mathematics Units 3 & 4 "
    "(direct proof, contrapositive, contradiction, counterexample, induction, and pseudocode)."
)


def _detect_concepts(combined: str) -> List[str]:
    concepts: List[str] = []
    if re.search(r"\binduction|inductive\b", combined, flags=re.IGNORECASE):
        concepts.append("mathematical_induction")
    if re.search(r"\bcontradiction\b", combined, flags=re.IGNORECASE):
        concepts.append("proof_by_contradiction")
    if re.search(r"\bcontrapositive\b", combined, flags=re.IGNORECASE):
        concepts.append("proof_by_contrapositive")
    if re.search(r"\b(?:divisible|parity|irrational|even|odd)\b", combined, flags=re.IGNORECASE):
        concepts.append("number_theory_proof")
    if re.search(r"\b(?:pseudocode|algorithm)\b", combined, flags=re.IGNORECASE):
        concepts.append("pseudocode")
    return concepts or ["direct_proof"]


def classify(question_text: str, question_latex: str, answer_latex: str = "") -> TopicClassification:
    combined = f"{question_text}\n{question_latex}\n{answer_latex}"
    reasons: List[str] = [
        reason
        for reason, pattern in SPECIALIST_PATTERNS
        if re.search(pattern, combined, flags=re.IGNORECASE | re.DOTALL)
    ]
    if not reasons:
        reasons.append("direct_or_divisibility_proof")

    concepts = _detect_concepts(combined)
    marks = compute_rubric_marks(
        combined,
        len(concepts),
        True,
        r"\b(?:base\s+case|inductive|all\s+integers|n\s*\\ge\s*1)\b",
    )
    return TopicClassification(
        topic=TOPIC_LABEL,
        track="SPECIALIST",
        relation_form="deductive_proof",
        rule_composition=" + ".join(concepts[:3]),
        marks=marks,
        promoted_reasons=sorted(set(reasons)),
    )


SPECIALIST_METHOD_HINTS = {
    "mathematical_induction": (
        "Ask for a proof by mathematical induction showing the base case, inductive hypothesis, and inductive step."
    ),
    "contradiction_or_contrapositive": (
        "State a number-theory or inequality implication proved via contrapositive or contradiction."
    ),
    "direct_or_divisibility_proof": (
        "Prove a direct algebraic, parity, or divisibility statement for all integers n."
    ),
    "pseudocode_algorithm": (
        "Trace or verify a short pseudocode loop testing divisibility or computing a partial sum."
    ),
}


def build_track_instruction(track: str, relation: str = "", method: str = "") -> str:
    return select_specialist_hint(
        SPECIALIST_METHOD_HINTS,
        relation,
        method,
        "construct a single-part Specialist proof using direct deduction, contrapositive, contradiction, or induction.",
    )
