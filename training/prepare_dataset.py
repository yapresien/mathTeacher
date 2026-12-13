import json
from pathlib import Path
import sys

sys.path.append(str(Path(__file__).resolve().parent.parent))
from app.curriculum_profiles import get_board_profile

BANK_PATH = Path("training/data/syllabus_bank.jsonl")
OUT_PATH = Path("training/data/train.jsonl")

def build_training_file() -> None:
    kept = 0
    skipped = 0

    with BANK_PATH.open("r", encoding="utf-8") as src, OUT_PATH.open("w", encoding="utf-8") as dst:
        for line in src:
            line = line.strip()
            if not line:
                continue
            item = json.loads(line)

            q_text = (item.get("question_text") or "").strip()
            q_latex = (item.get("question_latex") or "").strip()
            ans_latex = (item.get("exact_answer_latex") or "").strip()

            # Drop incomplete rows or rows referencing missing diagrams
            if not q_text or not q_latex or not ans_latex:
                skipped += 1
                continue
            if item.get("diagram_path") and not item.get("diagram_verified"):
                skipped += 1
                continue

            board = (item.get("board") or "VCE").upper()
            profile = get_board_profile(board)
            topic = item.get("topic", "Differentiation")
            sub_skill = item.get("sub_skill", "")
            style = item.get("question_style", "Exam 1 (Tech-Free)")
            marks = int(item.get("marks", 3))

            system_msg = (
                f"You are an expert Grade 12 Mathematics teacher and exam writer for {profile.display_name}.\n"
                f"{profile.notation_rules}\n"
                f"{profile.pedagogy_notes}\n"
                "Reply using ONLY <marks>, <text>, <latex>, and <answer> XML tags."
            )
            user_msg = (
                f"Topic: {topic}\n"
                f"Sub-skill: {sub_skill}\n"
                f"Exam Format / Style: {style}\n"
                "Difficulty: Medium"
            )
            assistant_msg = (
                f"<marks>{marks}</marks>\n"
                f"<text>{q_text}</text>\n"
                f"<latex>{q_latex}</latex>\n"
                f"<answer>{ans_latex}</answer>"
            )

            record = {
                "messages": [
                    {"role": "system", "content": system_msg},
                    {"role": "user", "content": user_msg},
                    {"role": "assistant", "content": assistant_msg},
                ]
            }
            dst.write(json.dumps(record, ensure_ascii=False) + "\n")
            kept += 1

    print(f"Prepared {kept} training pairs in {OUT_PATH} (skipped {skipped}).")

if __name__ == "__main__":
    build_training_file()
