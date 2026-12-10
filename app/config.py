import os

OLLAMA_BASE_URL = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434/v1")
OLLAMA_API_KEY = "ollama"

# Vision OCR model
VLM_MODEL = os.getenv("VLM_MODEL", "qwen2.5vl:7b")

# Text reasoning model for hints, worked solutions, and VCE question generation
REASONING_MODEL = os.getenv("REASONING_MODEL", "qwen2.5vl:7b")

KEEP_ALIVE_DURATION = "30m"
MAX_IMAGE_DIM = 896
