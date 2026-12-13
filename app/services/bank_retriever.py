import json
import os
import random
import re
from typing import Dict, List

BANK_PATH = os.getenv("SYLLABUS_BANK_PATH", "training/data/syllabus_bank.jsonl")


def _extract_keywords(topic: str) -> List[str]:
    words = [w for w in re.findall(r"[a-zA-Z]{4,}", topic.lower()) if w not in {"rules", "with", "from", "and"}]
    return words or [topic.lower().strip()]


def load_exemplars(
    board: str,
    topic: str,
    exam_type: str = "",
    limit: int = 3,
) -> List[Dict]:
    """Retrieve matching book/exam questions from syllabus_bank.jsonl."""
    if not os.path.exists(BANK_PATH):
        return []

    board_upper = board.upper()
    keywords = _extract_keywords(topic)
    board_rows: List[Dict] = []
    topic_matches: List[Dict] = []

    with open(BANK_PATH, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                item = json.loads(line)
            except json.JSONDecodeError:
                continue

            if item.get("board", "").upper() != board_upper:
                continue
            board_rows.append(item)

            haystack = f"{item.get('topic', '')} {item.get('sub_skill', '')}".lower()
            if any(kw in haystack for kw in keywords):
                topic_matches.append(item)

    pool = topic_matches if topic_matches else board_rows
    if not pool:
        return []

    tier_matches = [
        m
        for m in pool
        if exam_type and exam_type.lower().split()[0] in m.get("question_style", "").lower()
    ]
    selected_pool = tier_matches if len(tier_matches) >= limit else pool
    return random.sample(selected_pool, min(limit, len(selected_pool)))
