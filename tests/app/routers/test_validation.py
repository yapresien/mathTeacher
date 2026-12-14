import json
from unittest.mock import AsyncMock, patch

def test_validate_stream_locks_known_problem_and_grades_exact(client, sample_work_jpeg):
    ocr_xml = "<type>DIFFERENTIATION</type>\n<step>3x^2 - 2</step>\n<final>3x^2 - 2</final>"
    hint_xml = "<answer>3x^2 - 2</answer>\n<hint>Well done applying the power rule cleanly.</hint>"

    with patch("app.routers.validation.run_vision_prompt", new=AsyncMock(return_value=ocr_xml)), \
         patch("app.routers.validation.run_text_prompt", new=AsyncMock(return_value=hint_xml)):
        resp = client.post(
            "/validate-stream",
            files={"image": ("work.jpg", sample_work_jpeg, "image/jpeg")},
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

def test_validate_stream_rejects_blank_sheet(client):
    import io
    from PIL import Image
    blank = Image.new("RGB", (300, 120), color=(249, 247, 242))
    buf = io.BytesIO()
    blank.save(buf, format="JPEG")
    buf.seek(0)

    resp = client.post(
        "/validate-stream",
        files={"image": ("blank.jpg", buf, "image/jpeg")},
        data={"curriculum": "VCE"},
    )
    assert resp.status_code == 200
    assert "event: error" in resp.text
    assert "Sheet is empty" in resp.text
