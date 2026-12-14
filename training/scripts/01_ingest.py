import argparse
import base64
import hashlib
import io
import json
import os
from pathlib import Path
import re
import sys
from PIL import Image
from openai import OpenAI

sys.path.append(str(Path(__file__).resolve().parents[2]))
from app.services.math_validator import parse_sympy

OLLAMA_URL = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434/v1")
VISION_MODEL = os.getenv("VLM_MODEL", "qwen2.5vl:7b")
client = OpenAI(base_url=OLLAMA_URL, api_key="ollama")

INGEST_PROMPT = r"""
Extract every worked example or exam question from this page for topic "{topic}" using ONLY repeated <item>...</item> XML blocks:

<item>
<sub_skill>Specific technique tested</sub_skill>
<style>Question style (e.g. Exam 1 Tech-Free, 3-Mark SA)</style>
<marks>3</marks>
<is_show_that>false</is_show_that>
<text>Unsolved question prompt with inline math wrapped in \( ... \)</text>
<latex>Core mathematical function, integral, or equation in clean LaTeX</latex>
<answer>Exact final answer in clean LaTeX</answer>
</item>
"""


def extract_tag(text: str, tag: str, default: str = "") -> str:
    m = re.search(rf"<{tag}>(.*?)</{tag}>", text, flags=re.DOTALL | re.IGNORECASE)
    return m.group(1).strip() if m else default


def image_to_b64(pil_img: Image.Image, max_dim: int = 1280) -> str:
    img = pil_img.convert("RGB")
    img.thumbnail((max_dim, max_dim), Image.Resampling.LANCZOS)
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=85)
    return base64.b64encode(buf.getvalue()).decode("utf-8")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--topic", required=True)
    args = parser.parse_args()

    in_dir = Path("training/inputs") / args.topic
    out_path = Path("training/artifacts") / args.topic / "bank.jsonl"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    if not in_dir.exists():
        print(f"No input folder at {in_dir}; nothing to ingest.")
        return

    seen = set()
    if out_path.exists():
        for line in out_path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                seen.add(json.loads(line).get("content_hash"))

    saved = 0
    with out_path.open("a", encoding="utf-8") as out_f:
        for path in sorted(in_dir.rglob("*")):
            if not path.is_file():
                continue
            pages = []
            if path.suffix.lower() in {".jpg", ".jpeg", ".png", ".webp"}:
                pages.append((path.name, Image.open(path)))
            elif path.suffix.lower() == ".pdf":
                import pypdfium2 as pdfium

                pdf = pdfium.PdfDocument(str(path))
                for idx in range(len(pdf)):
                    pages.append(
                        (f"{path.name}#p{idx + 1}", pdf[idx].render(scale=2.0).to_pil())
                    )

            for source_name, pil_img in pages:
                resp = client.chat.completions.create(
                    model=VISION_MODEL,
                    temperature=0.0,
                    max_tokens=1500,
                    extra_body={
                        "keep_alive": "30m",
                        "options": {"repeat_penalty": 1.15},
                    },
                    messages=[
                        {
                            "role": "system",
                            "content": INGEST_PROMPT.format(topic=args.topic),
                        },
                        {
                            "role": "user",
                            "content": [
                                {
                                    "type": "image_url",
                                    "image_url": {
                                        "url": f"data:image/jpeg;base64,{image_to_b64(pil_img)}"
                                    },
                                },
                                {
                                    "type": "text",
                                    "text": f"Source: {source_name}. Extract all unsolved questions and exact answers.",
                                },
                            ],
                        },
                    ],
                )
                raw = resp.choices[0].message.content or ""
                for block in re.findall(
                    r"<item>(.*?)</item>", raw, flags=re.DOTALL | re.IGNORECASE
                ):
                    q_text = extract_tag(block, "text")
                    q_latex = extract_tag(block, "latex")
                    ans_latex = extract_tag(block, "answer")
                    if not q_latex or not ans_latex:
                        continue
                    h = hashlib.sha256(
                        f"{args.topic}:{q_latex}:{ans_latex}".encode()
                    ).hexdigest()[:16]
                    if h in seen:
                        continue
                    seen.add(h)
                    rec = {
                        "content_hash": h,
                        "book_source": source_name,
                        "topic": args.topic,
                        "sub_skill": extract_tag(block, "sub_skill", "General"),
                        "question_style": extract_tag(block, "style", "Standard"),
                        "marks": int(
                            re.sub(r"\D", "", extract_tag(block, "marks", "3")) or 3
                        ),
                        "is_show_that": extract_tag(
                            block, "is_show_that", "false"
                        ).lower()
                        == "true",
                        "sympy_verified": (parse_sympy(q_latex) is not None)
                        or (parse_sympy(ans_latex) is not None),
                        "question_text": q_text,
                        "question_latex": q_latex,
                        "exact_answer_latex": ans_latex,
                    }
                    out_f.write(json.dumps(rec, ensure_ascii=False) + "\n")
                    saved += 1

    print(f"Ingested {saved} new rows into {out_path}")


if __name__ == "__main__":
    main()
