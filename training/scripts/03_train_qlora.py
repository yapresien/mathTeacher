import argparse
import os
from pathlib import Path

os.environ["UNSLOTH_SKIP_TORCHVISION_CHECK"] = "1"

from unsloth import FastLanguageModel
from datasets import load_dataset
from trl import SFTConfig, SFTTrainer


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--topic", required=True)
    parser.add_argument("--base-model", default="unsloth/Qwen3-8B-unsloth-bnb-4bit")
    args = parser.parse_args()

    art_dir = Path("training/artifacts") / args.topic
    data_file = str(art_dir / "train.jsonl")
    ckpt_dir = str(art_dir / "checkpoints")
    export_dir = str(art_dir / "gguf")

    model, tokenizer = FastLanguageModel.from_pretrained(
        model_name=args.base_model,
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

    dataset = load_dataset("json", data_files=data_file, split="train")
    dataset = dataset.map(
        lambda b: {
            "text": [
                tokenizer.apply_chat_template(
                    m, tokenize=False, add_generation_prompt=False
                )
                for m in b["messages"]
            ]
        },
        batched=True,
        remove_columns=dataset.column_names,
    )

    trainer = SFTTrainer(
        model=model,
        processing_class=tokenizer,
        train_dataset=dataset,
        args=SFTConfig(
            dataset_text_field="text",
            max_length=1536,
            packing=False,
            per_device_train_batch_size=2,
            gradient_accumulation_steps=4,
            num_train_epochs=2,
            learning_rate=2e-4,
            lr_scheduler_type="cosine",
            warmup_ratio=0.05,
            bf16=True,
            logging_steps=5,
            output_dir=ckpt_dir,
        ),
    )
    trainer.train()
    model.save_pretrained_gguf(export_dir, tokenizer, quantization_method="q4_k_m")
    print(f"Exported GGUF to {export_dir}")


if __name__ == "__main__":
    main()
