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


def _parse_sse(text: str):
    events = {}
    for block in text.strip().split("\n\n"):
        lines = block.splitlines()
        ev = next((l[7:] for l in lines if l.startswith("event: ")), "")
        dt = next((l[6:] for l in lines if l.startswith("data: ")), "{}")
        if ev:
            events[ev] = json.loads(dt)
    return events


def test_validate_stream_test_mode_masks_hint_and_solution(client, sample_work_jpeg):
    ocr_xml = "<type>DIFFERENTIATION</type>\n<step>3x^2 - 2</step>\n<final>3x^2 - 2</final>"
    hint_xml = "<answer>3x^2 - 2</answer>\n<hint>Secret worked hint.</hint>"
    with patch("app.routers.validation.run_vision_prompt", new=AsyncMock(return_value=ocr_xml)), \
         patch("app.routers.validation.run_text_prompt", new=AsyncMock(return_value=hint_xml)):
        resp = client.post(
            "/validate-stream",
            files={"image": ("work.jpg", sample_work_jpeg, "image/jpeg")},
            data={
                "curriculum": "VCE",
                "session_mode": "sac",
                "session_id": "sess_mask",
                "ground_truth_problem": "x^3 - 2x",
                "ground_truth_latex": "3x^2 - 2",
            },
        )
    assert resp.status_code == 200
    events = _parse_sse(resp.text)
    verdict = events["part3_verdict"]
    assert verdict["final_answer_correct"] is True
    assert verdict["reference_solution_latex"] == ""
    assert verdict["targeted_hint"] == ""
    assert verdict["marks"] == 3
    assert verdict["marks_earned"] == 3


def test_test_workflow_pending_reattempt_and_individual_finish_evaluation(client, sample_work_jpeg):
    from app.services import history_db

    session_id = "sess_test_flow"
    base_data = {
        "curriculum": "VCE",
        "topic": "Differentiation",
        "track": "METHODS",
        "marks": "3",
        "session_mode": "sac",
        "session_id": session_id,
        "session_title": "SAC Test · Differentiation · METHODS",
        "question_text": "Differentiate f(x) = x^3 - 2x.",
        "ground_truth_problem": "x^3 - 2x",
        "ground_truth_latex": "3x^2 - 2",
        "session_question_index": "0",
    }

    sample_work_jpeg.seek(0)
    r1 = client.post(
        "/test-submit",
        files={"image": ("work1.jpg", sample_work_jpeg, "image/jpeg")},
        data=base_data,
    )
    assert r1.status_code == 200
    first = r1.json()
    assert first["status"] == "pending"
    assert first["session_question_index"] == 0
    assert first["image_url"].endswith(first["submission_id"] + ".jpg")

    # Pending attempts must not leak into History lists, detail, or analytics.
    assert client.get("/history").json()["items"] == []
    assert client.get("/history/analytics").json()["totals"]["attempts"] == 0
    assert client.get(f"/history/{first['submission_id']}").status_code == 404

    # Reattempt on the same problem replaces the pending attempt.
    sample_work_jpeg.seek(0)
    r2 = client.post(
        "/test-submit",
        files={"image": ("work2.jpg", sample_work_jpeg, "image/jpeg")},
        data=base_data,
    )
    assert r2.status_code == 200
    second = r2.json()
    assert second["submission_id"] != first["submission_id"]
    pending = history_db.list_pending_submissions(session_id)
    assert [p["id"] for p in pending] == [second["submission_id"]]
    assert not (history_db.SUBMISSIONS_DIR / f"{first['submission_id']}.jpg").exists()

    # Add a second attempted problem so finish-test evaluates individually.
    sample_work_jpeg.seek(0)
    second_data = dict(base_data)
    second_data["session_question_index"] = "2"
    second_data["marks"] = "2"
    second_data["question_text"] = "Find the derivative of y = x^2."
    second_data["ground_truth_problem"] = "x^2"
    second_data["ground_truth_latex"] = "2x"
    r3 = client.post(
        "/test-submit",
        files={"image": ("work3.jpg", sample_work_jpeg, "image/jpeg")},
        data=second_data,
    )
    assert r3.status_code == 200

    ocr_ok = "<type>DIFFERENTIATION</type>\n<step>3x^2 - 2</step>\n<final>3x^2 - 2</final>"
    with patch("app.routers.validation.run_vision_prompt", new=AsyncMock(return_value=ocr_ok)):
        fin = client.post("/finish-test", data={"session_id": session_id})
    assert fin.status_code == 200
    body = fin.json()
    assert body["session_id"] == session_id
    assert body["total"] == 2
    assert body["marks"] == 5
    assert body["marks_earned"] == 3
    assert body["correct"] == 1
    items = {it["session_question_index"]: it for it in body["items"]}
    assert set(items) == {0, 2}
    item0 = items[0]
    assert item0["submission_id"] == second["submission_id"]
    assert item0["image_url"].endswith(second["submission_id"] + ".jpg")
    assert item0["final_answer_correct"] is True
    assert item0["marks"] == 3 and item0["marks_earned"] == 3
    assert item0["overall_feedback"]
    assert item0["evaluated"] is True
    assert item0["step_by_step"]
    assert "reference_solution_latex" not in item0
    assert "tutor_hint" not in item0
    # Index 2 answer 3x^2 - 2 is not the reference 2x, so it is wrong but still
    # gets its own evaluation and score.
    item2 = items[2]
    assert item2["final_answer_correct"] is False
    assert item2["marks"] == 2 and item2["marks_earned"] == 0
    assert item2["evaluated"] is True

    # Finalized test answers now appear in History and analytics, but hints,
    # reference solutions and stored ground truth stay masked in the API.
    hist = client.get("/history?session_mode=sac").json()["items"]
    assert len(hist) == 2
    assert {h["session_question_index"] for h in hist} == {0, 2}
    detail0 = client.get(f"/history/{second['submission_id']}").json()
    assert detail0["reference_solution_latex"] == ""
    assert detail0["tutor_hint"] == ""
    assert "ground_truth_latex" not in detail0["raw_meta"]
    assert "ground_truth_problem" not in detail0["raw_meta"]
    analytics = client.get("/history/analytics").json()
    assert analytics["totals"]["attempts"] == 2
    assert analytics["totals"]["marks_earned"] == 3


