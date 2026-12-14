import argparse
from collections import defaultdict
import json
from pathlib import Path
import random
import re
import sys

sys.path.append(str(Path(__file__).resolve().parents[2]))
from training.topics import TOPIC_REGISTRY
from training.topics.base import normalize_vce_log_notation

QUESTION_ACTION_RE = re.compile(
    r"\b(?:find|show|prove|differentiate|determine|calculate|evaluate|state|verify|obtain|deduce|hence|express)\b|\?",
    flags=re.IGNORECASE,
)

SOLUTION_LEAK_RE = re.compile(
    r"\b(?:Differentiating|Integrating|Replacing\s+x\s+by|Solution)\b[,:]?",
    flags=re.IGNORECASE,
)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--topic", required=True)
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()

    topic_mod = TOPIC_REGISTRY[args.topic]
    bank_path = Path("training/artifacts") / args.topic / "bank.jsonl"
    out_path = Path("training/artifacts") / args.topic / "train.jsonl"
    out_path.parent.mkdir(parents=True, exist_ok=True)

    rng = random.Random(args.seed)
    buckets = defaultdict(list)
    skipped = 0

    for line in bank_path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        item = json.loads(line)
        q_text = re.sub(
            r"^(?:Q|Question)\s*\d+[\.:]\s*",
            "",
            (item.get("question_text") or "").strip(),
            flags=re.IGNORECASE,
        )
        q_text = normalize_vce_log_notation(q_text)
        q_latex = normalize_vce_log_notation(item.get("question_latex") or "")
        ans_latex = normalize_vce_log_notation(item.get("exact_answer_latex") or "")

        if not q_text or not q_latex or not ans_latex or SOLUTION_LEAK_RE.search(q_text) or not QUESTION_ACTION_RE.search(q_text):
            skipped += 1
            continue
        if item.get("diagram_path") and not item.get("diagram_verified"):
            skipped += 1
            continue
        haystack = f"{item.get('topic', '')} {item.get('sub_skill', '')} {q_text}"
        if not topic_mod.TOPIC_FILTER_RE.search(haystack):
            skipped += 1
            continue

        cls = topic_mod.classify(q_text, q_latex, ans_latex)
        track_rule = topic_mod.build_track_instruction(cls.track, cls.relation_form, cls.rule_composition)
        system_msg = (
            "You are an expert Grade 12 Mathematics teacher and exam writer.\n"
            "Always write natural logarithms as \\log_e(x) and exact values using surds, \\pi, and fractions.\n"
            f"{track_rule}\n"
            "Write ONLY the unsolved question prompt in <text> (1-2 sentences, inline math inside \\( ... \\)).\n"
            "Reply using ONLY <marks>, <text>, <latex>, and <answer> XML tags."
        )
        user_msg = (
            f"Topic: {cls.topic}\n"
            f"Track: {cls.track}\n"
            f"Relation: {cls.relation_form}\n"
            f"Method: {cls.rule_composition}\n"
            f"Marks: {cls.marks}"
        )
        assistant_msg = (
            f"<marks>{cls.marks}</marks>\n"
            f"<text>{q_text}</text>\n"
            f"<latex>{q_latex}</latex>\n"
            f"<answer>{ans_latex}</answer>"
        )
        buckets[(cls.track, cls.marks)].append(
            {
                "messages": [
                    {"role": "system", "content": system_msg},
                    {"role": "user", "content": user_msg},
                    {"role": "assistant", "content": assistant_msg},
                ]
            }
        )

    if not buckets:
        out_path.write_text("", encoding="utf-8")
        print(f"Prepared 0 rows (skipped {skipped}).")
        return

    target_cap = max(len(v) for v in buckets.values())
    soft_floor = min(target_cap, max(4, target_cap // 2))
    balanced = []
    for key in sorted(buckets):
        track, marks = key
        rows = list(buckets[key])
        rng.shuffle(rows)
        capped_target = min(soft_floor, len(rows) * 3)
        if len(rows) < capped_target:
            rows = (rows * ((capped_target + len(rows) - 1) // len(rows)))[:capped_target]
        balanced.extend(rows)
        print(
            f"  Bucket {track:10s} | {marks} marks -> {len(rows)} rows (raw: {len(buckets[key])})"
        )

    rng.shuffle(balanced)
    with out_path.open("w", encoding="utf-8") as dst:
        for rec in balanced:
            dst.write(json.dumps(rec, ensure_ascii=False) + "\n")

    print(f"Prepared {len(balanced)} rows in {out_path} (skipped {skipped}).")


if __name__ == "__main__":
    main()
