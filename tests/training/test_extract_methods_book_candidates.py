from training.extract_methods_book_candidates import (
    DEFAULT_INPUT_NAME,
    extract_methods_book_candidates,
    extract_methods_candidates_from_text,
)

def test_extracts_single_part_methods_examples_and_skips_multipart():
    sample = "\n".join(
        [
            "=== BOOK PAGE 382 (PDF 396) ===",
            "Worked Example 4",
            r"Differentiate y = \ln(3x + 1).",
            "Solution",
            "Use the chain rule.",
            "Worked Example 5",
            "(a) Find f'(x). (b) Evaluate f'(2).",
            "Solution",
            "Multi-part scaffold.",
        ]
    )
    rows = extract_methods_candidates_from_text("differentiation", sample)
    assert len(rows) == 1
    assert rows[0]["track"] == "METHODS"
    assert rows[0]["book_page"] == 382
    assert r"\log_e(3x + 1)" in rows[0]["question_text"]

def test_extract_methods_book_candidates_writes_jsonl(tmp_path):
    topic_dir = tmp_path / "pages" / "differentiation"
    topic_dir.mkdir(parents=True)
    (topic_dir / DEFAULT_INPUT_NAME).write_text(
        "=== BOOK PAGE 355 (PDF 369) ===\nExample 2\nDifferentiate f(x) = x^3 - 2x.\nSolution\n3x^2 - 2\n",
        encoding="utf-8",
    )
    out_file = tmp_path / "sft" / "methods_book_candidates.jsonl"
    counts = extract_methods_book_candidates(tmp_path / "pages", out_file)
    assert counts == {"differentiation": 1}
    assert out_file.exists()

def test_decodes_cambridge_lining_figure_glyphs_and_nul_bytes():
    sample = (
        "=== BOOK PAGE 382 (PDF 396) ===\n"
        "Example /one.lf/four.lf\x00\n"
        "Di\ufb00erentiate y = 3x^2 + /five.lf.\n"
        "Solution\n"
        "6x\n"
    )
    rows = extract_methods_candidates_from_text("differentiation", sample)
    assert len(rows) == 1
    assert rows[0]["question_latex"] == "y = 3x^2 + 5"

def test_extracts_trailing_cambridge_example_badge_and_solution_answer():
    sample = (
        "=== BOOK PAGE 346 (PDF 360) ===\n"
        "Find the average rate of change of f(x) = x^2 - 2x + 5 as x changes\n"
        "from 1 to 5.Example 1\n"
        "Solution\n"
        "Average rate of change = 20 - 4\n"
        "= 4\n"
    )
    rows = extract_methods_candidates_from_text("differentiation", sample)
    assert len(rows) == 1
    assert rows[0]["question_text"].startswith("Find the average rate of change")
    assert rows[0]["exact_answer_latex"] == "4"
