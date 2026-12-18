from unittest.mock import AsyncMock, patch
from app.services import history_db

def test_history_filtering_analytics_and_recompute_endpoints(client, sample_work_jpeg, tmp_path, monkeypatch):
    monkeypatch.setattr(history_db, "DB_PATH", tmp_path / "router_hist.db")
    monkeypatch.setattr(history_db, "SUBMISSIONS_DIR", tmp_path / "subs")

    # 1. Submit an incorrect Mock Exam attempt (missing inner derivative)
    ocr_bad = "<type>DIFFERENTIATION</type>\n<step>e^{3x}</step>\n<final>e^{3x}</final>"
    hint_bad = "<answer>3e^{3x}</answer>\n<hint>Check the inner derivative of 3x.</hint>"
    with patch("app.routers.validation.run_vision_prompt", new=AsyncMock(return_value=ocr_bad)), \
         patch("app.routers.validation.run_text_prompt", new=AsyncMock(return_value=hint_bad)):
        r1 = client.post(
            "/validate-stream",
            files={"image": ("w1.jpg", sample_work_jpeg, "image/jpeg")},
            data={
                "curriculum": "VCE",
                "topic": "Differentiation",
                "track": "METHODS",
                "marks": "3",
                "session_mode": "mock_exam",
                "time_spent_sec": "95",
                "stroke_count": "8",
                "undo_count": "2",
                "input_device": "pen",
                "question_text": "Differentiate y = e^{3x}.",
                "ground_truth_problem": "y = e^{3x}",
                "ground_truth_latex": "3e^{3x}",
            },
        )
    assert r1.status_code == 200

    # 2. Submit a correct Practice attempt (with dy/dx = prefix)
    sample_work_jpeg.seek(0)
    ocr_ok = "<type>DIFFERENTIATION</type>\n<step>3x^2 - 2</step>\n<final>\\frac{dy}{dx} = 3x^2 - 2</final>"
    hint_ok = "<answer>3x^2 - 2</answer>\n<hint>Exact power rule derivative.</hint>"
    with patch("app.routers.validation.run_vision_prompt", new=AsyncMock(return_value=ocr_ok)), \
         patch("app.routers.validation.run_text_prompt", new=AsyncMock(return_value=hint_ok)):
        r2 = client.post(
            "/validate-stream",
            files={"image": ("w2.jpg", sample_work_jpeg, "image/jpeg")},
            data={
                "curriculum": "VCE",
                "topic": "Differentiation",
                "track": "METHODS",
                "marks": "3",
                "session_mode": "practice",
                "time_spent_sec": "40",
                "question_text": "Differentiate f(x) = x^3 - 2x.",
                "ground_truth_problem": "x^3 - 2x",
                "ground_truth_latex": "3x^2 - 2",
            },
        )
    assert r2.status_code == 200

    # 3. Verify session_mode & status filters on GET /history
    mock_only = client.get("/history?session_mode=mock_exam").json()["items"]
    assert len(mock_only) == 1
    assert mock_only[0]["final_answer_correct"] is False
    assert mock_only[0]["time_spent_sec"] == 95
    assert mock_only[0]["input_device"] == "pen"

    correct_only = client.get("/history?status=correct").json()["items"]
    assert len(correct_only) == 1
    assert correct_only[0]["marks_earned"] == 3

    # 4. Verify GET /history/analytics & POST /history/recompute
    analytics = client.get("/history/analytics").json()
    assert analytics["totals"]["attempts"] == 2
    assert analytics["totals"]["correct"] == 1
    assert len(analytics["by_session_mode"]) == 2

    recomp = client.post("/history/recompute")
    assert recomp.status_code == 200
    assert recomp.json()["recomputed_rows"] == 2

    # 5. Verify detail & delete cleanup. Test-mode attempts stay
    # evaluation-only: no tutor hint or reference solution is returned.
    sub_id = mock_only[0]["id"]
    detail = client.get(f"/history/{sub_id}").json()
    assert detail["tutor_hint"] == ""
    assert detail["reference_solution_latex"] == ""
    assert detail["final_answer_correct"] is False
    practice_detail = client.get(f"/history/{correct_only[0]['id']}").json()
    assert practice_detail["reference_solution_latex"]
    assert client.delete(f"/history/{sub_id}").status_code == 200
    assert client.get(f"/history/{sub_id}").status_code == 404

