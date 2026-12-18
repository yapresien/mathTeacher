import json
import sqlite3

import pytest

from app.services import history_db
from app.services.history_db import (
    classify_mistake,
    complete_test,
    compute_marks_earned,
    create_test,
    delete_draft,
    delete_pending_for_question,
    delete_submission,
    detect_question_type,
    finalize_submission,
    get_analytics_report,
    get_draft,
    get_latest_draft,
    get_submission,
    get_test,
    init_db,
    list_pending_submissions,
    list_submissions,
    recompute_all_analytics,
    save_submission,
    save_test_question,
    test_is_available as is_test_available,
    upsert_draft,
)


def _submission_kwargs(**overrides):
    data = dict(
        raw_image_bytes=b"img",
        board="VCE",
        topic="Differentiation",
        track="METHODS",
        marks=3,
        question_text="Differentiate y = x^2.",
        question_latex="y = x^2",
        problem_type="DIFFERENTIATION",
        student_steps=["2x"],
        final_answer_latex="2x",
        reference_solution_latex="2x",
        final_answer_correct=False,
        step_by_step=[],
        tutor_hint="",
        session_mode="practice",
    )
    data.update(overrides)
    return data


def test_init_db_migrates_legacy_tests_table(tmp_path, monkeypatch):
    db_path = tmp_path / "legacy.db"
    monkeypatch.setattr(history_db, "DB_PATH", db_path)
    monkeypatch.setattr(history_db, "SUBMISSIONS_DIR", tmp_path / "subs")

    conn = sqlite3.connect(db_path)
    conn.execute(
        """
        CREATE TABLE tests (
            test_id TEXT PRIMARY KEY,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            mode TEXT NOT NULL DEFAULT 'sac',
            topic TEXT NOT NULL DEFAULT 'differentiation',
            track TEXT NOT NULL DEFAULT 'METHODS',
            exam_type TEXT NOT NULL DEFAULT 'short-answer',
            total INTEGER NOT NULL DEFAULT 10,
            questions_json TEXT NOT NULL DEFAULT '[]',
            status TEXT NOT NULL DEFAULT 'ready',
            created_by TEXT DEFAULT '',
            completed_by TEXT DEFAULT '',
            completed_session_id TEXT DEFAULT '',
            completed_at TIMESTAMP
        )
        """
    )
    conn.commit()
    conn.close()

    init_db()
    conn = sqlite3.connect(db_path)
    cols = {row[1] for row in conn.execute("PRAGMA table_info(tests)")}
    conn.close()
    assert "target_sub_skill" in cols


def test_detect_question_type_variants():
    assert detect_question_type("Show that f'(x) > 0", "") == "show_that"
    assert detect_question_type("Prove that n^2 is odd", "") == "show_that"
    assert detect_question_type("Find the stationary point", "") == "stationary_points"
    assert detect_question_type("Find the turning point nature", "") == "stationary_points"
    assert detect_question_type("Find the equation of the tangent", "") == "tangent_normal"
    assert detect_question_type("Find the normal line", "") == "tangent_normal"
    assert detect_question_type("Differentiate x^2", "implicit_relation") == "parametric_or_implicit"
    assert detect_question_type("Differentiate x(t), y(t)", "parametric_derivative") == "parametric_or_implicit"
    assert detect_question_type("Differentiate x^2", "chain_rule") == "procedural_derivative"


