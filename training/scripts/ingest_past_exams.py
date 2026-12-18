import argparse
import json
import re
from pathlib import Path
from typing import Dict, Any, List
from app.services.scope_loader import get_active_scope_pack

class PastExamIngester:
    """Ingests past VCE exam papers and examiner reports into structured JSONL training artifacts."""

    def __init__(self, pack_id: str = "vce-2023-2027"):
        self.pack = get_active_scope_pack(pack_id)

    def parse_exam_pdf(self, pdf_path: Path, subject: str, tier: str) -> List[Dict[str, Any]]:
        try:
            from pypdf import PdfReader
        except ImportError:
            from PyPDF2 import PdfReader

        reader = PdfReader(str(pdf_path))
        extracted_questions = []

        full_text = ""
        for page_idx, page in enumerate(reader.pages):
            text = page.extract_text() or ""
            full_text += f"\n--- PAGE {page_idx + 1} ---\n" + text

        # Simple heuristic parser for question blocks (e.g., "Question 1", "Marks")
        # In production, this can be coupled with LLM or OCR parsing rules.
        chunks = re.split(r'(?=Question\s+\d+|Q\d+)', full_text, flags=re.IGNORECASE)

        for idx, chunk in enumerate(chunks[1:], start=1):
            lines = [l.strip() for l in chunk.split('\n') if l.strip()]
            if not lines:
                continue
            
            prompt = " ".join(lines[:5])  # Approximate question prompt
            
            # Determine topic heuristic based on keywords
            assigned_topic = "differentiation" # default fallback
            chunk_lower = chunk.lower()
            if "integral" in chunk_lower or "anti-derivative" in chunk_lower:
                assigned_topic = "integration"
            elif "probability" in chunk_lower or "binomial" in chunk_lower or "normal" in chunk_lower:
                assigned_topic = "probability_and_statistics"
            elif "complex" in chunk_lower or "matrix" in chunk_lower or "vector" in chunk_lower:
                assigned_topic = "vectors" if "vector" in chunk_lower else "logic_and_proof"

            record = {
                "pack_id": self.pack.pack_id,
                "rule_hash": self.pack.content_hash,
                "board": self.pack.board,
                "subject": subject,
                "topic": assigned_topic,
                "tier": tier,
                "source_file": pdf_path.name,
                "prompt": prompt,
                "solution": "Extracted from past VCE paper review guidelines.",
                "hint": "Review relevant study design key knowledge for this topic.",
                "feedback_criteria": self.pack.notation_rules
            }
            extracted_questions.append(record)

        return extracted_questions

    def ingest_directory(self, root_dir: Path, out_jsonl: Path, subject: str, tier: str):
        out_jsonl.parent.mkdir(parents=True, exist_ok=True)
        all_records = []

        for pdf_file in root_dir.glob("**/*.pdf"):
            print(f"Ingesting past exam: {pdf_file.name} ...")
            records = self.parse_exam_pdf(pdf_file, subject=subject, tier=tier)
            all_records.extend(records)

        with out_jsonl.open("w", encoding="utf-8") as f:
            for rec in all_records:
                f.write(json.dumps(rec) + "\n")

        print(f"Successfully ingested {len(all_records)} items into {out_jsonl}")

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Ingest past VCE exams into training SFT JSONL.")
    parser.add_argument("--dir", type=Path, required=True, help="Directory containing past exam PDFs")
    parser.add_argument("--out", type=Path, default=Path("training/artifacts/past_exams_sft.jsonl"))
    parser.add_argument("--subject", type=str, default="methods")
    parser.add_argument("--tier", type=str, default="Exam 2 (Tech-Active)")
    parser.add_argument("--pack-id", type=str, default="vce-2023-2027")
    args = parser.parse_args()

    ingester = PastExamIngester(pack_id=args.pack_id)
    ingester.ingest_directory(args.dir, args.out, subject=args.subject, tier=args.tier)
