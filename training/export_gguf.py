from unsloth import FastLanguageModel

CKPT_DIR = "training/outputs/checkpoint-56"
EXPORT_DIR = "training/models/mathmentor-qwen3-8b"

model, tokenizer = FastLanguageModel.from_pretrained(
    model_name=CKPT_DIR,
    max_seq_length=1536,
    load_in_4bit=True,
)

model.save_pretrained_gguf(
    EXPORT_DIR,
    tokenizer,
    quantization_method="q4_k_m",
)
print("Saved GGUF to:", EXPORT_DIR)
