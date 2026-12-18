"""Unified QLoRA/LoRA training for the VCE Mathematics SFT dataset.

The script is deliberately device-agnostic and resumable:

* On CUDA/ROCm GPUs it defaults to 4-bit QLoRA (when ``bitsandbytes`` works)
  so a 7B model fits on a single consumer GPU / integrated GPU.
* On CPU it falls back to LoRA with a memory-friendly dtype.
* A complete epoch cycle is run, with an epoch checkpoint and a final adapter
  plus ``training_summary.json`` written to the artifacts directory.

All datasets, caches, checkpoints and metrics stay under the configured
artifacts/cache directories (defaults point at the external backup drive).
"""
from __future__ import annotations

import argparse
import json
import os
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Optional

DEFAULT_ARTIFACTS_DIR = Path("/run/media/master/Backup/mathTeacher/artifacts")
DEFAULT_CACHE_DIR = Path("/run/media/master/Backup/mathTeacher/cache")
DEFAULT_BASE_MODEL = "Qwen/Qwen2.5-7B-Instruct"

DEFAULT_SYSTEM_PROMPT = (
    "You are an expert VCE Mathematics teacher and examiner covering both "
    "Mathematical Methods and Specialist Mathematics. Always follow VCAA study "
    "design conventions: write natural logarithms as \\log_e(x), use exact surds "
    "and fractions, and provide step-by-step hints, worked solutions, and "
    "formative feedback."
)


def _physical_core_count() -> int:
    """Best-effort physical core count on Linux (falls back to logical CPUs)."""
    try:
        cores = set()
        base = Path("/sys/devices/system/cpu")
        for cpu in base.glob("cpu[0-9]*"):
            topo = cpu / "topology"
            if not topo.exists():
                continue
            core_id = (topo / "core_id").read_text().strip()
            pkg_id = (topo / "physical_package_id").read_text().strip()
            cores.add((pkg_id, core_id))
        if cores:
            return len(cores)
    except Exception:
        pass
    return os.cpu_count() or 8


def _configure_threads(cpu_threads: Optional[int] = None) -> int:
    """Configure CPU math libraries for the available physical cores."""
    physical = _physical_core_count()
    threads = int(cpu_threads or physical)
    threads = max(1, min(threads, os.cpu_count() or threads))
    os.environ.setdefault("OMP_NUM_THREADS", str(threads))
    os.environ.setdefault("MKL_NUM_THREADS", str(threads))
    os.environ.setdefault("OPENBLAS_NUM_THREADS", str(threads))
    os.environ.setdefault("VECLIB_MAXIMUM_THREADS", str(threads))
    os.environ.setdefault("NUMEXPR_NUM_THREADS", str(threads))
    os.environ.setdefault("TOKENIZERS_PARALLELISM", "true")
    return threads


def _pick_output_dir(
    artifacts_dir: Path,
    output_name: str,
    resume_from_checkpoint: Optional[str] = None,
) -> tuple[Path, Optional[str]]:
    """Return an output directory and an optional checkpoint to resume from.

    If an incomplete run with a checkpoint already exists, reuse it so a full
    epoch cycle can continue rather than starting over from zero.
    """
    checkpoints_parent = artifacts_dir / "checkpoints"
    checkpoints_parent.mkdir(parents=True, exist_ok=True)

    if resume_from_checkpoint:
        resume_path = Path(resume_from_checkpoint)
        if not resume_path.exists():
            raise FileNotFoundError(f"Checkpoint not found: {resume_path}")
        return resume_path.parent.parent, str(resume_path)

    existing_runs = sorted(
        (
            d
            for d in checkpoints_parent.iterdir()
            if d.is_dir() and d.name.startswith(f"{output_name}_")
        ),
        key=lambda d: d.name,
    )
    if existing_runs:
        latest = existing_runs[-1]
        summary = latest / "training_summary.json"
        completed = False
        if summary.exists():
            try:
                completed = bool(json.loads(summary.read_text()).get("completed"))
            except Exception:
                completed = False
        if not completed:
            checkpoints = sorted(
                (c for c in latest.glob("checkpoint-*") if c.is_dir()),
                key=lambda c: int(c.name.split("-")[-1]),
            )
            if checkpoints:
                return latest, str(checkpoints[-1])

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    return checkpoints_parent / f"{output_name}_{timestamp}", None