def test_classify_mistake_covers_incomplete_and_domain_specific_codes():
    code, step = classify_mistake(
        final_correct=False,
        sub_skill="power_and_linearity",
        question_type="procedural_derivative",
        steps=[{"step_number": 2, "valid": False, "message": "bad"}],
        student_steps=[],
        final_answer="2x",
        tutor_hint="",
    )
    assert (code, step) == ("INCOMPLETE_WORK", 2)

    code, step = classify_mistake(
        final_correct=False,
        sub_skill="power_and_linearity",
        question_type="show_that",
        steps=[],
        student_steps=["2x"],
        final_answer="2x",
        tutor_hint="Show every step.",
    )
    assert (code, step) == ("SHOW_THAT_STEP_GAP", 0)

    assert classify_mistake(
        final_correct=False,
        sub_skill="implicit_relation",
        question_type="procedural_derivative",
        steps=[{"step_number": 1, "valid": False, "message": "Missing dy/dx term"}],
        student_steps=["2x + y"],
        final_answer="2x + y",
        tutor_hint="",
    )[0] == "IMPLICIT_DYDX_OMITTED"

    assert classify_mistake(
        final_correct=False,
        sub_skill="quotient_rule",
        question_type="procedural_derivative",
        steps=[{"step_number": 1, "valid": False, "message": "Check denominator"}],
        student_steps=["2x"],
        final_answer="2x",
        tutor_hint="",
    )[0] == "QUOTIENT_RULE_FORM"

    assert classify_mistake(
        final_correct=False,
        sub_skill="product_rule",
        question_type="procedural_derivative",
        steps=[{"step_number": 1, "valid": False, "message": "Use u'v + uv'"}],
        student_steps=["2x"],
        final_answer="2x",
        tutor_hint="",
    )[0] == "PRODUCT_RULE_FORM"

    # A non-specific failure message falls back by sub-skill/diagnostic words.
    assert classify_mistake(
        final_correct=False,
        sub_skill="power_and_linearity",
        question_type="procedural_derivative",
        steps=[{"step_number": 1, "valid": False, "message": "Watch the negative sign"}],
        student_steps=["-2x"],
        final_answer="-2x",
        tutor_hint="",
    )[0] == "ALGEBRA_SIGN_SLIP"

    assert classify_mistake(
        final_correct=False,
        sub_skill="power_and_linearity",
        question_type="procedural_derivative",
        steps=[{"step_number": 1, "valid": False, "message": "Exponent rule"}],
        student_steps=["2x"],
        final_answer="2x",
        tutor_hint="",
    )[0] == "INDEX_OR_SURD_SLIP"

    assert classify_mistake(
        final_correct=False,
        sub_skill="power_and_linearity",
        question_type="procedural_derivative",
        steps=[{"step_number": 1, "valid": False, "message": "Use exact value"}],
        student_steps=["2x"],
        final_answer="2x",
        tutor_hint="",
    )[0] == "EXACT_VALUE_OR_LOG"

    # Chain sub-skill with no diagnostic keywords triggers the chain fallback.
    assert classify_mistake(
        final_correct=False,
        sub_skill="chain_rule",
        question_type="procedural_derivative",
        steps=[{"step_number": 1, "valid": False, "message": "Check again"}],
        student_steps=["2x"],
        final_answer="2x",
        tutor_hint="",
    )[0] == "CHAIN_INNER_DERIV"

    assert compute_marks_earned(3, False, []) == 0


def test_list_submissions_filters_and_recompute_pending(client_unused=None):
    assert get_submission("missing-id") is None

    sub_a = save_submission(
        **_submission_kwargs(
            topic="Differentiation",
            sub_skill="chain_rule",
            final_answer_correct=False,
            student_steps=["2x"],
            final_answer_latex="2x",
            step_by_step=[{"step_number": 1, "valid": False, "message": "Missing inner factor"}],
            tutor_hint="Use the chain rule.",
            session_mode="drill",
        )
    )
    save_submission(
        **_submission_kwargs(
            topic="Integration",
            sub_skill="antiderivative",
            final_answer_correct=True,
            student_steps=["x^3/3 + c"],
            final_answer_latex="x^3/3 + c",
            reference_solution_latex="x^3/3 + c",
            step_by_step=[{"step_number": 1, "valid": True, "message": "OK"}],
            session_mode="practice",
        )
    )
    pending_id = save_submission(
        **_submission_kwargs(evaluation_pending=True, session_mode="sac")
    )

    incorrect = list_submissions(status="incorrect")
    assert [row["id"] for row in incorrect] == [sub_a]
    correct = list_submissions(status="correct")
    assert len(correct) == 1 and correct[0]["final_answer_correct"] is True
    filtered = list_submissions(
        error_code="chain_inner_deriv", topic="differentiation"
    )
    assert [row["id"] for row in filtered] == [sub_a]
    assert list_submissions(error_code="CHAIN_INNER_DERIV", topic="Integration") == []

    # Pending evaluation rows are skipped by recompute and analytics.
    assert recompute_all_analytics() == 2
    assert get_submission(pending_id)["evaluation_pending"] == 1
    assert get_analytics_report()["totals"]["attempts"] == 2


