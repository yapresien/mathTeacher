from unittest.mock import AsyncMock, patch

import pytest

from app.routers import questions as q


@pytest.fixture(autouse=True)
def _clear_recent_problems():
    q._RECENT_PROBLEMS.clear()
    yield
    q._RECENT_PROBLEMS.clear()


def test_leaks_answer_helper_edges():
    assert q._leaks_answer("", "2x") is False
    assert q._leaks_answer("2x", "") is False
    assert q._leaks_answer("2x", "2x") is True
    assert q._leaks_answer("x^2+1", "2(x^2+1)") is True
    assert q._leaks_answer("x^2+1", "2x^2+2") is False
    assert q._leaks_answer("3x+1", "2x, 3x+1") is True
    assert q._leaks_answer("2x", "2") is False


def test_is_mathematically_sound_covers_parse_and_exception_guards(monkeypatch):
    assert q._is_mathematically_sound("Differentiate y = x^2", "x^2") is True
    assert q._is_mathematically_sound("Implicit curve", "x^2 + y^2 = 1") is True
    assert q._is_mathematically_sound("Differentiate", "y = \\frac{") is False

    original_diff = q.sp.diff

    def bad_diff(*args, **kwargs):
        raise RuntimeError("diff failed")

    monkeypatch.setattr(q.sp, "diff", bad_diff)
    assert q._is_mathematically_sound("Find f'(1)", "y = x^2") is False
    monkeypatch.setattr(q.sp, "diff", original_diff)

    original_parse = q.parse_sympy

    def skip_point_parse(text):
        if text == "1":
            return None
        return original_parse(text)

    monkeypatch.setattr(q, "parse_sympy", skip_point_parse)
    assert q._is_mathematically_sound("Find f'(1)", "y = x^2") is True
    monkeypatch.setattr(q, "parse_sympy", original_parse)

    def bad_simplify(*args, **kwargs):
        raise RuntimeError("simplify failed")

    monkeypatch.setattr(q.sp, "simplify", bad_simplify)
    assert q._is_mathematically_sound("Find f'(1)", "y = x^2") is False


def test_generate_question_invalid_model_output_raises_500(client):
    bad_output = (
        "<marks>3</marks>"
        "<text>question prompt with any inline math</text>"
        "<latex>y = x^2</latex>"
        "<answer>2x</answer>"
    )
    with patch("app.routers.questions.load_exemplars", return_value=[]), patch(
        "app.routers.questions.run_text_prompt",
        new=AsyncMock(return_value=bad_output),
    ):
        resp = client.post(
            "/generate-question",
            data={"board": "VCE", "topic": "differentiation", "track": "METHODS"},
        )
    assert resp.status_code == 500
    assert "Could not generate a valid METHODS question after 4 attempts." in resp.json()["detail"]


def test_generate_question_falls_back_to_exemplar_after_model_failures(client):
    exemplar = {
        "board": "VCE",
        "question_text": r"Differentiate \(y = x^3\).",
        "question_latex": "y = x^3",
        "exact_answer_latex": "3x^2",
    }
    with patch("app.routers.questions.load_exemplars", return_value=[exemplar]), patch(
        "app.routers.questions.run_text_prompt",
        new=AsyncMock(return_value="not xml at all"),
    ):
        resp = client.post(
            "/generate-question",
            data={"board": "VCE", "topic": "differentiation", "track": "METHODS"},
        )
    assert resp.status_code == 200
    body = resp.json()
    assert body["question_latex"] == "y = x^3"
    assert body["exact_answer_latex"] == "3 x^{2}"


def test_generate_question_recovers_latex_from_leak_trivial_and_missing_latex(client):
    leak_output = (
        "<marks>3</marks>\n"
        r"<text>Differentiate \( y = x^2 + 3x \) with respect to \( x \).</text>"
        "\n<latex>2x + 3</latex>\n<answer>2x + 3</answer>"
    )
    with patch("app.routers.questions.load_exemplars", return_value=[]), patch(
        "app.routers.questions.run_text_prompt",
        new=AsyncMock(return_value=leak_output),
    ):
        leak_resp = client.post(
            "/generate-question",
            data={"board": "VCE", "topic": "differentiation", "track": "METHODS"},
        )
    assert leak_resp.status_code == 200
    assert leak_resp.json()["question_latex"] == "y = x^2 + 3x"

    trivial_output = (
        "<marks>3</marks>\n"
        r"<text>Find the gradient of \( f(x) = x^2 + 4x \) at \( x = 1 \).</text>"
        "\n<latex>y = 2</latex>\n<answer>6</answer>"
    )
    with patch("app.routers.questions.load_exemplars", return_value=[]), patch(
        "app.routers.questions.run_text_prompt",
        new=AsyncMock(return_value=trivial_output),
    ):
        trivial_resp = client.post(
            "/generate-question",
            data={"board": "VCE", "topic": "differentiation", "track": "METHODS"},
        )
    assert trivial_resp.status_code == 200
    assert trivial_resp.json()["question_latex"] == "f(x) = x^2 + 4x"

    empty_latex_output = (
        "<marks>3</marks>\n"
        r"<text>Differentiate \( y = x^4 + 2x \).</text>"
        "\n<latex></latex>\n<answer>4x^3 + 2</answer>"
    )
    with patch("app.routers.questions.load_exemplars", return_value=[]), patch(
        "app.routers.questions.run_text_prompt",
        new=AsyncMock(return_value=empty_latex_output),
    ):
        empty_resp = client.post(
            "/generate-question",
            data={"board": "VCE", "topic": "differentiation", "track": "METHODS"},
        )
    assert empty_resp.status_code == 200
    assert empty_resp.json()["question_latex"] == "y = x^4 + 2x"


