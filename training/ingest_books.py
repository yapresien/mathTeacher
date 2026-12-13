import base64
import hashlib
import io
import json
import os
import re
import sys
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor, as_completed
from pathlib import Path
from openai import OpenAI
from PIL import Image, ImageOps

LLM_WORKERS = int(os.getenv("INGEST_LLM_WORKERS", "2"))
CPU_WORKERS = os.cpu_count() or 4

# Allow importing app.services.math_validator for automatic SymPy quality checks
sys.path.append(str(Path(__file__).resolve().parent.parent))
from app.services.math_validator import parse_sympy

OLLAMA_URL = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434/v1")
VISION_MODEL = os.getenv("VLM_MODEL", "qwen2.5vl:7b")
INPUT_ROOT = Path("training/books_input")
OUTPUT_BANK = Path("training/data/syllabus_bank.jsonl")
DIAGRAM_DIR = Path("static/diagrams")

OUTPUT_BANK.parent.mkdir(parents=True, exist_ok=True)
DIAGRAM_DIR.mkdir(parents=True, exist_ok=True)

client = OpenAI(base_url=OLLAMA_URL, api_key="ollama")

INGEST_PROMPT = r"""
You are a curriculum digitizer for Grade 12 Mathematics ({board}).
Extract every worked example or exam question from this page that includes a concrete answer, using ONLY repeated <item>...</item> XML blocks:

<item>
<topic>Main topic (e.g. Differentiation, Integration, Circular Functions)</topic>
<sub_skill>Specific technique tested (e.g. Chain rule with log_e, Logarithmic differentiation)</sub_skill>
<style>Exam or question style (e.g. Exam 1 Tech-Free, 3-Mark SA, 5-Mark Long Answer)</style>
<marks>3</marks>
<is_show_that>false</is_show_that>
<has_diagram>false</has_diagram>
<bbox_2d></bbox_2d>
<text>Question prompt in plain English with any inline math wrapped in \( ... \)</text>
<latex>ONLY the given mathematical function, integral, or equation in clean LaTeX</latex>
<answer>Exact final answer in clean LaTeX</answer>
</item>

Rules:
- Extract ALL complete questions visible on the page. Skip theory summaries and exercises without answers.
- Set <is_show_that>true</is_show_that> if the question asks to "Show that..." or "Prove that...".
- If the question relies on a graph or diagram, set <has_diagram>true</has_diagram> and put its normalized 0-1000 bounding box inside <bbox_2d>ymin, xmin, ymax, xmax</bbox_2d>.
- Preserve board notation (\log_e for VCE, \log for CBSE, \ln for AP).
"""


def save_diagram_crop(
    pil_img: Image.Image,
    bbox_str: str,
    content_hash: str,
    pad_px: int = 16,
) -> str:
    """Crop a normalized [ymin, xmin, ymax, xmax] (0-1000) region and save as PNG."""
    nums = [int(n) for n in re.findall(r"\d+", bbox_str)]
    if len(nums) != 4:
        return ""

    ymin, xmin, ymax, xmax = nums
    w, h = pil_img.size
    left = max(0, int((xmin / 1000) * w) - pad_px)
    top = max(0, int((ymin / 1000) * h) - pad_px)
    right = min(w, int((xmax / 1000) * w) + pad_px)
    bottom = min(h, int((ymax / 1000) * h) + pad_px)

    if right - left < 40 or bottom - top < 40:
        return ""

    out_path = DIAGRAM_DIR / f"{content_hash}.png"
    pil_img.crop((left, top, right, bottom)).save(out_path, format="PNG")
    return f"/static/diagrams/{content_hash}.png"


def extract_tag(text: str, tag: str, default: str = "") -> str:
    m = re.search(rf"<{tag}>(.*?)</{tag}>", text, flags=re.DOTALL | re.IGNORECASE)
    return m.group(1).strip() if m else default


def image_to_b64(pil_img: Image.Image, max_dim: int = 1280) -> str:
    img = pil_img.convert("RGB")
    img.thumbnail((max_dim, max_dim), Image.Resampling.LANCZOS)
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=85)
    return base64.b64encode(buf.getvalue()).decode("utf-8")


def load_existing_hashes() -> set:
    seen = set()
    if OUTPUT_BANK.exists():
        with open(OUTPUT_BANK, "r", encoding="utf-8") as f:
            for line in f:
                try:
                    rec = json.loads(line)
                    if rec.get("content_hash"):
                        seen.add(rec["content_hash"])
                except Exception:
                    pass
    return seen


def render_task(task: tuple) -> tuple:
    """Runs in a CPU worker process: renders one PDF page or loads one image."""
    kind, path_str, page_idx, board, source_name = task
    if kind == "pdf":
        import pypdfium2 as pdfium

        pdf = pdfium.PdfDocument(path_str)
        pil_img = pdf[page_idx].render(scale=2.0).to_pil().convert("RGB")
    else:
        with Image.open(path_str) as raw_img:
            pil_img = ImageOps.exif_transpose(raw_img).convert("RGB")
    return board, source_name, pil_img, image_to_b64(pil_img)


