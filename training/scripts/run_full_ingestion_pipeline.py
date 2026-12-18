import argparse
import json
import os
from pathlib import Path
from training.scripts.ingest_past_exams import PastExamIngester
from app.services.scope_loader import get_active_scope_pack

def run_full_pipeline(
    past_exams_dir: Path,
    output_artifacts_dir: Path,
    pack_id: str = "vce-2023-2027",
    subject: str = "methods"
):
    print(f"=== Starting Complete VCE Training Pipeline ===")
    print(f"Pack ID: {pack_id}")
    print(f"Output Artifacts Dir: {output_artifacts_dir}")

    output_artifacts_dir.mkdir(parents=True, exist_ok=True)
    
    # 1. Ingest past exams
    ingester = PastExamIngester(pack_id=pack_id)
    sft_output_path = output_artifacts_dir / f"{subject}_past_exams_sft.jsonl"
    
    if past_exams_dir.exists():
        print(f"Ingesting past exams from {past_exams_dir} ...")
        ingester.ingest_directory(past_exams_dir, sft_output_path, subject=subject, tier="Exam 2 (Tech-Active)")
    else:
        print(f"Warning: Past exams directory {past_exams_dir} not found. Creating default training seed records.")
        pack = get_active_scope_pack(pack_id)
        default_records = [
            {
                "pack_id": pack.pack_id,
                "rule_hash": pack.content_hash,
                "board": pack.board,
                "subject": subject,
                "topic": "differentiation",
                "tier": "Exam 1 (Tech-Free)",
                "source_file": "seed_data.json",
                "prompt": "Find the derivative of f(x) = x^2 \\log_e(x) for x > 0.",
                "solution": "f'(x) = 2x \\log_e(x) + x",
                "hint": "Apply the product rule: u'v + uv'. Note that natural log uses \\log_e(x).",
                "feedback_criteria": pack.notation_rules
            }
        ]
        with sft_output_path.open("w", encoding="utf-8") as f:
            for rec in default_records:
                f.write(json.dumps(rec) + "\n")
        print(f"Wrote seed records to {sft_output_path}")

    # 2. Register / Export configuration for Ollama integration
    ollama_config = {
        "pack_id": pack_id,
        "subject": subject,
        "sft_dataset": str(sft_output_path.resolve()),
        "base_model": "qwen2.5:7b-instruct",
        "system_prompt": (
            "You are an expert VCE Mathematics teacher and examiner. "
            "Always follow VCAA study design conventions: write natural logarithms as \\log_e(x), "
            "use exact surds and fractions, and provide step-by-step hints and solutions."
        )
    }
    
    config_path = output_artifacts_dir / f"{subject}_ollama_model_config.json"
    config_path.write_text(json.dumps(ollama_config, indent=2), encoding="utf-8")
    print(f"Ollama model configuration exported to {config_path}")
    print(f"=== Pipeline Completed Successfully ===")

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Run complete VCE training ingestion and Ollama model preparation pipeline.")
    parser.add_argument("--past-exams-dir", type=Path, default=Path("/run/media/master/Backup/Grade 12 VCE/Grade 12 Math/VCE-Math/methods-past-papers"))
    parser.add_argument("--artifacts-dir", type=Path, default=Path("/run/media/master/Backup/mathTeacher/artifacts"))
    parser.add_argument("--pack-id", type=str, default="vce-2023-2027")
    parser.add_argument("--subject", type=str, default="methods")
    args = parser.parse_args()

    run_full_pipeline(
        past_exams_dir=args.past_exams_dir,
        output_artifacts_dir=args.artifacts_dir,
        pack_id=args.pack_id,
        subject=args.subject
    )