def test_generate_question_solve_equation_uses_verified_answer(client):
    output = (
        "<marks>4</marks>\n"
        r"<text>Solve \(\log_e(2x) = 1 + \log_e(x - 4)\) for \(x\).</text>"
        "\n<latex>\\log_e(2x) = 1 + \\log_e(x - 4)</latex>\n"
        r"<answer>x = 999</answer>"
    )
    with patch("app.routers.questions.load_exemplars", return_value=[]), patch(
        "app.routers.questions.run_text_prompt",
        new=AsyncMock(return_value=output),
    ):
        resp = client.post(
            "/generate-question",
            data={
                "board": "VCE",
                "topic": "exponentials_logs_and_trig",
                "track": "METHODS",
            },
        )
    assert resp.status_code == 200
    assert resp.json()["exact_answer_latex"] != "x = 999"


def test_generate_question_show_that_rejects_wrong_rhs_and_tolerates_compare_error(
    client, monkeypatch
):
    bad_show = (
        "<marks>3</marks>\n"
        r"<text>Show that \( f'(x) = 3x \) for \( f(x) = x^2 \).</text>"
        "\n<latex>f(x) = x^2</latex>\n<answer>2x</answer>"
    )
    good_show = (
        "<marks>3</marks>\n"
        r"<text>Show that \( f'(x) = 2x \) for \( f(x) = x^2 + 1 \).</text>"
        "\n<latex>f(x) = x^2 + 1</latex>\n<answer>2x</answer>"
    )
    with patch("app.routers.questions.load_exemplars", return_value=[]), patch(
        "app.routers.questions.run_text_prompt",
        new=AsyncMock(side_effect=[bad_show, good_show]),
    ):
        resp = client.post(
            "/generate-question",
            data={"board": "VCE", "topic": "differentiation", "track": "METHODS"},
        )
    assert resp.status_code == 200
    assert resp.json()["question_latex"] == "f(x) = x^2 + 1"

    # Forge a show-that equality whose simplification raises; the route must
    # tolerate that comparison and accept the question.
    class BadExpr:
        pass

    original_parse = q.parse_sympy

    def fake_parse(text):
        if (text or "").strip() == "2x":
            return BadExpr()
        return original_parse(text)

    monkeypatch.setattr(q, "parse_sympy", fake_parse)
    monkeypatch.setattr(q, "solve_reference_latex", lambda *a, **k: "2x")
    q._RECENT_PROBLEMS.clear()
    with patch("app.routers.questions.load_exemplars", return_value=[]), patch(
        "app.routers.questions.run_text_prompt",
        new=AsyncMock(return_value=good_show),
    ):
        tolerant_resp = client.post(
            "/generate-question",
            data={"board": "VCE", "topic": "differentiation", "track": "METHODS"},
        )
    assert tolerant_resp.status_code == 200
    assert tolerant_resp.json()["question_text"].startswith("Show that")


def test_generate_question_returns_409_when_question_save_races(client, monkeypatch):
    created = client.post(
        "/tests",
        data={
            "mode": "sac",
            "topic": "differentiation",
            "track": "METHODS",
            "total": "2",
        },
    )
    assert created.status_code == 200
    test_id = created.json()["test_id"]
    output = (
        "<marks>3</marks>\n"
        r"<text>Differentiate \( y = x^2 + 1 \).</text>"
        "\n<latex>y = x^2 + 1</latex>\n<answer>2x</answer>"
    )
    monkeypatch.setattr(q.history_db, "save_test_question", lambda *a, **k: None)
    with patch("app.routers.questions.load_exemplars", return_value=[]), patch(
        "app.routers.questions.run_text_prompt",
        new=AsyncMock(return_value=output),
    ):
        resp = client.post(
            "/generate-question",
            data={
                "board": "VCE",
                "topic": "differentiation",
                "track": "METHODS",
                "test_id": test_id,
                "session_id": "cand",
                "question_index": "0",
            },
        )
    assert resp.status_code == 409
    assert "already been attempted" in resp.json()["detail"]


