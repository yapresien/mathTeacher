import os

OLLAMA_BASE_URL = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434/v1")
OLLAMA_API_KEY = "ollama"

# Dedicated HMER Vision Model (2.8 GB VRAM, 100% GPU)
# VLM_MODEL = os.getenv(
#     "VLM_MODEL",
#     "hf.co/mradermacher/Uni-MuMER-Qwen2.5-VL-3B-GGUF:Q4_K_M",
# )

# # Dedicated 14B Reasoning Model for VCE/AP Grading, Hints & Question Generation
# REASONING_MODEL = os.getenv("REASONING_MODEL", "hf.co/mradermacher/Uni-MuMER-Qwen2.5-VL-3B-GGUF:Q4_K_M")

# Vision OCR model
VLM_MODEL = os.getenv("VLM_MODEL", "qwen2.5vl:7b")

# Text reasoning model for hints, worked solutions, and VCE question generation
REASONING_MODEL = os.getenv("REASONING_MODEL", "mathmentor-vce:8b-r1-gen-val")
KEEP_ALIVE_DURATION = "30m"
MAX_IMAGE_DIM = 896