def test_finish_test_with_no_attempts_returns_empty_results(client):
    resp = client.post("/finish-test", data={"session_id": "missing_session"})
    assert resp.status_code == 200
    assert resp.json() == {
        "session_id": "missing_session",
        "total": 0,
        "correct": 0,
        "marks": 0,
        "marks_earned": 0,
        "items": [],
    }


def test_only_restated_problem_covers_all_branches():
    from app.routers.validation import _only_restated_problem

    assert _only_restated_problem([r"x = t^2 + 1"], "", "") is False
    assert _only_restated_problem([], "", r"x = t^2 + 1, y = t^3 - 3t") is True
    assert _only_restated_problem([], r"x = t^2 + 1", r"x = t^2 + 1, y = t^3 - 3t") is True
    assert (
        _only_restated_problem(
            [r"x = t^2 + 1", r"y = t^3 - 3t"],
            r"y = t^3 - 3t",
            r"x = t^2 + 1, y = t^3 - 3t",
        )
        is True
    )
    assert (
        _only_restated_problem(
            [r"x = t^2 + 1", r"y = t^3 - 3t", r"\frac{dy}{dx} = \frac{3t^2 - 3}{2t}"],
            r"\frac{3t^2 - 3}{2t}",
            r"x = t^2 + 1, y = t^3 - 3t",
        )
        is False
    )


def test_finish_test_scores_zero_when_only_problem_statement_written(monkeypatch, tmp_path):
    from fastapi.testclient import TestClient
    import main
    from app.routers import validation as val_mod

    img_file = tmp_path / "sub_echo.jpg"
    img_file.write_bytes(b"\xff\xd8\xff\xe0fakejpeg")
    monkeypatch.setattr(val_mod.history_db, "SUBMISSIONS_DIR", tmp_path)

    pending_row = {
        "id": "sub_echo",
        "session_question_index": 0,
        "topic": "Differentiation",
        "board": "VCE",
        "marks": 3,
        "question_text": r"For \(x = t^2 + 1, y = t^3 - 3t\), find \(\frac{dy}{dx}\).",
        "question_latex": r"x = t^2 + 1, y = t^3 - 3t",
        "reference_solution_latex": r"\frac{3t^2 - 3}{2t}",
        "image_url": "/static/submissions/sub_echo.jpg",
    }
    monkeypatch.setattr(val_mod, "list_pending_submissions", lambda sid: [pending_row])
    monkeypatch.setattr(val_mod, "optimize_image_for_vlm", lambda raw: "ZmFrZQ==")

    captured_prompts = []

    async def fake_vision(system_prompt, user_text, b64_image, max_tokens=600):
        captured_prompts.append(user_text)
        return (
            "<type>DIFFERENTIATION</type>"
            "<step>x = t^2 + 1</step>"
            "<step>y = t^3 - 3t</step>"
            "<final>y = t^3 - 3t</final>"
        )

    def fake_finalize(sub_id, **kwargs):
        earned = 3 if kwargs.get("final_answer_correct") else 0
        return {"marks": 3, "marks_earned": earned, "error_code": "INCOMPLETE_WORK", "step_by_step_json": "[]"}

    monkeypatch.setattr(val_mod, "run_vision_prompt", fake_vision)
    monkeypatch.setattr(val_mod, "finalize_submission", fake_finalize)

    client = TestClient(main.app)
    resp = client.post("/finish-test", data={"session_id": "sess_echo"})
    assert resp.status_code == 200
    body = resp.json()
    assert len(captured_prompts) == 1
    assert "Known problem:" not in captured_prompts[0]
    item = body["items"][0]
    assert item["final_answer_correct"] is False
    assert item["marks_earned"] == 0
    assert "Only the problem statement was written" in item["overall_feedback"]
