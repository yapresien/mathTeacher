from app.services import history_db

def test_classify_mistake_codes_and_partial_marks():
    # 1. Correct answer -> NONE + full marks
    code, step = history_db.classify_mistake(
        final_correct=True,
        sub_skill="chain_rule",
        question_type="procedural_derivative",
        steps=[{"step_number": 1, "valid": True, "message": "OK"}],
        student_steps=["2e^{2x}"],
        final_answer="2e^{2x}",
        tutor_hint="Great job.",
    )
    assert code == "NONE"
    assert step == 0
    assert history_db.compute_marks_earned(3, True, [{"valid": True}]) == 3

    # 2. Missing inner derivative on chain rule -> CHAIN_INNER_DERIV + consequential partial marks
    steps_chain = [
        {"step_number": 1, "valid": True, "message": "Valid setup"},
        {"step_number": 2, "valid": False, "message": "Missing inner factor 3"},
    ]
    code_c, step_c = history_db.classify_mistake(
        final_correct=False,
        sub_skill="chain_rule",
        question_type="procedural_derivative",
        steps=steps_chain,
        student_steps=["u = 3x", "e^{3x}"],
        final_answer="e^{3x}",
        tutor_hint="Remember the inner derivative of 3x.",
    )
    assert code_c == "CHAIN_INNER_DERIV"
    assert step_c == 2
    assert history_db.compute_marks_earned(4, False, steps_chain) == 2

    # 3. Valid derivative but stopped before tangent/stationary point -> PREMATURE_STOP
    code_p, _ = history_db.classify_mistake(
        final_correct=False,
        sub_skill="product_rule",
        question_type="stationary_points",
        steps=[{"step_number": 1, "valid": True, "message": "Valid derivative"}],
        student_steps=["2x e^x + x^2 e^x"],
        final_answer="2x e^x + x^2 e^x",
        tutor_hint="Now solve f'(x) = 0 for x.",
    )
    assert code_p == "PREMATURE_STOP"

def test_recompute_all_analytics_and_recurring_mistake_lifecycle(tmp_path, monkeypatch):
    monkeypatch.setattr(history_db, "DB_PATH", tmp_path / "recompute.db")
    monkeypatch.setattr(history_db, "SUBMISSIONS_DIR", tmp_path / "subs")

    common = dict(
        raw_image_bytes=b"fakejpeg",
        board="VCE",
        topic="Differentiation",
        track="METHODS",
        marks=3,
        question_text="Differentiate y = e^{4x}.",
        question_latex="y = e^{4x}",
        problem_type="DIFFERENTIATION",
        student_steps=["e^{4x}"],
        final_answer_latex="e^{4x}",
        reference_solution_latex="4e^{4x}",
        final_answer_correct=False,
        step_by_step=[{"step_number": 1, "valid": False, "message": "Missing inner factor 4"}],
        tutor_hint="Multiply by the derivative of 4x.",
        session_mode="drill",
        sub_skill="chain_rule",
        time_spent_sec=45,
        stroke_count=6,
        undo_count=1,
        input_device="pen",
    )
    id1 = history_db.save_submission(**common)
    id2 = history_db.save_submission(**common)

    report = history_db.get_analytics_report("Differentiation")
    assert report["totals"]["attempts"] == 2
    assert report["repeated_mistakes"][0]["error_code"] == "CHAIN_INNER_DERIV"
    assert report["repeated_mistakes"][0]["repeat_count"] == 2
    assert report["repeated_mistakes"][0]["status"] == "recurring"

    # Recompute from stored raw evidence preserves counts cleanly
    assert history_db.recompute_all_analytics() == 2
    assert history_db.get_submission(id1)["error_code"] == "CHAIN_INNER_DERIV"
    assert history_db.get_submission(id2)["input_device"] == "pen"
