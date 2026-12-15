from training.book_splitter import split_book_by_topic, topic_for_book_page

def test_cambridge_chapter_page_mapping():
    assert topic_for_book_page(1) == "functions_and_graphs"
    assert topic_for_book_page(90) == "functions_and_graphs"
    assert topic_for_book_page(196) == "exponentials_logs_and_trig"
    assert topic_for_book_page(242) == "exponentials_logs_and_trig"
    assert topic_for_book_page(299) == "functions_and_graphs"
    assert topic_for_book_page(325) is None
    assert topic_for_book_page(345) == "differentiation"
    assert topic_for_book_page(413) == "differentiation"
    assert topic_for_book_page(477) == "integration"
    assert topic_for_book_page(540) is None
    assert topic_for_book_page(555) == "probability_and_statistics"

def test_split_book_by_topic_respects_page_offset_and_skips_revision(tmp_path, monkeypatch):
    fake_pages = [
        "Front matter",
        "Chapter 1 domain of \\ln(x)",
        "Chapter 6 \\sin(x) radians",
        "Chapter 8 mixed revision",
        "Chapter 9 derivative",
        "Chapter 11 integral",
        "Chapter 13 binomial",
    ]
    import training.book_splitter as bs

    monkeypatch.setattr(bs, "_read_pdf_pages", lambda _p: fake_pages)
    monkeypatch.setattr(
        bs,
        "CAMBRIDGE_METHODS_CHAPTERS",
        (
            bs.ChapterSpan(1, "Ch 1", "functions_and_graphs", 1, 1),
            bs.ChapterSpan(6, "Ch 6", "exponentials_logs_and_trig", 2, 2),
            bs.ChapterSpan(8, "Rev", None, 3, 3),
            bs.ChapterSpan(9, "Ch 9", "differentiation", 4, 4),
            bs.ChapterSpan(11, "Ch 11", "integration", 5, 5),
            bs.ChapterSpan(13, "Ch 13", "probability_and_statistics", 6, 6),
        ),
    )

    counts = split_book_by_topic(tmp_path / "book.pdf", tmp_path / "out", page_offset=1)
    assert counts == {
        "functions_and_graphs": 1,
        "exponentials_logs_and_trig": 1,
        "differentiation": 1,
        "integration": 1,
        "probability_and_statistics": 1,
    }
    ch1 = (tmp_path / "out" / "functions_and_graphs" / "cambridge_methods.txt").read_text(encoding="utf-8")
    assert r"\log_e(x)" in ch1

def test_cambridge_probability_revision_appendix_and_glossary_bounds():
    assert topic_for_book_page(555) == "probability_and_statistics"
    assert topic_for_book_page(599) == "probability_and_statistics"
    assert topic_for_book_page(623) == "probability_and_statistics"
    assert topic_for_book_page(661) == "probability_and_statistics"
    assert topic_for_book_page(693) == "probability_and_statistics"
    assert topic_for_book_page(731) == "probability_and_statistics"
    assert topic_for_book_page(732) is None
    assert topic_for_book_page(753) is None
    assert topic_for_book_page(776) == "probability_and_statistics"
    assert topic_for_book_page(784) == "probability_and_statistics"
    assert topic_for_book_page(790) == "probability_and_statistics"
    assert topic_for_book_page(791) is None
    assert topic_for_book_page(799) is None
