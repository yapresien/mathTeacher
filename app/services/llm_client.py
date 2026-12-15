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
    max_tokens: int = 1000,
    think: bool = False,
) -> str:
    """Send a text-only prompt to the configured reasoning model (fast XML by default)."""
    response = await client.chat.completions.create(
        model=REASONING_MODEL,
        temperature=temperature,
        max_tokens=max_tokens,
        extra_body={
            "keep_alive": KEEP_ALIVE_DURATION,
            "think": think,
            "options": {"repeat_penalty": 1.15},
        },
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_text},
        ],
    )
    return _strip_thinking(response.choices[0].message.content or "")
