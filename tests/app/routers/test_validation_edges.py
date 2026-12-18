import io
import json
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient
from PIL import Image

import main
from app.routers import validation
from app.services import history_db


def _parse_sse(text):
    events = {}
    for block in text.strip().split("\n\n"):
        lines = block.splitlines()
        ev = next((line[7:] for line in lines if line.startswith("event: ")), "")
        dt = next((line[6:] for line in lines if line.startswith("data: ")), "{}")
        if ev:
            events[ev] = json.loads(dt)
    return events


def _blank_jpeg():
    buf = io.BytesIO()
    Image.new("RGB", (240, 100), color=(249, 247, 242)).save(buf, format="JPEG")
    buf.seek(0)
    return buf


def _post_pending_attempt(client, sample_work_jpeg, session_id, **extra):
    sample_work_jpeg.seek(0)
    data = {
        "curriculum": "VCE",
        "topic": "Differentiation",
        "track": "METHODS",
        "marks": "3",
        "session_mode": "sac",
        "session_id": session_id,
        "question_text": "Differentiate f(x) = x^3 - 2x.",
        "ground_truth_problem": "x^3 - 2x",
        "ground_truth_latex": "3x^2 - 2",
        "session_question_index": "0",
    }
    data.update(extra)
    return client.post(
        "/test-submit",
        files={"image": ("work.jpg", sample_work_jpeg, "image/jpeg")},
        data=data,
    )


def test_has_handwritten_ink_tolerates_corrupt_bytes():
    assert validation._has_handwritten_ink(b"this is not an image") is True
    assert validation._has_handwritten_ink(b"") is True


def test_validate_stream_final_fallback_and_no_reference_hint(
    client, sample_work_jpeg
):
    sample_work_jpeg.seek(0)
    with patch(
        "app.routers.validation.run_vision_prompt",
        new=AsyncMock(return_value="<type>DIFFERENTIATION</type>\n<step>2x</step>"),
    ):
        resp = client.post(
            "/validate-stream",
            files={"image": ("work.jpg", sample_work_jpeg, "image/jpeg")},
            data={"curriculum": "VCE", "session_mode": "practice"},
        )
    assert resp.status_code == 200
    events = _parse_sse(resp.text)
    assert events["part1_ocr"]["final_answer_latex"] == "2x"
    verdict = events["part3_verdict"]
    assert verdict["final_answer_correct"] is False
    assert verdict["targeted_hint"] == (
        "Check each differentiation step and confirm all parts of the prompt are answered."
    )


def test_validate_stream_only_restated_problem_is_penalized(
    client, sample_work_jpeg
):
    sample_work_jpeg.seek(0)
    ocr = (
        "<type>DIFFERENTIATION</type>\n"
        "<step>x^2 - 2x</step>\n"
        "<final>x^2 - 2x</final>"
    )
    with patch(
        "app.routers.validation.run_vision_prompt",
        new=AsyncMock(return_value=ocr),
    ):
        resp = client.post(
            "/validate-stream",
            files={"image": ("work.jpg", sample_work_jpeg, "image/jpeg")},
            data={
                "curriculum": "VCE",
                "topic": "Differentiation",
                "track": "METHODS",
                "marks": "3",
                "ground_truth_problem": "x^2 - 2x",
                "ground_truth_latex": "2x - 2",
                "session_mode": "practice",
            },
        )
    assert resp.status_code == 200
    verdict = _parse_sse(resp.text)["part3_verdict"]
    assert verdict["final_answer_correct"] is False
    assert "Only the problem statement was written" in verdict["overall_feedback"]


def test_validate_stream_emits_error_event_on_internal_failure(
    client, sample_work_jpeg
):
    sample_work_jpeg.seek(0)
    with patch(
        "app.routers.validation.run_vision_prompt",
        new=AsyncMock(side_effect=RuntimeError("vision boom")),
    ):
        resp = client.post(
            "/validate-stream",
            files={"image": ("work.jpg", sample_work_jpeg, "image/jpeg")},
            data={"curriculum": "VCE"},
        )
    assert resp.status_code == 200
    assert "event: error" in resp.text
    assert "vision boom" in resp.text


