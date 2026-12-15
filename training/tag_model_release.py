from datetime import datetime, timezone
import json
from pathlib import Path
from typing import Dict

def format_ollama_tag(
    name: str = "mathmentor-vce",
    size: str = "8b",
    revision: str = "r1",
    purpose: str = "gen-val",
) -> str:
    """Build a deterministic <name>:<size>-<revision>-<purpose> Ollama tag."""
    clean = [part.strip().lower().replace("_", "-") for part in (name, size, revision, purpose)]
    if any(not part for part in clean):
        raise ValueError("All tag segments (name, size, revision, purpose) must be non-empty.")
    return f"{clean[0]}:{clean[1]}-{clean[2]}-{clean[3]}"

def write_release_manifest(
    adapter_dir: Path,
    name: str = "mathmentor-vce",
    size: str = "8b",
    revision: str = "r1",
    purpose: str = "gen-val",
    base_model: str = "unsloth/Qwen3-8B-unsloth-bnb-4bit",
) -> Dict[str, str]:
    """Write release metadata alongside a saved LoRA adapter directory."""
    tag = format_ollama_tag(name=name, size=size, revision=revision, purpose=purpose)
    manifest: Dict[str, str] = {
        "model_name": name,
        "size": size,
        "revision": revision,
        "purpose": purpose,
        "ollama_tag": tag,
        "base_model": base_model,
        "adapter_dir": str(adapter_dir),
        "created_utc": datetime.now(timezone.utc).isoformat(),
    }
    adapter_dir.mkdir(parents=True, exist_ok=True)
    (adapter_dir / "release_manifest.json").write_text(
        json.dumps(manifest, indent=2) + "\n",
        encoding="utf-8",
    )
    return manifest

if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Write release_manifest.json for a trained LoRA adapter.")
    parser.add_argument("--adapter-dir", type=Path, required=True)
    parser.add_argument("--name", default="mathmentor-vce")
    parser.add_argument("--size", default="8b")
    parser.add_argument("--revision", default="r1")
    parser.add_argument("--purpose", default="gen-val")
    parser.add_argument("--base-model", default="unsloth/Qwen3-8B-unsloth-bnb-4bit")
    args = parser.parse_args()
    result = write_release_manifest(
        adapter_dir=args.adapter_dir,
        name=args.name,
        size=args.size,
        revision=args.revision,
        purpose=args.purpose,
        base_model=args.base_model,
    )
    print(json.dumps(result, indent=2))
