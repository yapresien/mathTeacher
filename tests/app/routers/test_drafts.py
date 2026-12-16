def _payload(saved_at, ops=None):
    return {
        "savedAt": saved_at,
        "context": {"topic": "differentiation"},
        "state": {"ops": ops if ops is not None else [{"type": "stroke", "points": [{"x": 1, "y": 2}]}]},
    }


def test_draft_roundtrip_latest_and_delete(client):
    resp = client.put("/drafts/draft-1", json=_payload(1000))
    assert resp.status_code == 200
    assert resp.json()["draftId"] == "draft-1"
    assert resp.json()["savedAt"] == 1000

    got = client.get("/drafts/draft-1")
    assert got.status_code == 200
    assert got.json()["state"]["ops"][0]["points"] == [{"x": 1, "y": 2}]

    # Newer save for another draft wins /drafts/latest
    client.put("/drafts/draft-2", json=_payload(2000))
    latest = client.get("/drafts/latest")
    assert latest.status_code == 200
    assert latest.json()["draftId"] == "draft-2"

    # Upsert same id replaces payload and timestamp
    client.post("/drafts/draft-1", json=_payload(3000))
    latest = client.get("/drafts/latest")
    assert latest.json()["draftId"] == "draft-1"
    assert latest.json()["savedAt"] == 3000

    deleted = client.delete("/drafts/draft-1")
    assert deleted.status_code == 200
    assert deleted.json()["deleted"] is True
    assert client.get("/drafts/draft-1").status_code == 404


def test_draft_validation_and_missing(client):
    assert client.get("/drafts/latest").status_code == 404
    assert client.get("/drafts/nope").status_code == 404
    assert client.delete("/drafts/nope").json() == {"deleted": False}

    bad = client.put("/drafts/bad", json={"state": {"ops": "not-a-list"}})
    assert bad.status_code == 422