def test_test_submit_validation_errors_and_attempt_conflict(
    client, sample_work_jpeg
):
    # Blank sheet.
    blank = _blank_jpeg()
    resp = client.post(
        "/test-submit",
        files={"image": ("blank.jpg", blank, "image/jpeg")},
        data={"session_id": "sess_blank"},
    )
    assert resp.status_code == 400
    assert "Sheet is empty" in resp.json()["detail"]

    # Missing session id.
    sample_work_jpeg.seek(0)
    missing = client.post(
        "/test-submit",
        files={"image": ("work.jpg", sample_work_jpeg, "image/jpeg")},
        data={"session_id": ""},
    )
    assert missing.status_code == 400
    assert missing.json()["detail"] == "Missing test session id."

    # Reserve a test paper, then reject another candidate's submit.
    paper = client.post(
        "/tests",
        data={
            "mode": "sac",
            "topic": "differentiation",
            "track": "METHODS",
            "total": "2",
        },
    ).json()
    first = _post_pending_attempt(
        client, sample_work_jpeg, "candidate_a", test_id=paper["test_id"]
    )
    assert first.status_code == 200
    second = _post_pending_attempt(
        client, sample_work_jpeg, "candidate_b", test_id=paper["test_id"]
    )
    assert second.status_code == 409
    assert "already been attempted" in second.json()["detail"]


def test_finish_test_unknown_id_and_missing_saved_image(
    client, sample_work_jpeg
):
    unknown = client.post(
        "/finish-test",
        data={"session_id": "s", "test_id": "TST-NOPE"},
    )
    assert unknown.status_code == 404
    assert unknown.json()["detail"] == "Test not found."

    saved = _post_pending_attempt(client, sample_work_jpeg, "sess_missing_img")
    assert saved.status_code == 200
    sub_id = saved.json()["submission_id"]
    image_path = history_db.SUBMISSIONS_DIR / f"{sub_id}.jpg"
    assert image_path.exists()
    image_path.unlink()

    finished = client.post(
        "/finish-test", data={"session_id": "sess_missing_img"}
    )
    assert finished.status_code == 200
    assert finished.json()["total"] == 1
    item = finished.json()["items"][0]
    assert item["submission_id"] == sub_id
    assert item["error_code"] == "MISSING_IMAGE"
    assert item["evaluated"] is False
    assert item["marks_earned"] == 0
    assert "Saved image missing" in item["overall_feedback"]


def test_finish_test_uses_last_step_when_final_tag_missing(
    client, sample_work_jpeg
):
    saved = _post_pending_attempt(client, sample_work_jpeg, "sess_no_final")
    assert saved.status_code == 200
    sub_id = saved.json()["submission_id"]
    ocr = "<type>DIFFERENTIATION</type><step>3x^2 - 2</step>"
    with patch(
        "app.routers.validation.run_vision_prompt",
        new=AsyncMock(return_value=ocr),
    ):
        finished = client.post(
            "/finish-test", data={"session_id": "sess_no_final"}
        )
    assert finished.status_code == 200
    item = finished.json()["items"][0]
    assert item["submission_id"] == sub_id
    assert item["final_answer_latex"] == "3x^2 - 2"
    assert item["final_answer_correct"] is True


def test_finish_test_appends_distinct_final_answer(client, sample_work_jpeg):
    saved = _post_pending_attempt(client, sample_work_jpeg, "sess_append_final")
    assert saved.status_code == 200
    sub_id = saved.json()["submission_id"]
    ocr = (
        "<type>DIFFERENTIATION</type>"
        "<step>2x</step>"
        "<final>2x + 3</final>"
    )
    with patch(
        "app.routers.validation.run_vision_prompt",
        new=AsyncMock(return_value=ocr),
    ):
        finished = client.post(
            "/finish-test", data={"session_id": "sess_append_final"}
        )
    assert finished.status_code == 200
    item = finished.json()["items"][0]
    assert item["final_answer_latex"] == "2x + 3"
    stored = history_db.get_submission(sub_id)
    assert stored["student_steps_latex"] == ["2x", "2x + 3"]


