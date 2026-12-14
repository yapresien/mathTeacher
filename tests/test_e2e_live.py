from fastapi.testclient import TestClient
import pytest
from main import app
from training.topics import differentiation as diff_topic

client = TestClient(app)


@pytest.mark.live
@pytest.mark.parametrize("track", ["METHODS", "SPECIALIST"])
def test_live_endpoint_respects_track_and_nonempty_latex(track):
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
