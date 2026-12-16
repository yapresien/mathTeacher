import json
from pathlib import Path
import random
from typing import Dict, List

def load_exemplars(
    board: str = "VCE",
    topic: str = "Differentiation",
    exam_type: str = "",
    limit: int = 8,
) -> List[Dict]:
    """Load matching textbook exemplars from training/artifacts/<topic>/bank.jsonl."""
    from training.topics import get_topic_module

    slug = get_topic_module(topic or "differentiation").TOPIC_SLUG
    candidates = [
        Path("training/artifacts") / slug / "bank.jsonl",
        Path("training/data/syllabus_bank.jsonl"),
    ]
    bank_path = next((p for p in candidates if p.exists()), None)
    if not bank_path:
        return []

    rows: List[Dict] = []
    for line in bank_path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        item = json.loads(line)
        if board and item.get("board") and item["board"].upper() != board.upper():
            continue
        rows.append(item)

    if not rows:
        return []

    random.shuffle(rows)
    return rows[:limit]
