import json
import random
from pathlib import Path
from typing import Dict, Any, List, Optional
from app.services.scope_loader import get_active_scope_pack

class SACGenerator:
    """Generates timed SAC (School-Assessed Coursework) and Mock exam papers with hints, solutions, and feedback criteria."""

    def __init__(self, pack_id: str = "vce-2023-2027"):
        self.pack = get_active_scope_pack(pack_id)

    def load_question_bank(self, bank_path: Path) -> List[Dict[str, Any]]:
        if not bank_path.exists():
            return []
        questions = []
        with bank_path.open("r", encoding="utf-8") as f:
            for line in f:
                if line.strip():
                    try:
                        questions.append(json.loads(line))
                    except Exception:
                        continue
        return questions

    def generate_sac_paper(
        self,
        subject: str,
        topic: Optional[str] = None,
        tier: str = "Exam 2 (Tech-Active)",
        num_questions: int = 5,
        bank_path: Path = Path("training/artifacts/past_exams_sft.jsonl")
    ) -> Dict[str, Any]:
        
        candidates = self.load_question_bank(bank_path)
        
        # Filter by subject and optional topic
        filtered = [
            q for q in candidates 
            if q.get("subject", "").lower() == subject.lower() 
            and (not topic or q.get("topic", "").lower() == topic.lower())
        ]

        # Fallback simulated questions if bank is empty
        if not filtered:
            filtered = [
                {
                    "pack_id": self.pack.pack_id,
                    "rule_hash": self.pack.content_hash,
                    "subject": subject,
                    "topic": topic or "differentiation",
                    "tier": tier,
                    "prompt": "Find the derivative of f(x) = x^3 - 3x^2 + 2 for x in real numbers.",
                    "solution": "f'(x) = 3x^2 - 6x",
                    "hint": "Use the power rule for each term: d/dx(x^n) = n x^(n-1).",
                    "feedback_criteria": self.pack.notation_rules
                }
            ]

        selected_questions = random.sample(filtered, min(num_questions, len(filtered)))

        paper = {
            "pack_id": self.pack.pack_id,
            "rule_hash": self.pack.content_hash,
            "board": self.pack.board,
            "subject": subject,
            "topic": topic,
            "tier": tier,
            "total_marks": sum(random.randint(1, 4) for _ in selected_questions),
            "questions": selected_questions
        }

        return paper

if __name__ == "__main__":
    generator = SACGenerator()
    paper = generator.generate_sac_paper(subject="methods", topic="differentiation", num_questions=3)
    print(json.dumps(paper, indent=2))