def test_finish_test_records_evaluation_error_when_vision_fails(
    client, sample_work_jpeg
):
    saved = _post_pending_attempt(client, sample_work_jpeg, "sess_eval_error")
    assert saved.status_code == 200
    with patch(
        "app.routers.validation.run_vision_prompt",
        new=AsyncMock(side_effect=RuntimeError("ocr failed")),
    ):
        finished = client.post(
            "/finish-test", data={"session_id": "sess_eval_error"}
        )
    assert finished.status_code == 200
    item = finished.json()["items"][0]
    assert item["error_code"] == "EVALUATION_ERROR"
    assert item["evaluated"] is False
    assert item["error"] == "ocr failed"
    assert "Evaluation failed" in item["overall_feedback"]


def test_worked_solution_route_extracts_blocks_and_reports_errors(monkeypatch):
    client = TestClient(main.app)
    raw = (
        "<worked_step><exp>Setup</exp><latex>x^2</latex></worked_step>\n"
        "<worked_step><latex>2x</latex></worked_step>"
    )
    with patch(
        "app.routers.validation.run_text_prompt",
        new=AsyncMock(return_value=raw),
    ):
        resp = client.post(
            "/worked-solution",
            data={"problem_latex": "x^2", "curriculum": "VCE"},
        )
    assert resp.status_code == 200
    steps = resp.json()["worked_solution"]
    assert steps == [
        {"explanation": "Setup", "latex": "x^2"},
        {"explanation": "Step 2", "latex": "2x"},
    ]

    fallback_raw = "<step>plain latex line</step>"
    with patch(
        "app.routers.validation.run_text_prompt",
        new=AsyncMock(return_value=fallback_raw),
    ):
        fallback = client.post(
            "/worked-solution",
            data={"problem_latex": "x^2", "curriculum": "VCE"},
        )
    assert fallback.status_code == 200
    assert fallback.json()["worked_solution"] == [
        {"explanation": "Step 1", "latex": "plain latex line"}
    ]

    with patch(
        "app.routers.validation.run_text_prompt",
        new=AsyncMock(side_effect=RuntimeError("llm down")),
    ):
        failed = client.post(
            "/worked-solution",
            data={"problem_latex": "x^2", "curriculum": "VCE"},
        )
    assert failed.status_code == 500
    assert "llm down" in failed.json()["detail"]


def test_validate_stream_non_differentiation_topic_skips_sub_skill_detection(
    client, sample_work_jpeg
):
    sample_work_jpeg.seek(0)
    ocr = "<type>INTEGRATION</type><step>x^2</step><final>x^2</final>"
    with patch(
        "app.routers.validation.run_vision_prompt",
        new=AsyncMock(return_value=ocr),
    ):
        resp = client.post(
            "/validate-stream",
            files={"image": ("work.jpg", sample_work_jpeg, "image/jpeg")},
            data={
                "curriculum": "VCE",
                "topic": "Integration",
                "marks": "3",
                "ground_truth_problem": "2",
                "ground_truth_latex": "x^2",
                "session_mode": "practice",
            },
        )
    assert resp.status_code == 200
    verdict = _parse_sse(resp.text)["part3_verdict"]
    assert verdict["final_answer_correct"] is True


def test_finish_test_non_differentiation_topic_skips_sub_skill_detection(
    client, sample_work_jpeg
):
    saved = _post_pending_attempt(
        client,
        sample_work_jpeg,
        "sess_integration_topic",
        topic="Integration",
        question_text="Evaluate the integral.",
        ground_truth_problem="2",
        ground_truth_latex="x^2",
    )
    assert saved.status_code == 200
    ocr = "<type>INTEGRATION</type><step>x^2</step><final>x^2</final>"
    with patch(
        "app.routers.validation.run_vision_prompt",
        new=AsyncMock(return_value=ocr),
    ):
        finished = client.post(
            "/finish-test", data={"session_id": "sess_integration_topic"}
        )
    assert finished.status_code == 200
    item = finished.json()["items"][0]
    assert item["final_answer_correct"] is True


def test_worked_solution_skips_empty_block(monkeypatch):
    client = TestClient(main.app)
    monkeypatch.setattr(
        validation, "extract_all_tags", lambda raw, tag: [""]
    )
    with patch(
        "app.routers.validation.run_text_prompt",
        new=AsyncMock(return_value="anything"),
    ):
        resp = client.post(
            "/worked-solution",
            data={"problem_latex": "x^2", "curriculum": "VCE"},
        )
    assert resp.status_code == 200
    assert resp.json()["worked_solution"] == []
