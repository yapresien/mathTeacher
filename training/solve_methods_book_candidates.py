import json
from pathlib import Path
from typing import Dict, Iterable, List, Tuple
from app.services.math_validator import solve_reference_latex
from training.build_vce_dataset import build_staged_datasets
from training.extract_methods_book_candidates import (
    DEFAULT_OUTPUT_PATH as DEFAULT_CANDIDATES_PATH,
    extract_methods_book_candidates,
)
from training.topics.base import normalize_vce_log_notation

DEFAULT_VERIFIED_PATH = Path("data/sft/methods_book_verified.jsonl")

def solve_methods_candidates(
    candidates: Iterable[Dict[str, object]],
) -> Tuple[List[Dict[str, object]], Dict[str, int]]:
    """Populate exact_answer_latex using SymPy reference solving."""
    solved: List[Dict[str, object]] = []
    counts: Dict[str, int] = {}

    for row in candidates:
        topic = str(row.get("topic") or "differentiation")
        latex = str(row.get("question_latex") or "").strip()
        existing = str(row.get("exact_answer_latex") or "").strip()
        ref = existing or (solve_reference_latex(latex, topic.upper()) or "")
        ref = normalize_vce_log_notation(ref.strip())
        if not ref:
            continue
        enriched = dict(row)
        enriched["exact_answer_latex"] = ref
        solved.append(enriched)
        counts[topic] = counts.get(topic, 0) + 1

    return solved, counts

def run_methods_book_pipeline(
    book_pages_dir: Path = Path("data/book_pages"),
    candidates_jsonl: Path = DEFAULT_CANDIDATES_PATH,
    verified_jsonl: Path = DEFAULT_VERIFIED_PATH,
    sft_dir: Path = Path("data/sft"),
    max_per_topic_track: int = 400,
) -> Dict[str, object]:
    """Extract, SymPy-verify, and gate Methods textbook rows into staged SFT JSONL."""
    extracted_counts = extract_methods_book_candidates(book_pages_dir, candidates_jsonl)
    raw_rows = [
        json.loads(line)
        for line in candidates_jsonl.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    solved_rows, solved_counts = solve_methods_candidates(raw_rows)

    verified_jsonl.parent.mkdir(parents=True, exist_ok=True)
    verified_jsonl.write_text(
        "\n".join(json.dumps(r, ensure_ascii=False) for r in solved_rows)
        + ("\n" if solved_rows else ""),
        encoding="utf-8",
    )

    n1, n2, gated_counts = build_staged_datasets(
        solved_rows,
        sft_dir,
        max_per_topic_track=max_per_topic_track,
    )
    return {
        "extracted": extracted_counts,
        "solved": solved_counts,
        "stage1_methods": n1,
        "stage2_mixed": n2,
        "gated": gated_counts,
    }

if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(
        description="Extract, SymPy-solve, and gate Cambridge VCE Methods candidates."
    )
    parser.add_argument("--book-pages", type=Path, default=Path("data/book_pages"))
    parser.add_argument("--sft-dir", type=Path, default=Path("data/sft"))
    parser.add_argument("--max-per-topic-track", type=int, default=400)
    args = parser.parse_args()
    report = run_methods_book_pipeline(
        book_pages_dir=args.book_pages,
        sft_dir=args.sft_dir,
        max_per_topic_track=args.max_per_topic_track,
    )
    print(json.dumps(report, indent=2))