def test_filter_hint_steps_drops_fully_stripped_clause():
    assert q.filter_hint_steps([r"Setup — : \(x = 1\)", r"Method — This gives \(2x\)."]) == []
    assert q.filter_hint_steps(["Setup — Chain rule", "Method — Keep it going."]) == [
        "Setup — Chain rule.",
        "Method — Keep it going.",
    ]


def test_worked_solution_route_model_fallback(client, monkeypatch):
    model_text = (
        "1. Setup — Use the rule \\(x^2\\)\n"
        "2. Answer — State \\(2x\\)\n"
    )
    monkeypatch.setattr(q, "resolve_vcaa_worked_solution", lambda **kwargs: None)
    with patch(
        "app.routers.questions.run_text_prompt",
        new=AsyncMock(return_value=model_text),
    ):
        full = client.post(
            "/vcaa-worked-solution",
            data={
                "topic": "differentiation",
                "question_text": "Differentiate x^2.",
                "question_latex": "y = x^2",
                "exact_answer_latex": "2x",
                "hints_only": "false",
            },
        )
    assert full.status_code == 200
    full_body = full.json()
    assert full_body["source"] == "model_vcaa"
    assert full_body["exact_answer_latex"] == "2x"
    assert full_body["steps"] == [
        r"Setup — Use the rule \(x^2\)",
        r"Answer — State \(2x\)",
    ]

    with patch(
        "app.routers.questions.run_text_prompt",
        new=AsyncMock(return_value=model_text),
    ):
        hints = client.post(
            "/vcaa-worked-solution",
            data={
                "topic": "differentiation",
                "question_text": "Differentiate x^2.",
                "question_latex": "y = x^2",
                "exact_answer_latex": "2x",
                "hints_only": "true",
            },
        )
    assert hints.status_code == 200
    hints_body = hints.json()
    assert hints_body["exact_answer_latex"] == ""
    assert hints_body["source"] == "model_vcaa"



def test_generate_question_filters_unwanted_exemplars_before_model_accept(
    client,
):
    bad_prefix_exemplar = {
        "question_text": "Find the gradient by differentiating y = x^2.",
        "question_latex": "y = x^2",
        "exact_answer_latex": "2x",
    }
    output = (
        "<marks>3</marks>\n"
        r"<text>Differentiate \( y = x^4 + 2x \).</text>"
        "\n<latex>y = x^4 + 2x</latex>\n<answer>4x^3 + 2</answer>"
    )
    with patch(
        "app.routers.questions.load_exemplars",
        return_value=[bad_prefix_exemplar],
    ), patch(
        "app.routers.questions.run_text_prompt",
        new=AsyncMock(return_value=output),
    ):
        resp = client.post(
            "/generate-question",
            data={"board": "VCE", "topic": "differentiation", "track": "METHODS"},
        )
    assert resp.status_code == 200
    assert resp.json()["question_latex"] == "y = x^4 + 2x"


def test_generate_question_filters_exemplar_not_matching_target_sub_skill(client):
    exemplar = {
        "question_text": r"Differentiate \( y = x^3 \).",
        "question_latex": "y = x^3",
        "exact_answer_latex": "3x^2",
    }
    output = (
        "<marks>3</marks>\n"
        r"<text>Differentiate \( y = x^5 + 3x \).</text>"
        "\n<latex>y = x^5 + 3x</latex>\n<answer>5x^4 + 3</answer>"
    )
    with patch(
        "app.routers.questions.load_exemplars", return_value=[exemplar]
    ), patch(
        "app.routers.questions.run_text_prompt",
        new=AsyncMock(return_value=output),
    ):
        resp = client.post(
            "/generate-question",
            data={
                "board": "VCE",
                "topic": "differentiation",
                "track": "METHODS",
                "target_sub_skill": "chain_rule",
            },
        )
    assert resp.status_code == 200
    assert resp.json()["question_latex"] == "y = x^5 + 3x"


def test_generate_question_filters_mathematically_unsound_exemplar(client):
    unsound_exemplar = {
        "question_text": r"Differentiate \(y = \frac{\).",
        "question_latex": r"y = \frac{",
        "exact_answer_latex": "0",
    }
    output = (
        "<marks>3</marks>\n"
        r"<text>Differentiate \( y = x^3 + x \).</text>"
        "\n<latex>y = x^3 + x</latex>\n<answer>3x^2 + 1</answer>"
    )
    with patch(
        "app.routers.questions.load_exemplars",
        return_value=[unsound_exemplar],
    ), patch(
        "app.routers.questions.run_text_prompt",
        new=AsyncMock(return_value=output),
    ):
        resp = client.post(
            "/generate-question",
            data={"board": "VCE", "topic": "differentiation", "track": "METHODS"},
        )
    assert resp.status_code == 200
    assert resp.json()["question_latex"] == "y = x^3 + x"


