#!/usr/bin/env bash
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "${REPO_ROOT}"

PYTHON_BIN="${PYTHON_BIN:-/home/master/.pyenv/versions/3.12.0/bin/python3}"
PYTEST_BIN="${PYTEST_BIN:-/home/master/.pyenv/versions/3.12.0/bin/pytest}"
BASE_MODEL="${BASE_MODEL:-unsloth/Qwen3-8B-unsloth-bnb-4bit}"
MODEL_NAME="${MODEL_NAME:-mathmentor-vce}"
MODEL_SIZE="${MODEL_SIZE:-8b}"
REVISION="${1:-r2}"
DRY_RUN="${DRY_RUN:-0}"
if [[ "${2:-}" == "--dry-run" || "${1:-}" == "--dry-run" ]]; then
  DRY_RUN=1
  [[ "${REVISION}" == "--dry-run" ]] && REVISION="r2"
fi

SFT_DIR="${SFT_DIR:-data/sft}"
ADAPTER_ROOT="${ADAPTER_ROOT:-models/${MODEL_NAME}-${MODEL_SIZE}-${REVISION}}"
EXPORT_PREFIX="${ADAPTER_ROOT}/export_${REVISION}_gen_val"
EXPORT_GGUF_DIR="${EXPORT_PREFIX}_gguf"
TAG_STAGE1="${MODEL_NAME}:${MODEL_SIZE}-${REVISION}-methods"
TAG_STAGE2="${MODEL_NAME}:${MODEL_SIZE}-${REVISION}-gen-val"

echo "[1/6] Generating SymPy-exact Methods + Specialist SFT datasets..."
"${PYTHON_BIN}" -m training.generate_specialist_sft

echo "[2/6] Compiling modules and running offline test suite..."
"${PYTHON_BIN}" -m py_compile \
  app/config.py \
  app/services/llm_client.py \
  training/*.py \
  training/topics/*.py \
  tests/training/*.py \
  tests/training/topics/*.py
"${PYTEST_BIN}" -m "not live" -q

if [[ "${DRY_RUN}" == "1" ]]; then
  echo "[DRY-RUN] Verified datasets, compilation, and offline tests for ${TAG_STAGE2}."
  exit 0
fi

echo "[3/6] Unloading warm Ollama models to free unified RAM..."
if command -v ollama >/dev/null 2>&1; then
  ollama ps | awk 'NR>1 {print $1}' | xargs -r -I{} ollama stop {} || true
fi

echo "[4/6] Running Stage 1 (Methods) -> Stage 2 (Mixed) LoRA training..."
HF_HUB_OFFLINE=1 "${PYTHON_BIN}" -m training.train_vce_lora \
  --base-model "${BASE_MODEL}" \
  --sft-dir "${SFT_DIR}" \
  --out "${ADAPTER_ROOT}"
rm -rf "${ADAPTER_ROOT}"/*/checkpoint-*

echo "[5/6] Writing release manifests (${TAG_STAGE1}, ${TAG_STAGE2})..."
"${PYTHON_BIN}" -m training.tag_model_release \
  --adapter-dir "${ADAPTER_ROOT}/stage1_methods" \
  --name "${MODEL_NAME}" \
  --size "${MODEL_SIZE}" \
  --revision "${REVISION}" \
  --purpose methods
"${PYTHON_BIN}" -m training.tag_model_release \
  --adapter-dir "${ADAPTER_ROOT}/stage2_mixed" \
  --name "${MODEL_NAME}" \
  --size "${MODEL_SIZE}" \
  --revision "${REVISION}" \
  --purpose gen-val

echo "[6/6] Exporting Q4_K_M GGUF and registering ${TAG_STAGE2} in Ollama..."
UNSLOTH_DISK_PREFLIGHT=0 "${PYTHON_BIN}" training/scripts/04_export_gguf.py \
  --ckpt "${ADAPTER_ROOT}/stage2_mixed" \
  --export-dir "${EXPORT_PREFIX}"

"${PYTHON_BIN}" - "${EXPORT_GGUF_DIR}" <<'PY'
from pathlib import Path
import sys

gguf_dir = Path(sys.argv[1])
gguf_path = (gguf_dir / "Qwen3-8B.Q4_K_M.gguf").resolve()
assert gguf_path.exists(), f"Missing {gguf_path}"

(gguf_dir / "Modelfile").write_text(
    f"FROM {gguf_path}\n"
    "PARAMETER temperature 0.6\n"
    "PARAMETER top_p 0.95\n"
    'PARAMETER stop "<|system|>"\n'
    'PARAMETER stop "<|user|>"\n'
    'TEMPLATE """<|system|>\n{{ .System }}\n<|user|>\n{{ .Prompt }}\n<|assistant|>\n"""\n',
    encoding="utf-8",
)
PY

ollama create "${TAG_STAGE2}" -f "${EXPORT_GGUF_DIR}/Modelfile"
rm -rf "${EXPORT_PREFIX}" "${EXPORT_GGUF_DIR}"
ollama list
df -h .
echo "[DONE] Registered ${TAG_STAGE2}."
