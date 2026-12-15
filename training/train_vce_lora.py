from dataclasses import dataclass
import json
from pathlib import Path
from typing import Callable, Dict, List, Sequence

@dataclass(frozen=True)
class LoraStageConfig:
    name: str
    data_path: Path
    output_dir: Path
    epochs: int
    learning_rate: float
    batch_size: int = 2
    grad_accum: int = 8
    max_seq_len: int = 768

def load_jsonl_messages(path: Path) -> List[List[Dict[str, str]]]:
    rows: List[List[Dict[str, str]]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        payload = json.loads(line)
        messages = payload.get("messages") or []
        if len(messages) == 3:
            rows.append(messages)
    return rows

def format_chat_parts(messages: Sequence[Dict[str, str]]) -> Dict[str, str]:
    """Split a 3-turn conversation into masked prompt text and target completion."""
    sys_txt = messages[0]["content"].strip()
    usr_txt = messages[1]["content"].strip()
    ans_txt = messages[2]["content"].strip()
    prompt = f"<|system|>\n{sys_txt}\n<|user|>\n{usr_txt}\n<|assistant|>\n"
    completion = f"{ans_txt}\n"
    return {"prompt": prompt, "completion": completion}

def tokenize_completion_only(
    messages: Sequence[Dict[str, str]],
    encode_fn: Callable[[str], List[int]],
    eos_token_id: int,
    max_seq_len: int = 768,
) -> Dict[str, List[int]]:
    """Build input_ids, attention_mask, and labels with prompt tokens masked (-100)."""
    parts = format_chat_parts(messages)
    prompt_ids = encode_fn(parts["prompt"])
    completion_ids = encode_fn(parts["completion"]) + [eos_token_id]

    input_ids = (prompt_ids + completion_ids)[:max_seq_len]
    masked_len = min(len(prompt_ids), len(input_ids))
    labels = ([-100] * masked_len) + input_ids[masked_len:]
    attention_mask = [1] * len(input_ids)
    return {
        "input_ids": input_ids,
        "attention_mask": attention_mask,
        "labels": labels,
    }

def build_default_stages(
    sft_dir: Path = Path("data/sft"),
    adapter_root: Path = Path("models/mathmentor-vce-8b"),
) -> List[LoraStageConfig]:
    return [
        LoraStageConfig(
            name="stage1_methods",
            data_path=sft_dir / "stage1_methods.jsonl",
            output_dir=adapter_root / "stage1_methods",
            epochs=3,
            learning_rate=1.5e-4,
        ),
        LoraStageConfig(
            name="stage2_mixed",
            data_path=sft_dir / "stage2_mixed.jsonl",
            output_dir=adapter_root / "stage2_mixed",
            epochs=2,
            learning_rate=8e-5,
        ),
    ]

def train_two_stage_lora(
    base_model: str,
    sft_dir: Path = Path("data/sft"),
    adapter_root: Path = Path("models/mathmentor-vce-8b"),
    lora_r: int = 16,
    lora_alpha: int = 32,
    stage2_only: bool = False,
) -> None:
    """Run Stage 1 (METHODS) followed by Stage 2 (METHODS + SPECIALIST) LoRA SFT."""
    import torch
    from peft import LoraConfig, PeftModel, get_peft_model
    from transformers import (
        AutoModelForCausalLM,
        AutoTokenizer,
        DataCollatorForSeq2Seq,
        Trainer,
        TrainingArguments,
    )

    tokenizer = AutoTokenizer.from_pretrained(base_model, local_files_only=True)
    if tokenizer.pad_token is None:
        tokenizer.pad_token = tokenizer.eos_token

    dtype = torch.bfloat16 if torch.cuda.is_available() else torch.float32
    model = AutoModelForCausalLM.from_pretrained(
        base_model,
        torch_dtype=dtype,
        device_map="auto",
        local_files_only=True,
    )
    model.config.use_cache = False
    stages = build_default_stages(sft_dir=sft_dir, adapter_root=adapter_root)
    if stage2_only:
        stage1_dir = stages[0].output_dir
        model = PeftModel.from_pretrained(model, str(stage1_dir), is_trainable=True)
        stages = [stages[1]]
    else:
        model = get_peft_model(
            model,
            LoraConfig(
                r=lora_r,
                lora_alpha=lora_alpha,
                lora_dropout=0.05,
                bias="none",
                task_type="CAUSAL_LM",
                target_modules=["q_proj", "k_proj", "v_proj", "o_proj"],
            ),
        )

    encode_fn = lambda s: tokenizer.encode(s, add_special_tokens=False)
    collator = DataCollatorForSeq2Seq(tokenizer=tokenizer, pad_to_multiple_of=8)

    for stage in stages:
        raw_rows = load_jsonl_messages(stage.data_path)
        dataset = [
            tokenize_completion_only(
                msgs,
                encode_fn=encode_fn,
                eos_token_id=int(tokenizer.eos_token_id),
                max_seq_len=stage.max_seq_len,
            )
            for msgs in raw_rows
        ]
        stage.output_dir.mkdir(parents=True, exist_ok=True)
        trainer = Trainer(
            model=model,
            args=TrainingArguments(
                output_dir=str(stage.output_dir),
                num_train_epochs=stage.epochs,
                per_device_train_batch_size=stage.batch_size,
                gradient_accumulation_steps=stage.grad_accum,
                learning_rate=stage.learning_rate,
                lr_scheduler_type="cosine",
                warmup_ratio=0.05,
                logging_steps=10,
                save_strategy="epoch",
                save_total_limit=1,
                bf16=torch.cuda.is_available(),
                report_to=[],
            ),
            train_dataset=dataset,
            data_collator=collator,
        )
        trainer.train()
        model.save_pretrained(str(stage.output_dir))
        tokenizer.save_pretrained(str(stage.output_dir))

if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(
        description="Two-stage VCE LoRA trainer (Stage 1 Methods -> Stage 2 Mixed)."
    )
    parser.add_argument("--base-model", type=str, required=True)
    parser.add_argument("--sft-dir", type=Path, default=Path("data/sft"))
    parser.add_argument(
        "--out",
        type=Path,
        default=Path("models/mathmentor-vce-8b"),
    )
    parser.add_argument("--lora-r", type=int, default=16)
    parser.add_argument("--lora-alpha", type=int, default=32)
    parser.add_argument("--stage2-only", action="store_true")
    args = parser.parse_args()
    train_two_stage_lora(
        base_model=args.base_model,
        sft_dir=args.sft_dir,
        adapter_root=args.out,
        lora_r=args.lora_r,
        lora_alpha=args.lora_alpha,
        stage2_only=args.stage2_only,
    )