def _format_example(example: Dict[str, Any], tokenizer: Any) -> Dict[str, str]:
    """Convert one JSONL record into a chat-formatted training string."""
    pack_id = example.get("pack_id") or "vce-2023-2027"
    rule_hash = example.get("rule_hash") or ""
    subject = example.get("subject") or "methods"
    topic = example.get("topic") or "differentiation"
    tier = example.get("tier") or "Exam 2 (Tech-Active)"
    prompt = (example.get("prompt") or "").strip()
    solution = (example.get("solution") or "").strip()
    hint = (example.get("hint") or "").strip()
    system = (
        f"{DEFAULT_SYSTEM_PROMPT} Scope pack {pack_id}"
        + (f" ({rule_hash[:12]})" if rule_hash else "")
        + "."
    )
    user = (
        f"{subject} | {topic} | {tier}\n\n"
        f"Question:\n{prompt}\n\n"
        "Give a concise hint, a step-by-step worked solution, and marking tips."
    )
    assistant = f"Solution:\n{solution}\n\nHint:\n{hint}"

    messages = [
        {"role": "system", "content": system},
        {"role": "user", "content": user},
        {"role": "assistant", "content": assistant},
    ]
    if getattr(tokenizer, "chat_template", None):
        text = tokenizer.apply_chat_template(
            messages, tokenize=False, add_generation_prompt=False
        )
    else:
        text = (
            f"### System:\n{system}\n\n"
            f"### Question:\n{user}\n\n"
            f"### Assistant:\n{assistant}\n"
        )
    return {"text": text}


