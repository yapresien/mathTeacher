#!/usr/bin/env bash
set -euo pipefail

TOPIC="${1:-differentiation}"
MODEL_TAG="${MODEL_TAG:-mathmentor-${TOPIC}:8b}"
SKIP_INGEST="${SKIP_INGEST:-0}"
ART_DIR="training/artifacts/${TOPIC}"
EXPORT_DIR="${ART_DIR}/gguf"
GGUF_DIR="${EXPORT_DIR}_gguf"

export UNSLOTH_SKIP_TORCHVISION_CHECK=1

if [[ "$SKIP_INGEST" != "1" ]]; then
  echo "==> [1/4] Ingesting mixed inputs from training/inputs/${TOPIC}/"
  python3 training/scripts/01_ingest.py --topic "$TOPIC"
else
  echo "==> [1/4] Skipping ingestion"
fi

echo "==> [2/4] Classifying METHODS vs SPECIALIST & balancing marks"
python3 training/scripts/02_prepare.py --topic "$TOPIC"

ROW_COUNT=$(wc -l < "${ART_DIR}/train.jsonl" | tr -d ' ')
if [[ "$ROW_COUNT" -eq 0 ]]; then
  echo "Error: ${ART_DIR}/train.jsonl is empty." >&2
  exit 1
fi

echo "==> [3/4] Stopping running Ollama models & training QLoRA (${ROW_COUNT} rows)"
ollama stop qwen2.5vl:7b 2>/dev/null || true
ollama stop qwen3:14b 2>/dev/null || true
ollama stop "$MODEL_TAG" 2>/dev/null || true
python3 training/scripts/03_train_qlora.py --topic "$TOPIC"

MODELFILE=""
if [[ -f "${GGUF_DIR}/Modelfile" ]]; then
  MODELFILE="${GGUF_DIR}/Modelfile"
elif [[ -f "${EXPORT_DIR}/Modelfile" ]]; then
  MODELFILE="${EXPORT_DIR}/Modelfile"
else
  echo "Error: Modelfile not found under ${EXPORT_DIR} or ${GGUF_DIR}." >&2
  exit 1
fi

echo "==> [4/4] Registering ${MODEL_TAG} in Ollama & cleaning 16-bit merge"
ollama create "$MODEL_TAG" -f "$MODELFILE"
rm -rf "$EXPORT_DIR"
echo "Done! Model ready: ${MODEL_TAG}"
