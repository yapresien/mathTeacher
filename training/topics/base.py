from dataclasses import dataclass
import re
from typing import Dict, List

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
