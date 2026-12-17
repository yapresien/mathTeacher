from fastapi import APIRouter, HTTPException, Query
from app.services.history_db import (
    delete_submission,
    get_analytics_report,
    get_submission,
    list_submissions,
    recompute_all_analytics,
)

router = APIRouter(prefix="/history", tags=["History"])

@router.get("")
async def api_list_history(
    limit: int = Query(50, ge=1, le=200),
    status: str = Query("all"),
    session_mode: str = Query("all"),
    error_code: str = Query(""),
    topic: str = Query(""),
):
    return {
        "items": list_submissions(
            limit=limit,
            status=status,
            session_mode=session_mode,
            error_code=error_code,
            topic=topic,
        )
    }

@router.get("/analytics")
async def api_history_analytics(topic: str = Query("")):
    return get_analytics_report(topic=topic)

@router.post("/recompute")
async def api_recompute_history():
    updated = recompute_all_analytics()
    return {"recomputed_rows": updated}

@router.get("/{sub_id}")
async def api_get_history_detail(sub_id: str):
    item = get_submission(sub_id)
    if not item or item.get("evaluation_pending"):
        raise HTTPException(status_code=404, detail="Submission not found")
    if (item.get("session_mode") or "").lower() in {"sac", "mock_exam"}:
        # SAC / Mock Exam attempts are evaluation-only: never expose hints,
        # reference solutions, or stored ground truth through the API.
        item["reference_solution_latex"] = ""
        item["tutor_hint"] = ""
        raw_meta = item.get("raw_meta")
        if isinstance(raw_meta, dict):
            raw_meta.pop("ground_truth_latex", None)
            raw_meta.pop("ground_truth_problem", None)
    return item

@router.delete("/{sub_id}")
async def api_delete_history(sub_id: str):
    if not delete_submission(sub_id):
        raise HTTPException(status_code=404, detail="Submission not found")
    return {"deleted": sub_id}
