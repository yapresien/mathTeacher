import email.message
import json
import urllib.request
from types import SimpleNamespace

import pytest

from app.curriculum_profiles import BOARD_PROFILES, get_board_profile
from app.services import bank_retriever, llm_client


def test_board_profiles_cover_known_boards_and_fall_back_to_vce():
    assert get_board_profile("vce").board_id == "VCE"
    assert get_board_profile("CBSE").board_id == "CBSE"
    assert get_board_profile("AP").board_id == "AP"
    assert set(BOARD_PROFILES) == {"VCE", "CBSE", "AP"}
    assert get_board_profile("unknown-board").board_id == "VCE"
    assert get_board_profile("").board_id == "VCE"


def test_load_exemplars_skips_blank_and_other_board_rows(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    bank = tmp_path / "training" / "artifacts" / "differentiation" / "bank.jsonl"
    bank.parent.mkdir(parents=True)
    bank.write_text(
        "\n"
        "   \n"
        + json.dumps({"board": "CBSE", "question_text": "CBSE row"})
        + "\n"
        + json.dumps({"board": "VCE", "question_text": "VCE row 1"})
        + "\n"
        + json.dumps({"board": "vce", "question_text": "VCE row 2"})
        + "\n"
        + json.dumps({"board": "AP", "question_text": "AP row"})
        + "\n",
        encoding="utf-8",
    )

    rows = bank_retriever.load_exemplars(
        board="VCE", topic="differentiation", limit=10
    )
    assert {row["question_text"] for row in rows} == {"VCE row 1", "VCE row 2"}

    # Only non-matching rows in the bank -> empty result after filtering.
    bank.write_text(
        json.dumps({"board": "CBSE", "question_text": "CBSE row"}) + "\n",
        encoding="utf-8",
    )
    assert bank_retriever.load_exemplars(board="VCE", topic="differentiation") == []


def test_strip_thinking_removes_complete_and_unclosed_blocks():
    assert llm_client._strip_thinking("  2x + 1  ") == "2x + 1"
    complete = "\x3cthink\x3ePlan first\x3c/think\x3e\nVisible answer"
    unclosed = "Plan first\n\x3cthink\x3eNever finishes"
    assert llm_client._strip_thinking(complete) == "Visible answer"
    assert llm_client._strip_thinking(unclosed) == "Plan first"
    assert llm_client._strip_thinking("") == ""


@pytest.mark.anyio
async def test_run_vision_prompt_formats_image_request_and_strips_thinking(
    monkeypatch,
):
    captured = {}

    class FakeCompletions:
        def __init__(self, content):
            self.content = content

        async def create(self, **kwargs):
            captured.update(kwargs)
            return SimpleNamespace(
                choices=[
                    SimpleNamespace(
                        message=SimpleNamespace(content=self.content)
                    )
                ]
            )

    monkeypatch.setattr(
        llm_client,
        "client",
        SimpleNamespace(
            chat=SimpleNamespace(completions=FakeCompletions("  final result  "))
        ),
    )

    out = await llm_client.run_vision_prompt(
        system_prompt="sys",
        user_text="transcribe",
        b64_image="QUJD",
        max_tokens=123,
    )
    assert out == "final result"
    assert captured["model"] == llm_client.VLM_MODEL
    assert captured["max_tokens"] == 123
    assert captured["extra_body"]["keep_alive"] == llm_client.KEEP_ALIVE_DURATION
    content = captured["messages"][1]["content"]
    assert content[0]["image_url"]["url"] == "data:image/jpeg;base64,QUJD"
    assert content[1] == {"type": "text", "text": "transcribe"}

    # A missing message body should still return an empty string.
    monkeypatch.setattr(
        llm_client,
        "client",
        SimpleNamespace(
            chat=SimpleNamespace(completions=FakeCompletions(None))
        ),
    )
    assert (
        await llm_client.run_vision_prompt("sys", "user", "QQ==") == ""
    )


@pytest.mark.anyio
async def test_run_text_prompt_uses_native_chat_endpoint(monkeypatch):
    captured = {}

    class FakeResponse:
        def __init__(self, payload):
            self._payload = json.dumps(payload).encode("utf-8")

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def read(self):
            return self._payload

    def fake_urlopen(req, timeout=None):
        captured["url"] = req.full_url
        captured["timeout"] = timeout
        captured["headers"] = dict(req.header_items())
        captured["payload"] = json.loads(req.data.decode("utf-8"))
        return FakeResponse(
            {
                "message": {
                    "content": "  \x3cthink\x3eReasoning\x3c/think\x3e2x + 3  "
                }
            }
        )

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    out = await llm_client.run_text_prompt(
        system_prompt="sys prompt",
        user_text="user prompt",
        temperature=0.25,
        max_tokens=321,
        think=True,
    )
    assert out == "2x + 3"
    assert captured["url"].endswith("/api/chat")
    assert captured["timeout"] == 60
    assert captured["payload"]["model"] == llm_client.REASONING_MODEL
    assert captured["payload"]["think"] is True
    assert captured["payload"]["options"]["temperature"] == 0.25
    assert captured["payload"]["options"]["num_predict"] == 321
    assert captured["payload"]["messages"] == [
        {"role": "system", "content": "sys prompt"},
        {"role": "user", "content": "user prompt"},
    ]
    assert captured["headers"]["Content-type"] == "application/json"
