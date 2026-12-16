from unittest.mock import AsyncMock, patch

def test_generate_question_rejects_methods_when_specialist_requested(client):
    mock_outputs = [
        "<marks>3</marks>\n<text>Differentiate \\( y = x^2 + 1 \\).</text>\n<latex>y = x^2 + 1</latex>\n<answer>2x</answer>",
        "<marks>4</marks>\n<text>Find \\( \\frac{dy}{dx} \\) for \\( y = \\tan^{-1}(3x) \\).</text>\n<latex>y = \\tan^{-1}(3x)</latex>\n<answer>\\frac{3}{1 + 9x^2}</answer>",
    ]
    with patch("app.routers.questions.run_text_prompt", new=AsyncMock(side_effect=mock_outputs)):
        resp = client.post(
            "/generate-question",
            data={
                "board": "VCE",
                "topic": "differentiation",
                "track": "SPECIALIST",
                "exam_type": "short-answer",
            },
        )
    assert resp.status_code == 200
    body = resp.json()
    assert r"\tan^{-1}" in body["question_latex"]
    assert body["exact_answer_latex"] != ""

def test_generate_question_rejects_repeated_expressions_across_clicks(client):
    from app.routers import questions as q_router

    q_router._RECENT_PROBLEMS.clear()

    # Click 1 produces y = e^{2x} \sin(3x).
    # Click 2 initially echoes the exact same expression (with different whitespace) on attempt 1,
    # so the router must reject it and accept attempt 2's fresh expression.
    mock_outputs = [
        "<marks>3</marks>\n<text>Differentiate \\( y = e^{2x} \\sin(3x) \\).</text>\n<latex>y = e^{2x} \\sin(3x)</latex>\n<answer>e^{2x}(2\\sin(3x) + 3\\cos(3x))</answer>",
        "<marks>3</marks>\n<text>Differentiate \\( y = e^{2x}\\sin(3x) \\).</text>\n<latex>y = e^{2x}\\sin(3x)</latex>\n<answer>e^{2x}(2\\sin(3x) + 3\\cos(3x))</answer>",
        "<marks>3</marks>\n<text>Differentiate \\( y = x^3 \\log_e(2x) \\).</text>\n<latex>y = x^3 \\log_e(2x)</latex>\n<answer>3x^2 \\log_e(2x) + x^2</answer>",
    ]
    with patch("app.routers.questions.run_text_prompt", new=AsyncMock(side_effect=mock_outputs)):
        r1 = client.post("/generate-question", data={"board": "VCE", "topic": "differentiation", "track": "METHODS"})
        r2 = client.post("/generate-question", data={"board": "VCE", "topic": "differentiation", "track": "METHODS"})

    assert r1.status_code == 200
    assert r2.status_code == 200
    assert r1.json()["question_latex"] == r"y = e^{2x} \sin(3x)"
    assert r2.json()["question_latex"] == r"y = x^3 \log_e(2x)"
    assert r1.json()["question_latex"] != r2.json()["question_latex"]

def test_generate_question_rejects_singular_evaluation_point(client):
    # Attempt 1 has singular f'(1) on (x^2 - 1)^(2/3); Attempt 2 is valid
    mock_outputs = [
        "<marks>3</marks>\n<text>Given \\( f(x) = (x^2 - 1)^{2/3} \\), find \\( f'(1) \\).</text>\n<latex>f(x) = (x^2 - 1)^{2/3}</latex>\n<answer>2</answer>",
        "<marks>3</marks>\n<text>Find the gradient of \\( y = x^3 - 4x \\) at \\( x = 2 \\).</text>\n<latex>y = x^3 - 4x</latex>\n<answer>8</answer>",
    ]
    with patch("app.routers.questions.run_text_prompt", new=AsyncMock(side_effect=mock_outputs)):
        resp = client.post(
            "/generate-question",
            data={
                "board": "VCE",
                "topic": "Differentiation",
                "track": "METHODS",
                "target_sub_skill": "power_and_linearity",
            },
        )
    assert resp.status_code == 200
    assert resp.json()["question_latex"] == "y = x^3 - 4x"


def test_generate_question_vectors_topic_is_specialist_only(client):
    # Vectors classify() always returns SPECIALIST; a METHODS request must be
    # normalised instead of failing every attempt / KeyError on rotations.
    mock_outputs = [
        "<marks>3</marks>\n<text>Find the dot product of \\(\\mathbf{a} = (1, 2, 3)\\) and \\(\\mathbf{b} = (4, 5, 6)\\).</text>\n<latex>(1, 2, 3) \\cdot (4, 5, 6)</latex>\n<answer>32</answer>",
    ]
    with patch("app.routers.questions.run_text_prompt", new=AsyncMock(side_effect=mock_outputs)):
        resp = client.post(
            "/generate-question",
            data={
                "board": "VCE",
                "topic": "vectors",
                "track": "METHODS",
                "exam_type": "short-answer",
            },
        )
    assert resp.status_code == 200
    body = resp.json()
    assert "cdot" in body["question_latex"]
    assert body["exact_answer_latex"] == "32"


def test_generate_question_logic_topic_does_not_crash(client):
    mock_outputs = [
        "<marks>3</marks>\n<text>Prove by mathematical induction that \\(1 + 2 + \\cdots + n = \\frac{n(n+1)}{2}\\) for \\(n \\ge 1\\).</text>\n<latex>\\sum_{r=1}^{n} r</latex>\n<answer>\\frac{n(n+1)}{2}</answer>",
    ]
    with patch("app.routers.questions.run_text_prompt", new=AsyncMock(side_effect=mock_outputs)):
        resp = client.post(
            "/generate-question",
            data={
                "board": "VCE",
                "topic": "logic_and_proof",
                "track": "SPECIALIST",
                "exam_type": "short-answer",
            },
        )
    assert resp.status_code == 200
    assert "sum" in resp.json()["question_latex"]


def test_question_action_regex_accepts_all_vce_topic_command_verbs():
    from app.routers.questions import QUESTION_ACTION_RE

    stems = [
        r"Find the maximal domain of \(f(x) = \sqrt{4 - x}\).",
        r"Resolve \(\frac{3x + 1}{(x - 1)(x + 2)}\) into partial fractions.",
        r"Solve \(\log_e(5x - 4) = 3\) for \(x\).",
        r"Express \(2\cos(x) + 2\sin(x)\) in harmonic form.",
        r"Differentiate \(y = x^2 \sin(3x)\) with respect to \(x\).",
        r"Evaluate \(\int_0^2 e^{3x}\,dx\).",
        r"Construct a 95% confidence interval for \(\mu\).",
        r"Prove that if \(n^2\) is divisible by 3 then \(n\) is divisible by 3.",
    ]
    for stem in stems:
        assert QUESTION_ACTION_RE.search(stem), f"QUESTION_ACTION_RE rejected: {stem}"


def test_vcaa_worked_solution_hints_only_omits_final_answer():
    from fastapi.testclient import TestClient
    import main

    client = TestClient(main.app)
    resp = client.post(
        "/vcaa-worked-solution",
        data={
            "topic": "differentiation",
            "exam_type": "Exam 1 (Tech-Free)",
            "question_text": "Differentiate y = x^2 log_e(5x) with respect to x.",
            "question_latex": r"y = x^2 \log_e(5x)",
            "exact_answer_latex": "",
            "hints_only": "true",
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["exact_answer_latex"] == ""
    assert len(body["steps"]) >= 2
    assert not any(step.startswith("Answer —") for step in body["steps"])
