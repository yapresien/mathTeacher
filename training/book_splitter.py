from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Tuple
from training.topics.base import normalize_vce_log_notation

@dataclass(frozen=True)
class ChapterSpan:
    chapter: int
    title: str
    topic_slug: Optional[str]
    start_page: int
    end_page: int

CAMBRIDGE_METHODS_CHAPTERS: Tuple[ChapterSpan, ...] = (
    ChapterSpan(1, "Functions and relations", "functions_and_graphs", 1, 62),
    ChapterSpan(2, "Coordinate geometry", "functions_and_graphs", 63, 89),
    ChapterSpan(3, "Transformations", "functions_and_graphs", 90, 136),
    ChapterSpan(4, "Polynomial functions", "functions_and_graphs", 137, 195),
    ChapterSpan(5, "Exponential and logarithmic functions", "exponentials_logs_and_trig", 196, 241),
    ChapterSpan(6, "Circular functions", "exponentials_logs_and_trig", 242, 298),
    ChapterSpan(7, "Further functions", "functions_and_graphs", 299, 320),
    ChapterSpan(8, "Revision of Chapters 1-7", None, 321, 344),
    ChapterSpan(9, "Differentiation", "differentiation", 345, 412),
    ChapterSpan(10, "Applications of differentiation", "differentiation", 413, 476),
    ChapterSpan(11, "Integration", "integration", 477, 534),
    ChapterSpan(12, "Revision of Chapters 9-11", None, 535, 554),
    ChapterSpan(13, "Discrete random variables and probability", "probability_and_statistics", 555, 598),
    ChapterSpan(14, "The binomial distribution", "probability_and_statistics", 599, 622),
    ChapterSpan(15, "Continuous random variables and probability", "probability_and_statistics", 623, 660),
    ChapterSpan(16, "The normal distribution", "probability_and_statistics", 661, 692),
    ChapterSpan(17, "Sampling and estimation", "probability_and_statistics", 693, 731),
    ChapterSpan(18, "Revision of Chapters 13-17", None, 732, 752),
    ChapterSpan(19, "Revision of Chapters 1-18", None, 753, 775),
    ChapterSpan(20, "Appendix A: Pseudocode", "probability_and_statistics", 776, 783),
    ChapterSpan(21, "Appendix B: Counting", "probability_and_statistics", 784, 790),
)

def topic_for_book_page(book_page: int) -> Optional[str]:
    """Return the target topic slug for a 1-based printed book page, or None for mixed revision."""
    for span in CAMBRIDGE_METHODS_CHAPTERS:
        if span.start_page <= book_page <= span.end_page:
            return span.topic_slug
    return None

def _read_pdf_pages(pdf_path: Path) -> List[str]:
    try:
        from pypdf import PdfReader
    except ImportError:
        from PyPDF2 import PdfReader
    reader = PdfReader(str(pdf_path))
    return [page.extract_text() or "" for page in reader.pages]

def split_book_by_topic(
    pdf_path: Path,
    out_dir: Path,
    page_offset: int = 0,
    include_revision: bool = False,
) -> Dict[str, int]:
    """Split a PDF into per-topic text files using 1-based printed page spans.

    page_offset = (1-based PDF page number of printed page 1) - 1.
    """
    raw_pages = _read_pdf_pages(pdf_path)
    buckets: Dict[str, List[str]] = {}
    counts: Dict[str, int] = {}

    for pdf_idx, text in enumerate(raw_pages, start=1):
        book_page = pdf_idx - page_offset
        if book_page < 1:
            continue
        slug = topic_for_book_page(book_page)
        if slug is None:
            if not include_revision:
                continue
            slug = "revision"
        cleaned = normalize_vce_log_notation(text)
        buckets.setdefault(slug, []).append(f"=== BOOK PAGE {book_page} (PDF {pdf_idx}) ===\n{cleaned}")
        counts[slug] = counts.get(slug, 0) + 1

    out_dir.mkdir(parents=True, exist_ok=True)
    for slug, chunks in buckets.items():
        topic_dir = out_dir / slug
        topic_dir.mkdir(parents=True, exist_ok=True)
        (topic_dir / "cambridge_methods.txt").write_text("\n\n".join(chunks) + "\n", encoding="utf-8")

    return counts

if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Split Cambridge VCE Methods PDF into topic folders.")
    parser.add_argument("pdf", type=Path)
    parser.add_argument("--out", type=Path, default=Path("data/book_pages"))
    parser.add_argument("--page-offset", type=int, default=0, help="PDF pages before printed page 1")
    parser.add_argument("--include-revision", action="store_true")
    args = parser.parse_args()
    summary = split_book_by_topic(args.pdf, args.out, args.page_offset, args.include_revision)
    print("Split page counts:", summary)