def test_retry_submission_tracks_attempt_number_and_parent_id(client, sample_work_jpeg, tmp_path, monkeypatch):
    monkeypatch.setattr(history_db, "DB_PATH", tmp_path / "retry.db")
    monkeypatch.setattr(history_db, "SUBMISSIONS_DIR", tmp_path / "subs")

    ocr_bad = "<type>DIFFERENTIATION</type>\n<step>2x</step>\n<final>2x</final>"
    with patch("app.routers.validation.run_vision_prompt", new=AsyncMock(return_value=ocr_bad)):
        client.post(
            "/validate-stream",
            files={"image": ("a1.jpg", sample_work_jpeg, "image/jpeg")},
            data={
                "curriculum": "VCE",
                "topic": "Differentiation",
                "track": "METHODS",
                "marks": "3",
                "question_text": "Differentiate f(x) = x^3.",
                "ground_truth_problem": "f(x) = x^3",
                "ground_truth_latex": "3x^2",
            },
        )

    first = client.get("/history").json()["items"][0]
    assert first["attempt_number"] == 1

    sample_work_jpeg.seek(0)
    ocr_ok = "<type>DIFFERENTIATION</type>\n<step>3x^2</step>\n<final>3x^2</final>"
    with patch("app.routers.validation.run_vision_prompt", new=AsyncMock(return_value=ocr_ok)):
        client.post(
            "/validate-stream",
            files={"image": ("a2.jpg", sample_work_jpeg, "image/jpeg")},
            data={
                "curriculum": "VCE",
                "topic": "Differentiation",
                "track": "METHODS",
                "marks": "3",
                "attempt_number": "2",
                "parent_submission_id": first["id"],
                "question_text": "Differentiate f(x) = x^3.",
                "ground_truth_problem": "f(x) = x^3",
                "ground_truth_latex": "3x^2",
            },
        )

    latest = client.get("/history").json()["items"][0]
    assert latest["attempt_number"] == 2
    assert latest["final_answer_correct"] is True
    detail = client.get(f"/history/{latest['id']}").json()
    assert detail["parent_submission_id"] == first["id"]

def test_dashboard_and_whiteboard_routes_render(client):
    r_dash = client.get("/")
    assert r_dash.status_code == 200
    assert "VCE MathMentor" in r_dash.text
    assert "startPracticeBtn" in r_dash.text
    assert "startDrillBtn" in r_dash.text
    assert "openTestModalBtn" in r_dash.text
    assert "takeTestModal" in r_dash.text
    assert "testTypeSelect" in r_dash.text
    assert "testTopicSelect" in r_dash.text
    assert "testSubtopicSelect" in r_dash.text
    assert "practiceModal" in r_dash.text
    assert "practiceTopicSelect" in r_dash.text
    assert "practiceSubtopicSelect" in r_dash.text
    assert "topic-catalog.js" in r_dash.text
    assert "dashAnalyticsScope" in r_dash.text
    assert "dashMode" not in r_dash.text
    assert "dashTopic" not in r_dash.text
    assert "dashTrack" not in r_dash.text
    assert "startSessionBtn" not in r_dash.text
    assert "startTestBtn" not in r_dash.text
    assert "dashTestMode" not in r_dash.text

    r_wb = client.get("/whiteboard")
    assert r_wb.status_code == 200
    assert "boardCanvas" in r_wb.text
    assert "sessionFinishBtn" in r_wb.text
    assert "subtopicSelect" in r_wb.text
    assert "topic-catalog.js" in r_wb.text
    assert "session-mode.js" in r_wb.text
