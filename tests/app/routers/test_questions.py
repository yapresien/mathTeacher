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
