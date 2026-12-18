from unittest.mock import AsyncMock, patch


def _create_paper(client, **overrides):
    data = {
        "mode": "sac",
        "topic": "differentiation",
        "track": "METHODS",
        "exam_type": "short-answer",
        "total": "10",
    }
    data.update(overrides)
    resp = client.post("/tests", data=data)
    assert resp.status_code == 200, resp.text
    return resp.json()


def test_create_get_and_complete_test_paper(client):
    paper = _create_paper(client)
    test_id = paper["test_id"]
    assert test_id.startswith("TST-")
    assert paper["mode"] == "sac"
    assert paper["topic"] == "differentiation"
    assert paper["track"] == "METHODS"
    assert paper["target_sub_skill"] == ""
    assert paper["total"] == 10
    assert paper["available"] is True
    assert len(paper["questions"]) == 10
    assert all(q is None for q in paper["questions"])

    fetched = client.get(f"/tests/{test_id}")
    assert fetched.status_code == 200
    assert fetched.json()["test_id"] == test_id
    assert fetched.json()["available"] is True

    completed = client.post(
        f"/tests/{test_id}/complete",
        data={"session_id": "session_a", "completed_by": "candidate_a"},
    )
    assert completed.status_code == 200
    body = completed.json()
    assert body["status"] == "completed"
    assert body["available"] is False
    assert body["completed_session_id"] == "session_a"
    assert body["completed_by"] == "candidate_a"

    assert client.get("/tests/TST-DOESNOTEXIST").status_code == 404


def test_test_paper_question_is_frozen_and_reused_by_another_candidate(client):
    paper = _create_paper(client)
    test_id = paper["test_id"]
    generated = (
        "<marks>3</marks>\n"
        "<text>Differentiate \\( y = x^5 - 3x^2 + 7 \\).</text>\n"
        "<latex>y = x^5 - 3x^2 + 7</latex>\n"
        "<answer>5x^4 - 6x</answer>"
    )

    with patch(
        "app.routers.questions.run_text_prompt",
        new=AsyncMock(return_value=generated),
    ) as mocked:
        first = client.post(
            "/generate-question",
            data={
                "board": "VCE",
                "topic": "differentiation",
                "track": "METHODS",
                "test_id": test_id,
                "session_id": "candidate_a",
                "question_index": "0",
            },
        )
    assert first.status_code == 200, first.text
    assert mocked.await_count >= 1

    stored = client.get(f"/tests/{test_id}").json()
    assert stored["available"] is True
    assert stored["questions"][0]["question_latex"] == "y = x^5 - 3x^2 + 7"
    assert stored["questions"][1] is None

    # A second candidate receives the exact stored question without any new
    # model generation call for that index.
    with patch(
        "app.routers.questions.run_text_prompt",
        new=AsyncMock(side_effect=AssertionError("should not regenerate cached question")),
    ):
        second = client.post(
            "/generate-question",
            data={
                "board": "VCE",
                "topic": "differentiation",
                "track": "METHODS",
                "test_id": test_id,
                "session_id": "candidate_b",
                "question_index": "0",
            },
        )
    assert second.status_code == 200
    assert second.json() == first.json()

    # Finishing (even with zero attempts) consumes the paper.
    finish_a = client.post(
        "/finish-test",
        data={"session_id": "candidate_a", "test_id": test_id},
    )
    assert finish_a.status_code == 200
    assert finish_a.json()["items"] == []
    assert client.get(f"/tests/{test_id}").json()["available"] is False

    # Once attempted, another candidate cannot generate or finish it.
    blocked_gen = client.post(
        "/generate-question",
        data={
            "board": "VCE",
            "topic": "differentiation",
            "track": "METHODS",
            "test_id": test_id,
            "session_id": "candidate_b",
            "question_index": "1",
        },
    )
    assert blocked_gen.status_code == 409
    blocked_finish = client.post(
        "/finish-test",
        data={"session_id": "candidate_b", "test_id": test_id},
    )
    assert blocked_finish.status_code == 409


def test_unknown_test_id_returns_404_on_generate_and_submit(client, sample_work_jpeg):
    resp = client.post(
        "/generate-question",
        data={
            "board": "VCE",
            "topic": "differentiation",
            "track": "METHODS",
            "test_id": "TST-NOPE",
            "session_id": "candidate_x",
            "question_index": "0",
        },
    )
    assert resp.status_code == 404
    submit = client.post(
        "/test-submit",
        files={"image": ("work.jpg", sample_work_jpeg, "image/jpeg")},
        data={
            "session_id": "candidate_x",
            "session_mode": "sac",
            "session_question_index": "0",
            "test_id": "TST-NOPE",
        },
    )
    assert submit.status_code == 404


def test_first_saved_answer_reserves_paper_for_that_session_only(
    client, sample_work_jpeg
):
    paper = _create_paper(client)
    test_id = paper["test_id"]

    submit = client.post(
        "/test-submit",
        files={"image": ("work.jpg", sample_work_jpeg, "image/jpeg")},
        data={
            "session_id": "candidate_a",
            "session_mode": "sac",
            "session_title": "SAC Test",
            "session_question_index": "0",
            "test_id": test_id,
            "ground_truth_problem": "y = x^2",
            "ground_truth_latex": "2x",
        },
    )
    assert submit.status_code == 200, submit.text

    stored = client.get(f"/tests/{test_id}").json()
    assert stored["status"] == "attempted"
    assert stored["available"] is False
    assert stored["completed_session_id"] == "candidate_a"

    # Another candidate can no longer load questions from the attempted paper.
    other = client.post(
        "/generate-question",
        data={
            "board": "VCE",
            "topic": "differentiation",
            "track": "METHODS",
            "test_id": test_id,
            "session_id": "candidate_b",
            "question_index": "0",
        },
    )
    assert other.status_code == 409

    # The candidate who attempted it can still finish and evaluate the answer.
    ocr_xml = "<type>DIFFERENTIATION</type>\n<step>2x</step>\n<final>2x</final>"
    with patch(
        "app.routers.validation.run_vision_prompt",
        new=AsyncMock(return_value=ocr_xml),
    ):
        finish = client.post(
            "/finish-test",
            data={"session_id": "candidate_a", "test_id": test_id},
        )
    assert finish.status_code == 200, finish.text
    assert finish.json()["total"] == 1
    assert client.get(f"/tests/{test_id}").json()["status"] == "completed"


def test_test_paper_persists_target_sub_skill(client):
    paper = _create_paper(
        client,
        mode="mock_exam",
        topic="exponentials_logs_and_trig",
        track="SPECIALIST",
        target_sub_skill="linear_trig_combination",
    )
    assert paper["target_sub_skill"] == "linear_trig_combination"
    assert paper["mode"] == "mock_exam"
    assert paper["topic"] == "exponentials_logs_and_trig"
    assert paper["track"] == "SPECIALIST"
    fetched = client.get(f"/tests/{paper['test_id']}").json()
    assert fetched["target_sub_skill"] == "linear_trig_combination"
