from dataclasses import dataclass
import re
from typing import Dict, List, Sequence

# Shared overlapping Specialist regex fragments (single source of truth)
INVERSE_CIRCULAR_TRIG_RE = (
    r"\\(?:arcsin|arccos|arctan|sin\s*\^\s*\{?-1\}?|cos\s*\^\s*\{?-1\}?|tan\s*\^\s*\{?-1\}?)"
)
RECIPROCAL_TRIG_STRICT_RE = r"\\(?:csc|cosec|cot)\b|\\sec(?!\s*\^\s*\{?2\}?)"
RECIPROCAL_TRIG_ANY_RE = r"\\(?:csc|cosec|sec|cot)\b"
COMPLEX_NOTATION_RE = (
    r"\\(?:operatorname|text)\s*\{\s*(?:cis|Re|Im|Arg)\s*\}|\bcis\s*\("
    r"|\bargand\b|\bde\s+moivre\b|\bcomplex\s+(?:number|plane|conjugate|root)s?\b"
)
PARAMETRIC_XY_RE = (
    r"\bx\s*=[^,\n]*\bt\b[^,\n]*[,;\s]+y\s*=[^,\n]*\bt\b"
    r"|\by\s*=[^,\n]*\bt\b[^,\n]*[,;\s]+x\s*=[^,\n]*\bt\b"
)
PARTIAL_FRACTIONS_RE = r"\bpartial\s+fractions?\b"


@dataclass(frozen=True)
class TopicClassification:
    topic: str
    track: str                  # "METHODS" or "SPECIALIST"
    relation_form: str
    rule_composition: str
    marks: int                  # 1..5
    promoted_reasons: List[str]

    def to_meta(self) -> Dict[str, object]:
        return {
            "topic": self.topic,
            "track": self.track,
            "relation_form": self.relation_form,
            "rule_composition": self.rule_composition,
            "marks": self.marks,
            "promoted_reasons": self.promoted_reasons,
        }


def normalize_vce_log_notation(text: str) -> str:
    """Normalize \\ln and base-e \\log calls into VCAA \\log_e notation."""
    out = re.sub(r"\\ln\b", r"\\log_e", text or "")
    out = re.sub(r"\\log(?!\s*_)\s*(?=\(|\\left|[a-zA-Z0-9])", r"\\log_e ", out)
    return out.strip()


def compute_rubric_marks(
    combined: str,
    concept_count: int,
    is_specialist: bool,
    extra_cue_re: str,
) -> int:
    """Deterministic 1..5 VCAA mark rubric shared across topic modules."""
    score = 1 + concept_count
    if extra_cue_re and re.search(extra_cue_re, combined, flags=re.IGNORECASE):
        score += 1
    if re.search(r"\b(?:show\s+that|prove\s+that|hence)\b", combined, flags=re.IGNORECASE):
        score += 1
    if is_specialist:
        score = max(score, 3)
    return max(1, min(5, score))


def select_specialist_hint(
    hints: Dict[str, str],
    relation: str,
    method: str,
    fallback: str,
) -> str:
    """Resolve the most specific Specialist generation instruction."""
    for key, hint in hints.items():
        if key in method or key.split("_")[0] in relation:
            return f"SPECIALIST scope REQUIRED: {hint}"
    return f"SPECIALIST scope REQUIRED: {fallback}"
