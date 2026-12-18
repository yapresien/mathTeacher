import argparse
import json
import os
from pathlib import Path
from training.scripts.ingest_past_exams import PastExamIngester
from app.services.scope_loader import get_active_scope_pack

def run_unified_pipeline(
    methods_dir: Path,
    specialist_dir: Path,
    output_artifacts_dir: Path,
    pack_id: str = "vce-2023-2027"
):
    print(f"=== Starting Unified VCE Training Pipeline (Methods + Specialist) ===")
    print(f"Pack ID: {pack_id}")
    print(f"Output Artifacts Dir: {output_artifacts_dir}")

    output_artifacts_dir.mkdir(parents=True, exist_ok=True)
    ingester = PastExamIngester(pack_id=pack_id)

    unified_records = []

    # 1. Ingest Methods
    if methods_dir.exists():
        print(f"Ingesting Methods past exams from {methods_dir} ...")
        methods_records = ingester.parse_exam_pdf(methods_dir / "2023MathematicsSD.pdf", subject="methods", tier="Exam 2 (Tech-Active)") if (methods_dir / "2023MathematicsSD.pdf").exists() else []
        for pdf in methods_dir.glob("**/*.pdf"):
            unified_records.extend(ingester.parse_exam_pdf(pdf, subject="methods", tier="Exam 2 (Tech-Active)"))

    # 2. Ingest Specialist
    if specialist_dir.exists():
        print(f"Ingesting Specialist past exams from {specialist_dir} ...")
        for pdf in specialist_dir.glob("**/*.pdf"):
            unified_records.extend(ingester.parse_exam_pdf(pdf, subject="specialist", tier="Exam 2 (Tech-Active)"))

    unified_jsonl_path = output_artifacts_dir / "vce_unified_sft.jsonl"
    with unified_jsonl_path.open("w", encoding="utf-8") as f:
        for rec in unified_records:
            f.write(json.dumps(rec) + "\n")

    print(f"Successfully compiled {len(unified_records)} total records into unified dataset: {unified_jsonl_path}")

    # 3. Register Single Ollama Model Configuration combining both subjects
    pack = get_active_scope_pack(pack_id)
    ollama_config = {
        "pack_id": pack.pack_id,
        "rule_hash": pack.content_hash,
        "board": pack.board,
        "model_name": "vce-math-teacher-unified",
        "base_model": "qwen2.5:7b-instruct",
        "combined_sft_dataset": str(unified_jsonl_path.resolve()),
        "subjects_supported": ["methods", "specialist"],
        "system_prompt": (
            "You are an expert VCE Mathematics teacher and examiner covering both Mathematical Methods and Specialist Mathematics. "
            "Always follow VCAA study design conventions: write natural logarithms as \\log_e(x), "
            "use exact surds and fractions, and provide step-by-step hints, solutions, and formative feedback."
        )
    }

    config_path = output_artifacts_dir / "vce_unified_ollama_model_config.json"
    config_path.write_text(json.dumps(ollama_config, indent=2), encoding="utf-8")
    print(f"Unified Ollama model configuration exported to {config_path}")
    print(f"=== Unified Pipeline Completed Successfully ===")

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Run unified VCE training ingestion for both Methods and Specialist into a single model.")
    parser.add_argument("--methods-dir", type=Path, default=Path("/run/media/master/Backup/Grade 12 VCE/Grade 12 Math/VCE-Math/methods-past-papers"))
    parser.add_argument("--specialist-dir", type=Path, default=Path("/run/media/master/Backup/Grade 12 VCE/Grade 12 Math/VCE-Math/specialist-past-papers"))
    parser.add_argument("--artifacts-dir", type=Path, default=Path("/run/media/master/Backup/mathTeacher/artifacts"))
    parser.add_argument("--pack-id", type=str, default="vce-2023-2027")
    args = parser.parse_args()

    run_unified_pipeline(
        methods_dir=args.methods_dir,
        specialist_dir=args.specialist_dir,
        output_artifacts_dir=args.artifacts_dir,
        pack_id=args.pack_id
    )
