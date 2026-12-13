from unsloth import FastLanguageModel
from datasets import load_dataset
from trl import SFTConfig, SFTTrainer

MODEL_NAME = "unsloth/Qwen3-8B-unsloth-bnb-4bit"
DATA_FILE = "training/data/train.jsonl"
EXPORT_DIR = "training/models/mathmentor-qwen3-8b"

model, tokenizer = FastLanguageModel.from_pretrained(
    model_name=MODEL_NAME,
    max_seq_length=1536,
    load_in_4bit=True,
)

model = FastLanguageModel.get_peft_model(
    model,
    r=16,
    target_modules=[
        "q_proj",
        "k_proj",
        "v_proj",
        "o_proj",
        "gate_proj",
        "up_proj",
        "down_proj",
    ],
    lora_alpha=16,
    lora_dropout=0.05,
    random_state=42,
)

dataset = load_dataset("json", data_files=DATA_FILE, split="train")

def format_chat(batch):
    return {
        "text": [
            tokenizer.apply_chat_template(
                m, tokenize=False, add_generation_prompt=False
            )
            for m in batch["messages"]
        ]
    }

dataset = dataset.map(
    format_chat, batched=True, remove_columns=dataset.column_names
)

trainer = SFTTrainer(
    model=model,
    processing_class=tokenizer,
    train_dataset=dataset,
    args=SFTConfig(
        dataset_text_field="text",
        max_length=1536,
        per_device_train_batch_size=2,
        gradient_accumulation_steps=4,
        num_train_epochs=2,
        learning_rate=2e-4,
        lr_scheduler_type="cosine",
        warmup_ratio=0.05,
        bf16=True,
        logging_steps=5,
        output_dir="training/outputs",
    ),
)

trainer.train()
model.save_pretrained_gguf(EXPORT_DIR, tokenizer, quantization_method="q4_k_m")
print(f"Exported GGUF + Modelfile to {EXPORT_DIR}")
