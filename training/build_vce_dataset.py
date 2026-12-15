from collections import defaultdict
import json
from pathlib import Path
import random
import re
from typing import Dict, Iterable, List, Optional, Tuple
from training.topics import classify_question, get_topic_module, normalize_vce_log_notation
from training.topics.assessment import build_assessment_prompt_block

_MULTI_PART_RE = re.compile(r"(?:^|\s)\([a-d]\)\s+", flags=re.IGNORECASE)
_DECIMAL_ONLY_RE = re.compile(r"^[+-]?\d+\.\d+$")

def _canonical_key(question_latex: str) -> str:
    return re.sub(r"\s+", "", (question_latex or "").lower())

def _format_completion(marks: int, text: str, latex: str, answer: str) -> str:
    return (
        f"<marks>{marks}</marks>\n"
        f"<text>{text}</text>\n"
        f"<latex>{latex}</latex>\n"
        f"<answer>{answer}</answer>"
    )

def gate_candidate(row: Dict[str, object]) -> Optional[Dict[str, object]]:
    """Validate and canonically relabel a candidate training item."""
    raw_topic = str(row.get("topic") or "differentiation")
    topic_slug = get_topic_module(raw_topic).TOPIC_SLUG
    exam_type = str(row.get("exam_type") or "EXAM_1").upper()

    text = normalize_vce_log_notation(str(row.get("question_text") or ""))
    latex = normalize_vce_log_notation(str(row.get("question_latex") or ""))
    answer = normalize_vce_log_notation(str(row.get("exact_answer_latex") or ""))

    if not text or not latex or not answer:
        return None
    if _MULTI_PART_RE.search(text):
        return None
    if exam_type == "EXAM_1" and _DECIMAL_ONLY_RE.match(answer.strip()):
        return None

    cls = classify_question(topic_slug, text, latex, answer)
    requested_track = str(row.get("track") or "").upper()
    if requested_track in {"METHODS", "SPECIALIST"} and cls.track != requested_track:
        return None

    assessment_block = build_assessment_prompt_block(topic_slug, exam_type)
    system_prompt = (
        "You are an expert Grade 12 VCE Mathematics teacher and exam writer.\n"
        f"{assessment_block}\n"
        "Reply using ONLY <marks>, <text>, <latex>, and <answer> XML tags."
    )
    user_prompt = (
        f"<task>generate</task>\n"
        f"<topic>{topic_slug}</topic>\n"
        f"<track>{cls.track}</track>\n"
        f"<sub_skill>{cls.rule_composition}</sub_skill>\n"
        f"<exam_type>{exam_type}</exam_type>\n"
        f"<marks>{cls.marks}</marks>"
    )

    return {
        "topic": topic_slug,
        "track": cls.track,
        "sub_skill": cls.rule_composition,
        "exam_type": exam_type,
        "marks": cls.marks,
        "dedup_key": f"{topic_slug}:{_canonical_key(latex)}",
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
            {"role": "assistant", "content": _format_completion(cls.marks, text, latex, answer)},
        ],
    }

def build_staged_datasets(
    candidates: Iterable[Dict[str, object]],
    out_dir: Path,
    max_per_topic_track: int = 400,
    seed: int = 42,
) -> Tuple[int, int, Dict[str, int]]:
    """Write Stage 1 (METHODS only) and Stage 2 (balanced METHODS + SPECIALIST) JSONL files."""
    seen = set()
    buckets: Dict[Tuple[str, str], List[Dict[str, object]]] = defaultdict(list)

    for raw in candidates:
        gated = gate_candidate(raw)
        if gated is None:
            continue
        key = str(gated["dedup_key"])
        if key in seen:
            continue
        seen.add(key)
        buckets[(str(gated["topic"]), str(gated["track"]))].append(gated)

    rng = random.Random(seed)
    stage1_rows: List[Dict[str, object]] = []
    stage2_rows: List[Dict[str, object]] = []
    counts: Dict[str, int] = {}

    for (topic_slug, track), rows in sorted(buckets.items()):
        rng.shuffle(rows)
        capped = rows[:max_per_topic_track]
        counts[f"{topic_slug}:{track}"] = len(capped)
        if track == "METHODS":
            stage1_rows.extend(capped)
        stage2_rows.extend(capped)

    rng.shuffle(stage1_rows)
    rng.shuffle(stage2_rows)

    out_dir.mkdir(parents=True, exist_ok=True)
    for filename, payload in (
        ("stage1_methods.jsonl", stage1_rows),
        ("stage2_mixed.jsonl", stage2_rows),
    ):
        target = out_dir / filename
        lines = [json.dumps({"messages": r["messages"]}, ensure_ascii=False) for r in payload]
        target.write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")

    return len(stage1_rows), len(stage2_rows), counts