def train_unified_model(
    artifacts_dir: Path = DEFAULT_ARTIFACTS_DIR,
    cache_dir: Path = DEFAULT_CACHE_DIR,
    base_model: str = DEFAULT_BASE_MODEL,
    epochs: int = 1,
    batch_size: int = 2,
    output_name: str = "vce_unified_lora_run",
    *,
    max_length: int = 1024,
    gradient_accumulation_steps: int = 4,
    learning_rate: float = 2e-4,
    max_steps: int = -1,
    seed: int = 42,
    device: str = "auto",
    quantization: str = "auto",
    resume_from_checkpoint: Optional[str] = None,
    cpu_dtype: str = "auto",
    local_files_only: bool = False,
    gradient_checkpointing: bool = True,
    packing: bool = False,
    precision: str = "auto",
    optimizer: str = "auto",
) -> Path:
    """Fine-tune the unified VCE model for a complete epoch cycle.

    Returns the directory containing the final adapter, tokenizer, and
    ``training_summary.json``.
    """
    artifacts_dir = Path(artifacts_dir)
    cache_dir = Path(cache_dir)
    artifacts_dir.mkdir(parents=True, exist_ok=True)
    cache_dir.mkdir(parents=True, exist_ok=True)

    thread_count = _configure_threads()
    os.environ["HF_HOME"] = str(cache_dir / "huggingface")
    os.environ["TORCH_HOME"] = str(cache_dir / "torch")

    import torch

    if torch.cuda.is_available():
        torch.cuda.empty_cache()
    if device == "auto":
        selected_device = "cuda" if torch.cuda.is_available() else "cpu"
    elif device.startswith("cuda"):
        if not torch.cuda.is_available():
            raise RuntimeError(
                f"Requested device '{device}' but no CUDA/ROCm device is available."
            )
        selected_device = "cuda"
    elif device == "cpu":
        selected_device = "cpu"
    else:
        raise ValueError(f"Unsupported device '{device}'. Use auto, cpu, or cuda.")

    is_cuda = selected_device == "cuda"
    torch.set_num_threads(thread_count)

    unified_jsonl = artifacts_dir / "vce_unified_sft.jsonl"
    if not unified_jsonl.exists():
        raise FileNotFoundError(
            f"Unified dataset not found at {unified_jsonl}. "
            "Run the ingestion pipeline first."
        )

    output_dir, resume_checkpoint = _pick_output_dir(
        artifacts_dir, output_name, resume_from_checkpoint
    )
    output_dir.mkdir(parents=True, exist_ok=True)

    print("=== Starting Unified VCE Mathematics Training ===")
    print(f"Device: {selected_device}" + (" (CUDA/ROCm)" if is_cuda else " (CPU)"))
    print(f"CPU threads available: {thread_count}")
    print(f"Base model: {base_model}")
    print(f"Training dataset: {unified_jsonl}")
    print(f"Output directory: {output_dir}")
    print(f"Cache directory: {cache_dir}")
    print(f"Epochs: {epochs} | Batch size: {batch_size} | Grad accum: {gradient_accumulation_steps}")
    if resume_checkpoint:
        print(f"Resuming from checkpoint: {resume_checkpoint}")

    try:
        from datasets import load_dataset
        from peft import LoraConfig
        from transformers import (
            AutoModelForCausalLM,
            AutoTokenizer,
            BitsAndBytesConfig,
        )
        from trl import SFTConfig, SFTTrainer
    except ImportError as e:
        raise RuntimeError(
            "Missing required training packages. Install torch, transformers, "
            "datasets, peft, trl and (for GPU QLoRA) accelerate/bitsandbytes."
        ) from e

    dataset = load_dataset(
        "json", data_files=str(unified_jsonl), split="train"
    )
    if len(dataset) == 0:
        raise ValueError(f"Dataset is empty: {unified_jsonl}")
    print(f"Loaded {len(dataset)} training records.")

    tokenizer = AutoTokenizer.from_pretrained(
        base_model,
        cache_dir=str(cache_dir / "huggingface"),
        local_files_only=local_files_only,
        use_fast=True,
    )
    if tokenizer.pad_token is None:
        tokenizer.pad_token = tokenizer.eos_token
    tokenizer.padding_side = "right"

    formatted_dataset = dataset.map(
        lambda row: _format_example(row, tokenizer),
        remove_columns=dataset.column_names,
        desc="Formatting SFT prompt/completion records",
    )
    print(f"Formatted {len(formatted_dataset)} records with tokenizer chat template.")

    # Device and precision selection
    bnb_available = False
    if is_cuda:
        try:
            import bitsandbytes  # noqa: F401

            bnb_available = True
        except Exception as exc:  # pragma: no cover - environment dependent
            print(f"bitsandbytes unavailable ({exc}); falling back to non-quantized LoRA.")

    if quantization == "auto":
        use_4bit = bool(is_cuda and bnb_available)
    elif quantization == "4bit":
        if not is_cuda or not bnb_available:
            raise RuntimeError(
                "4-bit quantization requires a CUDA/ROCm device with bitsandbytes."
            )
        use_4bit = True
    elif quantization == "none":
        use_4bit = False
    else:
        raise ValueError("quantization must be one of: auto, 4bit, none")

    model_kwargs: Dict[str, Any] = {
        "cache_dir": str(cache_dir / "huggingface"),
        "local_files_only": local_files_only,
        "trust_remote_code": False,
    }
    use_bf16 = False
    use_fp16 = False

    if precision == "auto":
        preferred_precision = "bf16" if getattr(torch.cuda, "is_bf16_supported", lambda: False)() else "fp16"
    elif precision in {"bf16", "fp16", "fp32"}:
        preferred_precision = precision
    else:
        raise ValueError("precision must be one of: auto, bf16, fp16, fp32")

    if use_4bit:
        compute_dtype = {
            "bf16": torch.bfloat16,
            "fp16": torch.float16,
            "fp32": torch.float32,
        }[preferred_precision]
        quantization_config = BitsAndBytesConfig(
            load_in_4bit=True,
            bnb_4bit_quant_type="nf4",
            bnb_4bit_use_double_quant=True,
            bnb_4bit_compute_dtype=compute_dtype,
        )
        model_kwargs.update(
            {
                "quantization_config": quantization_config,
                "device_map": {"": torch.cuda.current_device()},
                "torch_dtype": compute_dtype,
            }
        )
        use_bf16 = compute_dtype == torch.bfloat16
        use_fp16 = compute_dtype == torch.float16
    elif is_cuda:
        if preferred_precision == "bf16":
            dtype = torch.bfloat16
            use_bf16 = True
        elif preferred_precision == "fp16":
            dtype = torch.float16
            use_fp16 = True
        else:
            dtype = torch.float32
        model_kwargs.update(
            {
                "torch_dtype": dtype,
                "device_map": {"": torch.cuda.current_device()},
            }
        )
    else:
        if cpu_dtype == "auto":
            dtype = torch.bfloat16
        elif cpu_dtype == "float32":
            dtype = torch.float32
        elif cpu_dtype == "bfloat16":
            dtype = torch.bfloat16
        elif cpu_dtype == "float16":
            dtype = torch.float16
        else:
            raise ValueError(
                "cpu_dtype must be one of: auto, float32, bfloat16, float16"
            )
        model_kwargs.update({"torch_dtype": dtype, "device_map": {"": "cpu"}})

    print(
        "Loading model with "
        + ("4-bit QLoRA" if use_4bit else "non-quantized LoRA")
        + f" ({'bf16' if use_bf16 else 'fp16' if use_fp16 else str(model_kwargs.get('torch_dtype'))})."
    )
    try:
        model = AutoModelForCausalLM.from_pretrained(base_model, **model_kwargs)
    except OSError:
        if local_files_only:
            raise
        print("Online model load failed; retrying from local Hugging Face cache ...")
        model_kwargs["local_files_only"] = True
        model = AutoModelForCausalLM.from_pretrained(base_model, **model_kwargs)
    model.config.use_cache = False

    lora_config = LoraConfig(
        r=16,
        lora_alpha=32,
        target_modules=[
            "q_proj",
            "k_proj",
            "v_proj",
            "o_proj",
            "gate_proj",
            "up_proj",
            "down_proj",
        ],
        lora_dropout=0.05,
        bias="none",
        task_type="CAUSAL_LM",
    )

    if optimizer == "auto":
        optim_name = "paged_adamw_8bit" if use_4bit else "adamw_torch"
    else:
        optim_name = optimizer

    training_args = SFTConfig(
        output_dir=str(output_dir),
        per_device_train_batch_size=max(1, int(batch_size)),
        gradient_accumulation_steps=max(1, int(gradient_accumulation_steps)),
        learning_rate=learning_rate,
        logging_steps=10,
        logging_first_step=True,
        num_train_epochs=epochs,
        max_steps=int(max_steps),
        save_strategy="epoch",
        save_total_limit=2,
        save_safetensors=True,
        bf16=use_bf16,
        fp16=use_fp16,
        optim=optim_name,
        report_to="none",
        max_length=max_length,
        dataset_text_field="text",
        packing=packing,
        gradient_checkpointing=bool(gradient_checkpointing and is_cuda),
        gradient_checkpointing_kwargs={"use_reentrant": False} if (gradient_checkpointing and is_cuda) else None,
        dataloader_num_workers=0,
        seed=seed,
        data_seed=seed,
        lr_scheduler_type="cosine",
        warmup_ratio=0.03,
        disable_tqdm=False,
    )

    trainer = SFTTrainer(
        model=model,
        train_dataset=formatted_dataset,
        peft_config=lora_config,
        processing_class=tokenizer,
        args=training_args,
    )

    started_at = time.time()
    print("Beginning training loop (complete epoch cycle, with checkpoint resume support)...")
    train_result = trainer.train(resume_from_checkpoint=resume_checkpoint)

    metrics = dict(train_result.metrics or {})
    metrics["epochs_completed"] = float(trainer.state.epoch or epochs)
    metrics["global_step"] = int(trainer.state.global_step)
    metrics["num_train_records"] = len(formatted_dataset)
    metrics["device"] = selected_device
    metrics["quantization"] = "4bit" if use_4bit else "none"
    metrics["runtime_seconds"] = round(time.time() - started_at, 2)

    print(f"Saving final fine-tuned adapter to {output_dir}")
    trainer.save_model(str(output_dir))
    tokenizer.save_pretrained(str(output_dir))
    trainer.log_metrics("train", metrics)
    trainer.save_metrics("train", metrics)
    trainer.save_state()

    summary = {
        "completed": True,
        "status": "completed",
        "base_model": base_model,
        "dataset": str(unified_jsonl.resolve()),
        "output_dir": str(output_dir.resolve()),
        "device": selected_device,
        "quantization": "4bit" if use_4bit else "none",
        "epochs_requested": epochs,
        "epochs_completed": metrics["epochs_completed"],
        "batch_size": batch_size,
        "gradient_accumulation_steps": gradient_accumulation_steps,
        "learning_rate": learning_rate,
        "max_length": max_length,
        "seed": seed,
        "num_train_records": len(formatted_dataset),
        "global_step": metrics["global_step"],
        "train_runtime_seconds": metrics.get("train_runtime"),
        "train_loss": metrics.get("train_loss"),
        "completed_at": datetime.now().isoformat(timespec="seconds"),
    }
    (output_dir / "training_summary.json").write_text(
        json.dumps(summary, indent=2), encoding="utf-8"
    )
    print("=== Training Completed Successfully ===")
    print(json.dumps(summary, indent=2))
    return output_dir


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Run QLoRA/LoRA fine-tuning for the unified VCE model with resume support."
    )
    parser.add_argument("--artifacts-dir", type=Path, default=DEFAULT_ARTIFACTS_DIR)
    parser.add_argument("--cache-dir", type=Path, default=DEFAULT_CACHE_DIR)
    parser.add_argument("--base-model", type=str, default=DEFAULT_BASE_MODEL)
    parser.add_argument("--epochs", type=int, default=1)
    parser.add_argument("--batch-size", type=int, default=2)
    parser.add_argument("--gradient-accumulation-steps", type=int, default=4)
    parser.add_argument("--learning-rate", type=float, default=2e-4)
    parser.add_argument("--max-length", type=int, default=1024)
    parser.add_argument("--max-steps", type=int, default=-1)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--device", choices=["auto", "cpu", "cuda"], default="auto")
    parser.add_argument(
        "--quantization", choices=["auto", "4bit", "none"], default="auto"
    )
    parser.add_argument(
        "--cpu-dtype",
        choices=["auto", "float32", "bfloat16", "float16"],
        default="auto",
    )
    parser.add_argument("--resume-from-checkpoint", type=str, default=None)
    parser.add_argument("--local-files-only", action="store_true")
    parser.add_argument(
        "--precision", choices=["auto", "bf16", "fp16", "fp32"], default="auto"
    )
    parser.add_argument(
        "--optimizer",
        type=str,
        default="auto",
        help="Transformers optimizer name (default auto: paged_adamw_8bit for QLoRA, adamw_torch otherwise).",
    )
    parser.add_argument("--packing", action="store_true")
    parser.add_argument(
        "--no-gradient-checkpointing",
        action="store_true",
        help="Disable gradient checkpointing on GPU (faster, uses more VRAM).",
    )
    parser.add_argument("--output-name", type=str, default="vce_unified_lora")
    args = parser.parse_args()

    train_unified_model(
        artifacts_dir=args.artifacts_dir,
        cache_dir=args.cache_dir,
        base_model=args.base_model,
        epochs=args.epochs,
        batch_size=args.batch_size,
        output_name=args.output_name,
        max_length=args.max_length,
        gradient_accumulation_steps=args.gradient_accumulation_steps,
        learning_rate=args.learning_rate,
        max_steps=args.max_steps,
        seed=args.seed,
        device=args.device,
        quantization=args.quantization,
        resume_from_checkpoint=args.resume_from_checkpoint,
        cpu_dtype=args.cpu_dtype,
        local_files_only=args.local_files_only,
        gradient_checkpointing=not args.no_gradient_checkpointing,
        packing=args.packing,
        precision=args.precision,
        optimizer=args.optimizer,
    )
