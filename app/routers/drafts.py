import json
from typing import Any, Dict

from fastapi import APIRouter, Body, HTTPException

from app.services.history_db import delete_draft, get_draft, get_latest_draft, upsert_draft

router = APIRouter(tags=["Drafts"])

_MAX_PAYLOAD_CHARS = 3_000_000


def _validated(payload: Any) -> Dict[str, Any]:
    if not isinstance(payload, dict):
        raise HTTPException(status_code=422, detail="Draft payload must be a JSON object")
    state = payload.get("state")
    if state is not None:
        if not isinstance(state, dict) or not isinstance(state.get("ops"), list):
            raise HTTPException(status_code=422, detail="Draft state.ops must be a list")
    if len(json.dumps(payload)) > _MAX_PAYLOAD_CHARS:
        raise HTTPException(status_code=413, detail="Draft payload too large")
    return payload


@router.get("/drafts/latest")
async def api_latest_draft():
    payload = get_latest_draft()
    if payload is None:
        raise HTTPException(status_code=404, detail="No draft found")
    return payload


@router.put("/drafts/{draft_id}")
@router.post("/drafts/{draft_id}")
async def api_upsert_draft(draft_id: str, payload: Dict[str, Any] = Body(...)):
    # POST exists alongside PUT so navigator.sendBeacon can flush layer 3 on
    # page hide/crash (sendBeacon only supports POST).
    return upsert_draft(draft_id, _validated(payload))


@router.get("/drafts/{draft_id}")
async def api_get_draft(draft_id: str):
    payload = get_draft(draft_id)
    if payload is None:
        raise HTTPException(status_code=404, detail="Draft not found")
    return payload


@router.delete("/drafts/{draft_id}")
async def api_delete_draft(draft_id: str):
    return {"deleted": delete_draft(draft_id)}
