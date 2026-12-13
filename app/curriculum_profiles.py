from dataclasses import dataclass
from typing import Dict, List

@dataclass(frozen=True)
class BoardProfile:
    board_id: str
    display_name: str
    notation_rules: str
    exam_tiers: List[str]
    precision_mode: str        # "EXACT" or "NUMERIC_3DP"
    pedagogy_notes: str

BOARD_PROFILES: Dict[str, BoardProfile] = {
    "VCE": BoardProfile(
        board_id="VCE",
        display_name="VCE Mathematical Methods & Specialist (VCAA)",
        notation_rules=(
            "Always write natural logarithms as \\log_e(x), never \\ln(x). "
            "Use exact surds, \\pi, and fractions. Write inverse trig as \\sin^{-1}(x)."
        ),
        exam_tiers=["Exam 1 (Tech-Free)", "Exam 2 (Tech-Active)"],
        precision_mode="EXACT",
        pedagogy_notes=(
            "Follow VCAA study design conventions. Include domain restrictions "
            "(e.g., x \\in [0, 2\\pi]) and mark allocations (1 to 4 marks)."
        ),
    ),
    "CBSE": BoardProfile(
        board_id="CBSE",
        display_name="CBSE Class 12 Mathematics (NCERT / Board Pattern)",
        notation_rules=(
            "Write natural logarithms as \\log(x) or \\log x (base e implied). "
            "Write inverse trig as \\sin^{-1} x, \\tan^{-1} x."
        ),
        exam_tiers=["1-Mark MCQ", "2-Mark VSA", "3-Mark SA", "5-Mark Long Answer"],
        precision_mode="EXACT",
        pedagogy_notes=(
            "Follow NCERT & CBSE Board marking schemes. Emphasize explicit theorem/rule "
            "statements, 'Prove that / Show that' derivations, and step-by-step substitution."
        ),
    ),
    "AP": BoardProfile(
        board_id="AP",
        display_name="AP Calculus AB & BC (College Board)",
        notation_rules=(
            "Write natural logarithms as \\ln(x). Use \\arctan(x) or \\tan^{-1}(x). "
            "Include '+ C' for indefinite integrals."
        ),
        exam_tiers=["MCQ (No Calculator)", "FRQ (Calculator Active)"],
        precision_mode="NUMERIC_3DP",
        pedagogy_notes=(
            "Follow College Board AP Calculus scoring guidelines. Focus on setup of "
            "integrals/derivatives, justification via IVT/MVT, and 3-decimal-place accuracy."
        ),
    ),
}

def get_board_profile(board_id: str) -> BoardProfile:
    return BOARD_PROFILES.get(board_id.upper(), BOARD_PROFILES["VCE"])
