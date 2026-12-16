import re
from openai import AsyncOpenAI
from app.config import (
    OLLAMA_BASE_URL,
    OLLAMA_API_KEY,
    VLM_MODEL,
    REASONING_MODEL,
    KEEP_ALIVE_DURATION,
)

client = AsyncOpenAI(base_url=OLLAMA_BASE_URL, api_key=OLLAMA_API_KEY)

def _strip_thinking(text: str) -> str:
    cleaned = re.sub(r"<think>.*?</think>", "", text, flags=re.DOTALL)
    cleaned = re.sub(r"<think>.*$", "", cleaned, flags=re.DOTALL)
    return cleaned.strip()

async def run_vision_prompt(
    system_prompt: str,
    user_text: str,
    b64_image: str,
    max_tokens: int = 600,
) -> str:
    """Send a base64-encoded image to Uni-MuMER / local VLM."""
    response = await client.chat.completions.create(
        model=VLM_MODEL,
        temperature=0.0,
        max_tokens=max_tokens,
        extra_body={
            "keep_alive": KEEP_ALIVE_DURATION,
            "options": {"repeat_penalty": 1.15},
        },
        messages=[
            {"role": "system", "content": system_prompt},
            {
                "role": "user",
                "content": [
                    {
                        "type": "image_url",
                        "image_url": {"url": f"data:image/jpeg;base64,{b64_image}"},
                    },
                    {"type": "text", "text": user_text},
                ],
            },
        ],
    )
    return _strip_thinking(response.choices[0].message.content or "")

async def run_text_prompt(
    system_prompt: str,
    user_text: str,
    temperature: float = 0.1,
    max_tokens: int = 260,
    think: bool = False,
) -> str:
    """Send a text-only prompt via Ollama native /api/chat so think=False applies."""
    import asyncio
    import json
    import urllib.request

    native_url = re.sub(r"/v1/?$", "", OLLAMA_BASE_URL.rstrip("/")) + "/api/chat"
    payload = json.dumps(
        {
            "model": REASONING_MODEL,
            "stream": False,
            "think": think,
            "keep_alive": KEEP_ALIVE_DURATION,
            "options": {
                "temperature": temperature,
                "num_predict": max_tokens,
                "repeat_penalty": 1.15,
            },
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_text},
            ],
        }
    ).encode("utf-8")

    def _post() -> str:
        req = urllib.request.Request(
            native_url,
            data=payload,
            headers={"Content-Type": "application/json"},
        )
        with urllib.request.urlopen(req, timeout=60) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        return (data.get("message") or {}).get("content", "")

    raw = await asyncio.to_thread(_post)
    return _strip_thinking(raw)