def test_generate_question_skips_output_with_empty_answer_until_failure(client):
    output = (
        "<marks>3</marks>\n"
        r"<text>Differentiate \( y = x^2 \).</text>"
        "\n<latex>y = x^2</latex>\n<answer></answer>"
    )
    with patch("app.routers.questions.load_exemplars", return_value=[]), patch(
        "app.routers.questions.run_text_prompt",
        new=AsyncMock(return_value=output),
    ):
        resp = client.post(
            "/generate-question",
            data={"board": "VCE", "topic": "differentiation", "track": "METHODS"},
        )
    assert resp.status_code == 500
    assert "Could not generate a valid METHODS question" in resp.json()["detail"]


def test_generate_question_branches_for_no_matching_skill_and_non_vce_board(client):
    output = (
        "<marks>3</marks>\n"
        r"<text>Differentiate \( y = x^6 + 2x \).</text>"
        "\n<latex>y = x^6 + 2x</latex>\n<answer>6x^5 + 2</answer>"
    )
    with patch("app.routers.questions.load_exemplars", return_value=[]), patch(
        "app.routers.questions.run_text_prompt",
        new=AsyncMock(return_value=output),
    ):
        resp = client.post(
            "/generate-question",
            data={
                "board": "CBSE",
                "topic": "differentiation",
                "track": "METHODS",
                "target_sub_skill": "nonexistent_skill",
            },
        )
    assert resp.status_code == 200
    assert resp.json()["board"] == "CBSE"
    assert resp.json()["question_latex"] == "y = x^6 + 2x"


def test_generate_question_trivial_latex_without_curve_candidate(client):
    output = (
        "<marks>3</marks>\n"
        r"<text>Differentiate \( y = 2 \) with respect to \( x \).</text>"
        "\n<latex>y = 2</latex>\n<answer>0</answer>"
    )
    with patch("app.routers.questions.load_exemplars", return_value=[]), patch(
        "app.routers.questions.run_text_prompt",
        new=AsyncMock(return_value=output),
    ):
        resp = client.post(
            "/generate-question",
            data={"board": "VCE", "topic": "differentiation", "track": "METHODS"},
        )
    assert resp.status_code == 200
    assert resp.json()["question_latex"] == "y = 2"


def test_generate_question_solve_word_skips_equation_verify_when_unsupported(client):
    output = (
        "<marks>3</marks>\n"
        r"<text>Solve \( y = x^2 \) for \( x \).</text>"
        "\n<latex>y = x^2</latex>\n<answer>2x</answer>"
    )
    with patch("app.routers.questions.load_exemplars", return_value=[]), patch(
        "app.routers.questions.run_text_prompt",
        new=AsyncMock(return_value=output),
    ):
        resp = client.post(
            "/generate-question",
            data={"board": "VCE", "topic": "differentiation", "track": "METHODS"},
        )
    assert resp.status_code == 200
    assert resp.json()["question_latex"] == "y = x^2"


def test_generate_question_show_that_with_no_reference_rhs_skips_compare(
    client, monkeypatch
):
    output = (
        "<marks>3</marks>\n"
        r"<text>Show that \( f'(x) = 2x \) for \( f(x) = x^2 + 2 \).</text>"
        "\n<latex>f(x) = x^2 + 2</latex>\n<answer>2x</answer>"
    )
    monkeypatch.setattr(q, "solve_reference_latex", lambda *a, **k: None)
    with patch("app.routers.questions.load_exemplars", return_value=[]), patch(
        "app.routers.questions.run_text_prompt",
        new=AsyncMock(return_value=output),
    ):
        resp = client.post(
            "/generate-question",
            data={"board": "VCE", "topic": "differentiation", "track": "METHODS"},
        )
    assert resp.status_code == 200
    assert resp.json()["question_latex"] == "f(x) = x^2 + 2"


def test_generate_question_pure_derivative_keeps_answer_when_sympy_cannot_solve(
    client, monkeypatch
):
    output = (
        "<marks>3</marks>\n"
        r"<text>Differentiate \( y = x^7 + 2x \).</text>"
        "\n<latex>y = x^7 + 2x</latex>\n<answer>7x^6 + 2</answer>"
    )
    monkeypatch.setattr(q, "solve_reference_latex", lambda *a, **k: None)
    with patch("app.routers.questions.load_exemplars", return_value=[]), patch(
        "app.routers.questions.run_text_prompt",
        new=AsyncMock(return_value=output),
    ):
        resp = client.post(
            "/generate-question",
            data={"board": "VCE", "topic": "differentiation", "track": "METHODS"},
        )
    assert resp.status_code == 200
    assert resp.json()["exact_answer_latex"] == "7x^6 + 2"