def fetch_page_xml(board: str, source_name: str, b64_img: str) -> str:
    resp = client.chat.completions.create(
        model=VISION_MODEL,
        temperature=0.0,
        max_tokens=1500,
        extra_body={"keep_alive": "30m", "options": {"repeat_penalty": 1.15}},
        messages=[
            {"role": "system", "content": INGEST_PROMPT.format(board=board)},
            {
                "role": "user",
                "content": [
                    {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b64_img}"}},
                    {"type": "text", "text": f"Board: {board}. Source: {source_name}. Extract all math questions."},
                ],
            },
        ],
    )
    return resp.choices[0].message.content or ""


def save_blocks(
    raw: str,
    pil_img: Image.Image,
    board: str,
    source_name: str,
    seen_hashes: set,
    out_file,
) -> int:
    items = re.findall(r"<item>(.*?)</item>", raw, flags=re.DOTALL | re.IGNORECASE)
    saved = 0

    for block in items:
        q_text = extract_tag(block, "text")
        q_latex = extract_tag(block, "latex")
        ans_latex = extract_tag(block, "answer")
        if not q_latex or not ans_latex or "not provided" in ans_latex.lower():
            continue

        content_hash = hashlib.sha256(f"{board}:{q_latex}:{ans_latex}".encode()).hexdigest()[:16]
        if content_hash in seen_hashes:
            continue

        has_diagram = extract_tag(block, "has_diagram", "false").lower() == "true"
        bbox_str = extract_tag(block, "bbox_2d")
        diagram_path = (
            save_diagram_crop(pil_img, bbox_str, content_hash)
            if has_diagram and bbox_str
            else ""
        )

        # Skip diagram-dependent questions only if no diagram crop was saved
        references_diagram = "is shown" in q_text.lower() or "figure" in q_text.lower()
        if references_diagram and not diagram_path:
            continue

        seen_hashes.add(content_hash)
        sympy_ok = (parse_sympy(q_latex) is not None) or (parse_sympy(ans_latex) is not None)

        marks_str = extract_tag(block, "marks", "3")
        record = {
            "content_hash": content_hash,
            "board": board,
            "book_source": source_name,
            "topic": extract_tag(block, "topic", "Calculus"),
            "sub_skill": extract_tag(block, "sub_skill", "General"),
            "question_style": extract_tag(block, "style", "Standard"),
            "marks": int(re.sub(r"\D", "", marks_str) or 3),
            "is_show_that": extract_tag(block, "is_show_that", "false").lower() == "true",
            "sympy_verified": sympy_ok,
            "question_text": q_text,
            "question_latex": q_latex,
            "exact_answer_latex": ans_latex,
            "diagram_path": diagram_path,
        }
        out_file.write(json.dumps(record, ensure_ascii=False) + "\n")
        saved += 1

    out_file.flush()
    return saved

def run_ingestion() -> None:
    tasks = []
    for board_dir in sorted(INPUT_ROOT.iterdir()):
        if not board_dir.is_dir():
            continue
        board = board_dir.name.upper()

        for img_path in sorted(board_dir.glob("*.*")):
            if img_path.suffix.lower() in {".jpg", ".jpeg", ".png", ".webp"}:
                tasks.append(("img", str(img_path), 0, board, img_path.name))

        pdf_files = sorted(board_dir.glob("*.pdf"))
        if pdf_files:
            import pypdfium2 as pdfium

            for pdf_path in pdf_files:
                pdf = pdfium.PdfDocument(str(pdf_path))
                page_count = len(pdf)
                pdf.close()
                for page_idx in range(page_count):
                    tasks.append(
                        (
                            "pdf",
                            str(pdf_path),
                            page_idx,
                            board,
                            f"{pdf_path.name}#p{page_idx + 1}",
                        )
                    )

    if not tasks:
        print(f"No images or PDFs found under {INPUT_ROOT}.")
        return

    seen_hashes = load_existing_hashes()
    total_saved = 0

    with (
        open(OUTPUT_BANK, "a", encoding="utf-8") as out_f,
        ProcessPoolExecutor(max_workers=CPU_WORKERS) as cpu_pool,
        ThreadPoolExecutor(max_workers=LLM_WORKERS) as llm_pool,
    ):
        rendered = [cpu_pool.submit(render_task, task) for task in tasks]
        in_flight = {}
        for r_fut in as_completed(rendered):
            board, source_name, pil_img, b64_img = r_fut.result()
            l_fut = llm_pool.submit(fetch_page_xml, board, source_name, b64_img)
            in_flight[l_fut] = (board, source_name, pil_img)

        for l_fut in as_completed(in_flight):
            board, source_name, pil_img = in_flight[l_fut]
            try:
                count = save_blocks(
                    l_fut.result(), pil_img, board, source_name, seen_hashes, out_f
                )
                print(f"[{board}] {source_name}: +{count} questions")
                total_saved += count
            except Exception as exc:
                print(f"[{board}] {source_name}: skipped ({exc})")

    print(f"\nDone! Added {total_saved} new questions to {OUTPUT_BANK}.")


if __name__ == "__main__":
    run_ingestion()
