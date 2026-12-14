import pytest
from training.topics import differentiation as diff_topic

@pytest.mark.live
@pytest.mark.parametrize("track", ["METHODS", "SPECIALIST"])
def test_live_endpoint_respects_track_and_nonempty_latex(client, track):
    resp = client.post(
        "/generate-question",
        data={
            "board": "VCE",
            "topic": "differentiation",
            "track": track,
            "exam_type": "short-answer",
        },
    )
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["question_text"].strip() != ""
    assert data["question_latex"].strip() != ""
    assert data["exact_answer_latex"].strip() != ""

    cls = diff_topic.classify(
        data["question_text"], data["question_latex"], data["exact_answer_latex"]
    )
    assert cls.track == track, f"Track leak! Expected {track}, got {cls.track}: {data}"

@pytest.mark.live
def test_live_validate_stream_persists_history_and_handwork(client, sample_work_jpeg, tmp_path, monkeypatch):
    from app.services import history_db

    monkeypatch.setattr(history_db, "DB_PATH", tmp_path / "live_e2e.db")
    monkeypatch.setattr(history_db, "SUBMISSIONS_DIR", tmp_path / "live_subs")

    resp = client.post(
        "/validate-stream",
        files={"image": ("live_work.jpg", sample_work_jpeg, "image/jpeg")},
        data={
            "curriculum": "VCE",
            "topic": "Differentiation",
            "track": "METHODS",
            "marks": "3",
            "session_mode": "drill",
            "time_spent_sec": "30",
            "question_text": "Differentiate f(x) = x^2 + 1.",
            "ground_truth_problem": "x^2 + 1",
            "ground_truth_latex": "2x",
        },
    )
    assert resp.status_code == 200, resp.text
    items = client.get("/history?session_mode=drill").json()["items"]
    assert len(items) == 1
    assert items[0]["question_latex"] == "x^2 + 1"
    assert (tmp_path / "live_subs" / f"{items[0]['id']}.jpg").exists()