def test_test_paper_edge_paths_and_corrupt_storage():
    assert get_test("") is None
    assert complete_test("") is None
    assert complete_test("TST-NOPE") is None
    assert is_test_available(None) is False

    paper = create_test(
        mode="SAC",
        topic="Differentiation",
        track="specialist",
        target_sub_skill="  chain_rule  ",
        total=2,
        created_by="teacher",
        questions=[{"question_latex": "x"}],
    )
    test_id = paper["test_id"]
    assert paper["mode"] == "sac"
    assert paper["track"] == "SPECIALIST"
    assert paper["target_sub_skill"] == "chain_rule"
    assert paper["questions"][0] == {"question_latex": "x"}
    assert paper["questions"][1] is None

    # Corrupt JSON / non-list questions degrade to an ordinary empty paper.
    with history_db._connect() as conn:
        conn.execute(
            "UPDATE tests SET questions_json = ? WHERE test_id = ?",
            ("{not-json", test_id),
        )
    assert get_test(test_id)["questions"] == []

    with history_db._connect() as conn:
        conn.execute(
            "UPDATE tests SET questions_json = ? WHERE test_id = ?",
            ('{"not": "a list"}', test_id),
        )
    assert get_test(test_id)["questions"] == []

    # Non-list saved data is repaired when storing a question.
    saved = save_test_question(test_id, 1, {"question_latex": "y = x"})
    assert saved["questions"] == [None, {"question_latex": "y = x"}]

    assert save_test_question("", 0, {}) is None
    assert save_test_question("TST-NOPE", 0, {}) is None
    assert save_test_question(test_id, -1, {}) is None
    assert save_test_question(test_id, 2, {}) is None
    assert save_test_question(test_id, 0, {"question_latex": "y = x^2"}) is not None

    completed = complete_test(test_id, session_id="s1", completed_by="c1", status="CANCELLED")
    assert completed["status"] == "cancelled"
    assert completed["available"] is False
    assert save_test_question(test_id, 0, {"question_latex": "y = x^3"}) is None
    assert is_test_available(completed, "s1") is True
    assert is_test_available(completed, "s2") is False

    done = complete_test(test_id, session_id="s1")
    assert done["status"] == "completed"


def test_draft_storage_edge_paths_and_retention(monkeypatch):
    first = upsert_draft("draft-no-time", {"state": {"ops": []}})
    assert isinstance(first["savedAt"], (int, float))
    assert get_draft("draft-no-time")["draftId"] == "draft-no-time"

    upsert_draft("draft-newer", {"savedAt": 9_999_999_999_999, "state": {"ops": []}})
    assert get_latest_draft()["draftId"] == "draft-newer"

    with history_db._connect() as conn:
        conn.execute(
            "UPDATE drafts SET payload_json = ? WHERE draft_id = ?",
            ("not-json", "draft-newer"),
        )
    assert get_draft("draft-newer") is None
    assert get_latest_draft() is None

    with history_db._connect() as conn:
        conn.execute("DELETE FROM drafts")
    assert get_latest_draft() is None
    assert delete_draft("missing") is False

    # Upserting 25 drafts keeps only the 20 newest.
    for i in range(25):
        upsert_draft(f"d-{i}", {"savedAt": i})
    with history_db._connect() as conn:
        count = conn.execute("SELECT COUNT(*) FROM drafts").fetchone()[0]
    assert count == 20


def test_delete_missing_and_pending_cleanup_helpers(client):
    assert delete_submission("missing-submission") is False

    assert delete_pending_for_question("sess", 0) == 0
    sub_id = save_submission(
        **_submission_kwargs(
            evaluation_pending=True,
            session_id="sess",
            session_question_index=2,
        )
    )
    pending = list_pending_submissions("sess")
    assert [row["id"] for row in pending] == [sub_id]
    image_path = history_db.SUBMISSIONS_DIR / f"{sub_id}.jpg"
    assert image_path.exists()
    assert delete_pending_for_question("sess", 2) == 1
    assert not image_path.exists()
    assert list_pending_submissions("sess") == []

    assert finalize_submission(
        "missing-submission",
        question_latex="",
        problem_type="DIFFERENTIATION",
        student_steps=[],
        final_answer_latex="",
        reference_solution_latex="",
        final_answer_correct=False,
        step_by_step=[],
        tutor_hint="",
        sub_skill="",
    ) is None


def test_delete_submission_and_pending_when_image_file_missing():
    sub_id = save_submission(**_submission_kwargs())
    img = history_db.SUBMISSIONS_DIR / f"{sub_id}.jpg"
    img.unlink()
    assert delete_submission(sub_id) is True

    pending_id = save_submission(
        **_submission_kwargs(
            evaluation_pending=True,
            session_id="sess",
            session_question_index=0,
        )
    )
    pending_img = history_db.SUBMISSIONS_DIR / f"{pending_id}.jpg"
    pending_img.unlink()
    assert delete_pending_for_question("sess", 0) == 1
