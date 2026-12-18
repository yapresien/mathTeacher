import pytest
from fastapi import HTTPException

from app.routers import drafts as drafts_router
from app.services import history_db


def test_draft_validated_rejects_non_object_and_oversized_payload(client, monkeypatch):
    with pytest.raises(HTTPException) as exc:
        drafts_router._validated(["not", "an", "object"])
    assert exc.value.status_code == 422

    # A non-dict state value is rejected as well.
    resp = client.put("/drafts/bad-state", json={"state": []})
    assert resp.status_code == 422

    monkeypatch.setattr(drafts_router, "_MAX_PAYLOAD_CHARS", 80)
    oversized = client.post(
        "/drafts/oversized",
        json={"state": {"ops": []}, "padding": "x" * 200},
    )
    assert oversized.status_code == 413
    assert oversized.json()["detail"] == "Draft payload too large"


def test_history_missing_delete_and_pending_detail(client):
    assert client.delete("/history/does-not-exist").status_code == 404

    pending_id = history_db.save_submission(
        raw_image_bytes=b"pending",
        board="VCE",
        topic="Differentiation",
        track="METHODS",
        marks=3,
        question_text="q",
        question_latex="q",
        problem_type="PENDING",
        student_steps=[],
        final_answer_latex="",
        reference_solution_latex="",
        final_answer_correct=False,
        step_by_step=[],
        tutor_hint="",
        session_mode="sac",
        evaluation_pending=True,
    )
    assert client.get(f"/history/{pending_id}").status_code == 404


def test_complete_unknown_test_id_returns_404(client):
    resp = client.post(
        "/tests/TST-DOESNOTEXIST/complete",
        data={"session_id": "s", "completed_by": "c"},
    )
    assert resp.status_code == 404
    assert resp.json()["detail"] == "Test not found"


def test_draft_payload_without_state_is_valid(client):
    resp = client.put("/drafts/no-state", json={"savedAt": 123, "context": {}})
    assert resp.status_code == 200
    assert resp.json()["draftId"] == "no-state"


def test_history_sac_detail_tolerates_non_dict_raw_meta(client, sample_work_jpeg):
    sub_id = history_db.save_submission(
        raw_image_bytes=b"img",
        board="VCE",
        topic="Differentiation",
        track="METHODS",
        marks=3,
        question_text="q",
        question_latex="q",
        problem_type="DIFFERENTIATION",
        student_steps=["2x"],
        final_answer_latex="2x",
        reference_solution_latex="2x",
        final_answer_correct=False,
        step_by_step=[],
        tutor_hint="",
        session_mode="sac",
        raw_meta={"ground_truth_latex": "2x", "ground_truth_problem": "x^2"},
    )
    with history_db._connect() as conn:
        conn.execute(
            "UPDATE submissions SET raw_meta_json = ? WHERE id = ?",
            ('["not", "a", "dict"]', sub_id),
        )
    detail = client.get(f"/history/{sub_id}")
    assert detail.status_code == 200
    assert detail.json()["raw_meta"] == ["not", "a", "dict"]
    assert detail.json()["reference_solution_latex"] == ""
    assert detail.json()["tutor_hint"] == ""
