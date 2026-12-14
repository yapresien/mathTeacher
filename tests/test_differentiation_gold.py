import io
import json
from unittest.mock import AsyncMock, patch
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw
import pytest

from app.services.math_validator import check_final, evaluate_steps, solve_reference_latex
from main import app
from training.topics import differentiation as diff_topic
from training.topics.base import normalize_vce_log_notation

client = TestClient(app)


# ---------------------------------------------------------------------------
# 1. Closed-World METHODS vs SPECIALIST Allowlist Gold Cases
# ---------------------------------------------------------------------------
@pytest.mark.parametrize(
    "topic_str",
    ["differentiation", "Differentiation", "derivatives", "Chain Rule", "Implicit Differentiation"],
)
def test_topic_filter_matches_full_words(topic_str):
    assert diff_topic.TOPIC_FILTER_RE.search(topic_str) is not None


@pytest.mark.parametrize(
    "text,latex,ans",
    [
        ("Differentiate y = 3x^4 - 5x + 2.", "y = 3x^4 - 5x + 2", "12x^3 - 5"),
        ("Differentiate f(x) = e^{2x} \\sin(3x).", "f(x) = e^{2x} \\sin(3x)", "e^{2x}(2\\sin(3x) + 3\\cos(3x))"),
        ("Find the gradient of y = x^2 \\log_e(x) at x = 1.", "y = x^2 \\log_e(x)", "1"),
        ("Differentiate y = \\frac{\\cos(2x)}{x^2 + 1}.", "y = \\frac{\\cos(2x)}{x^2 + 1}", "\\frac{-2(x^2+1)\\sin(2x) - 2x\\cos(2x)}{(x^2+1)^2}"),
        ("Find k such that y = kx + 1 is tangent to y = e^{2x}.", "y = e^{2x}", "2e"),
    ],
)
def test_gold_methods_cases(text, latex, ans):
    cls = diff_topic.classify(text, latex, ans)
    assert cls.track == "METHODS", f"Expected METHODS, got {cls.track} ({cls.promoted_reasons})"
    assert cls.promoted_reasons == []


@pytest.mark.parametrize(
    "text,latex,ans,expected_reason",
    [
        ("Find dy/dx for x^2 + xy + y^3 = 7.", "x^2 + xy + y^3 = 7", "-\\frac{2x + y}{x + 3y^2}", "implicit_relation"),
        ("Differentiate y = \\sin^{-1}(x^2).", "y = \\sin^{-1}(x^2)", "\\frac{2x}{\\sqrt{1 - x^4}}", "inverse_circular_trig"),
        ("Find dy/dx for x = t^2 + 1, y = t^3 - 3t.", "x = t^2 + 1, y = t^3 - 3t", "\\frac{3t^2 - 3}{2t}", "parametric_derivative"),
        ("Find dy/dx for x = y^3 + 2y using dy/dx = 1 / (dx/dy).", "x = y^3 + 2y", "\\frac{1}{3y^2 + 2}", "reciprocal_derivative_rule"),
        ("Differentiate y = (x^2 + 1)^{x^2}.", "y = (x^2 + 1)^{x^2}", "2x(x^2+1)^{x^2}(x^2/(x^2+1) + \\log_e(x^2+1))", "variable_base_and_exponent"),
        ("Differentiate f(x) = |2x - 1|.", "f(x) = |2x - 1|", "\\frac{2(2x-1)}{|2x-1|}", "abs_value_calculus"),
    ],
)
def test_gold_specialist_cases(text, latex, ans, expected_reason):
    cls = diff_topic.classify(text, latex, ans)
    assert cls.track == "SPECIALIST"
    assert expected_reason in cls.promoted_reasons


def test_vce_log_notation_normalization():
    assert normalize_vce_log_notation(r"\ln(x) + \log(2x)") == r"\log_e(x) + \log_e (2x)"


# ---------------------------------------------------------------------------
# 2. SymPy Step-by-Step & Final Answer Grading Gold Cases
# ---------------------------------------------------------------------------
def test_sympy_step_validation_catches_slip_and_accepts_exact():
    prob = "x^3 - 2x"
    good_steps = ["3x^2 - 2"]
    res_ok = evaluate_steps(good_steps, "DIFFERENTIATION", problem_latex=prob)
    assert res_ok[0].valid is True

    bad_steps = ["3x^2 - 2x"]  # Forgot derivative of -2x
    res_bad = evaluate_steps(bad_steps, "DIFFERENTIATION", problem_latex=prob)
    assert res_bad[0].valid is False

    is_corr, _ = check_final("4x^3 - 4x", solve_reference_latex("(x^2 - 1)^2", "DIFFERENTIATION"), "VCE")
    assert is_corr is True


# ---------------------------------------------------------------------------
# 3. FastAPI Endpoint Integration (Mocked LLM, Real Router & SymPy Gates)
# ---------------------------------------------------------------------------
def test_generate_question_rejects_methods_when_specialist_requested():
    # Attempt 1 returns a METHODS leak; Attempt 2 returns valid SPECIALIST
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


def test_validate_stream_locks_known_problem_and_grades_exact():
    img = Image.new("RGB", (300, 120), color=(249, 247, 242))
    ImageDraw.Draw(img).line([(20, 60), (200, 60)], fill=(30, 30, 47), width=3)
    buf = io.BytesIO()
    img.save(buf, format="JPEG")
    buf.seek(0)

    ocr_xml = "<type>DIFFERENTIATION</type>\n<step>3x^2 - 2</step>\n<final>3x^2 - 2</final>"
    hint_xml = "<answer>3x^2 - 2</answer>\n<hint>Well done applying the power rule cleanly.</hint>"

    with patch("app.routers.validation.run_vision_prompt", new=AsyncMock(return_value=ocr_xml)), \
         patch("app.routers.validation.run_text_prompt", new=AsyncMock(return_value=hint_xml)):
        resp = client.post(
            "/validate-stream",
            files={"image": ("work.jpg", buf, "image/jpeg")},
            data={
                "curriculum": "VCE",
                "ground_truth_problem": "x^3 - 2x",
                "ground_truth_latex": "3x^2 - 2",
            },
        )
    assert resp.status_code == 200
    events = {}
    for block in resp.text.strip().split("\n\n"):
        lines = block.splitlines()
        ev = next((l[7:] for l in lines if l.startswith("event: ")), "")
        dt = next((l[6:] for l in lines if l.startswith("data: ")), "{}")
        if ev:
            events[ev] = json.loads(dt)

    assert events["part1_ocr"]["unsolved_problem_latex"] == "x^3 - 2x"
    assert events["part2_steps"]["step_by_step"][0]["valid"] is True
    assert events["part3_verdict"]["final_answer_correct"] is True
