from typing import Optional

from fastapi import APIRouter, Form, HTTPException

from app.services import history_db

router = APIRouter(prefix="/tests", tags=["Tests"])


@router.post("")
async def api_create_test(
    mode: str = Form("sac"),
    topic: str = Form("differentiation"),
    track: str = Form("METHODS"),
    exam_type: str = Form("short-answer"),
    target_sub_skill: str = Form(""),
    total: int = Form(10),
    created_by: str = Form(""),
):
    """Create a fixed test paper with a shareable server-side test id."""
    return history_db.create_test(
        mode=mode,
        topic=topic,
        track=track,
        exam_type=exam_type,
        target_sub_skill=target_sub_skill,
        total=total,
        created_by=created_by,
    )


@router.get("/{test_id}")
async def api_get_test(test_id: str):
    test = history_db.get_test(test_id)
    if not test:
        raise HTTPException(status_code=404, detail="Test not found")
    return test


@router.post("/{test_id}/complete")
async def api_complete_test(
    test_id: str,
    session_id: str = Form(""),
    completed_by: str = Form(""),
    status: str = Form("completed"),
):
    test = history_db.complete_test(
        test_id,
        session_id=session_id,
        completed_by=completed_by,
        status=status,
    )
    if not test:
        raise HTTPException(status_code=404, detail="Test not found")
    return test
