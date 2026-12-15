import json
from pathlib import Path
import re
from typing import Dict, Iterable, List, Tuple
from training.topics.base import normalize_vce_log_notation

DEFAULT_INPUT_NAME = "cambridge_methods.txt"
DEFAULT_OUTPUT_PATH = Path("data/sft/methods_book_candidates.jsonl")

_DIGIT_GLYPHS = {
    "zero": "0",
    "one": "1",
    "two": "2",
    "three": "3",
    "four": "4",
    "five": "5",
    "six": "6",
    "seven": "7",
    "eight": "8",
    "nine": "9",
}
_LF_GLYPH_RE = re.compile(
    r"/(zero|one|two|three|four|five|six|seven|eight|nine)\.(?:lf|osf|tab|tosf)"
)
_PAGE_HEADER_RE = re.compile(r"^===\s*BOOK PAGE\s+(\d+)\s+\(PDF\s+\d+\)\s*===$")
_EXAMPLE_MARKER_RE = re.compile(r"(?:Worked\s+Example|Example)\s+\d+", flags=re.IGNORECASE)
_MULTI_PART_RE = re.compile(r"(?:^|\s)\([a-d]\)\s+", flags=re.IGNORECASE)
_MATH_EXPR_RE = re.compile(
    r"([A-Za-z]\s*\(x\)\s*=\s*[^\n,;]+|\by\s*=\s*[^\n,;]+|\\int[^\n,;]+)"
)
_FALLBACK_MATH_EXPR_RE = re.compile(r"([^\n,;]*[x\^\\][^\n,;]*)")
_FINAL_EQ_RE = re.compile(r"=\s*([^\n,;]{1,40})\s*$")
_STOP_LINE_RE = re.compile(
    r"^(?:Exercise\s+\d|Using\s+the\s+TI|Using\s+the\s+ClassPad|Review\s+of\s+Chapter|===)",
    flags=re.IGNORECASE,
)

def decode_cambridge_pdf_text(text: str) -> str:
    """Strip NUL bytes and decode Cambridge /digit.lf PostScript glyphs and ligatures."""
    cleaned = (text or "").replace("\x00", "")
    cleaned = _LF_GLYPH_RE.sub(lambda m: _DIGIT_GLYPHS[m.group(1)], cleaned)
    cleaned = (
        cleaned.replace("\ufb01", "fi")
        .replace("\ufb02", "fl")
        .replace("\ufb00", "ff")
        .replace("\u2212", "-")
    )
    return cleaned

def _clean_whitespace(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "")).strip()

def _extract_stem_and_solution(lines: List[str], marker_idx: int) -> Tuple[str, str]:
    """Handle both trailing margin badge ('<stem>.Example 1') and heading ('Example 1\\n<stem>')."""
    marker_line = lines[marker_idx]
    m = _EXAMPLE_MARKER_RE.search(marker_line)
    before = marker_line[: m.start()].strip() if m else ""
    after = marker_line[m.end() :].strip() if m else ""

    stem_parts: List[str] = []
    sol_start = marker_idx + 1

    if before:
        # Walk backwards up to 4 lines for the start of the question stem above the margin badge
        back: List[str] = [before]
        for k in range(marker_idx - 1, max(-1, marker_idx - 5), -1):
            prev = lines[k].strip()
            if not prev or prev in {"O", "x", "y"} or prev.endswith("Solution"):
                break
            if re.match(r"^(?:That\s+is:|average\s+rate\s+of\s+change\s*=)", prev, flags=re.I):
                break
            back.append(prev)
            if re.match(
                r"^(?:Find|Calculate|Determine|Evaluate|Solve|Differentiate|Integrate|Sketch|State|Show|Express|Let|If|For|Given|A|An|The)\b",
                prev,
            ):
                break
        stem_parts = list(reversed(back))
    else:
        if after:
            stem_parts.append(after)
        for k in range(marker_idx + 1, min(len(lines), marker_idx + 8)):
            cur = lines[k].strip()
            if re.match(r"^Solution\b", cur, flags=re.IGNORECASE):
                sol_start = k + 1
                break
            if cur:
                stem_parts.append(cur)
            sol_start = k + 1

    # Advance past standalone 'Solution' / 'Explanation' headers
    while sol_start < len(lines) and re.match(
        r"^(?:Solution|Explanation)\b", lines[sol_start].strip(), flags=re.IGNORECASE
    ):
        sol_start += 1

    answer = ""
    for k in range(sol_start, min(len(lines), sol_start + 12)):
        cur = lines[k].strip()
        if not cur:
            continue
        if _STOP_LINE_RE.match(cur) or _EXAMPLE_MARKER_RE.search(cur):
            break
        eq_m = _FINAL_EQ_RE.search(cur)
        if eq_m:
            cand = eq_m.group(1).strip().rstrip(".")
            if cand and len(cand) <= 32:
                answer = cand

    stem = normalize_vce_log_notation(_clean_whitespace(" ".join(stem_parts)))
    return stem, normalize_vce_log_notation(answer)

def extract_methods_candidates_from_text(
    topic_slug: str,
    raw_text: str,
    source_name: str = DEFAULT_INPUT_NAME,
) -> List[Dict[str, object]]:
    """Extract single-part Methods worked-example prompts and printed final answers."""
    rows: List[Dict[str, object]] = []
    current_page = 0
    page_lines: List[str] = []

    def _flush_page(page_num: int, lines: List[str]) -> None:
        if not lines:
            return
        for idx, line in enumerate(lines):
            if not _EXAMPLE_MARKER_RE.search(line):
                continue
            stem, printed_ans = _extract_stem_and_solution(lines, idx)
            if len(stem) < 12 or _MULTI_PART_RE.search(stem):
                continue
            if stem.lower().startswith(("solution", "explanation")):
                continue
            expr_m = _MATH_EXPR_RE.search(stem) or _FALLBACK_MATH_EXPR_RE.search(stem)
            if not expr_m:
                continue
            rows.append(
                {
                    "source": source_name,
                    "book_page": page_num,
                    "topic": topic_slug,
                    "track": "METHODS",
                    "exam_type": "EXAM_1",
                    "question_text": stem,
                    "question_latex": normalize_vce_log_notation(
                        expr_m.group(1).strip().rstrip(".")
                    ),
                    "exact_answer_latex": printed_ans,
                }
            )

    for line in decode_cambridge_pdf_text(raw_text).splitlines():
        header_m = _PAGE_HEADER_RE.match(line.strip())
        if header_m:
            _flush_page(current_page, page_lines)
            current_page = int(header_m.group(1))
            page_lines = []
        else:
            page_lines.append(line)
    _flush_page(current_page, page_lines)
    return rows

def extract_methods_book_candidates(
    book_pages_dir: Path = Path("data/book_pages"),
    out_jsonl: Path = DEFAULT_OUTPUT_PATH,
    input_filename: str = DEFAULT_INPUT_NAME,
) -> Dict[str, int]:
    """Scan per-topic cambridge_methods.txt files and write raw candidate JSONL."""
    all_rows: List[Dict[str, object]] = []
    counts: Dict[str, int] = {}

    for topic_dir in sorted(p for p in book_pages_dir.iterdir() if p.is_dir()):
        src_file = topic_dir / input_filename
        if not src_file.exists():
            continue
        extracted = extract_methods_candidates_from_text(
            topic_slug=topic_dir.name,
            raw_text=src_file.read_text(encoding="utf-8", errors="ignore"),
            source_name=input_filename,
        )
        counts[topic_dir.name] = len(extracted)
        all_rows.extend(extracted)

    out_jsonl.parent.mkdir(parents=True, exist_ok=True)
    lines: Iterable[str] = (json.dumps(r, ensure_ascii=False) for r in all_rows)
    out_jsonl.write_text("\n".join(lines) + ("\n" if all_rows else ""), encoding="utf-8")
    return counts

if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(
        description="Extract single-part candidate stems from Cambridge VCE Methods split pages."
    )
    parser.add_argument("--book-pages", type=Path, default=Path("data/book_pages"))
    parser.add_argument("--out", type=Path, default=DEFAULT_OUTPUT_PATH)
    args = parser.parse_args()
    summary = extract_methods_book_candidates(args.book_pages, args.out)
    print("Methods candidate counts:", summary)
