import json
import hashlib
import re
from pathlib import Path
from typing import Dict, Any, Optional
from dataclasses import dataclass, field

@dataclass(frozen=True)
class ScopePack:
    pack_id: str
    board: str
    version: str
    schema_version: int
    extends: Optional[str]
    effective_years: list
    status: str
    precision_mode: str
    exam_tiers: list
    notation_rules: list
    subjects: Dict[str, Any]
    content_hash: str

class ScopeLoader:
    _registry: Dict[str, ScopePack] = {}

    @classmethod
    def get_packs_dir(cls) -> Path:
        return Path("scope_packs")

    @classmethod
    def load_pack(cls, pack_id_or_path: str) -> ScopePack:
        packs_dir = cls.get_packs_dir()
        
        # Determine path
        target_dir = packs_dir / pack_id_or_path.replace("@", "/")
        if not target_dir.exists():
            # Search by pack_id across subdirectories
            found = None
            for p in packs_dir.glob("**/*manifest.json"):
                try:
                    data = json.loads(p.read_text(encoding="utf-8"))
                    if data.get("pack_id") == pack_id_or_path:
                        found = p.parent
                        break
                except Exception:
                    continue
            if found:
                target_dir = found
            else:
                raise FileNotFoundError(f"Scope pack '{pack_id_or_path}' not found under {packs_dir}")

        manifest_path = target_dir / "manifest.json"
        subjects_path = target_dir / "subjects.json"

        if not manifest_path.exists():
            raise FileNotFoundError(f"Manifest missing at {manifest_path}")

        manifest_data = json.loads(manifest_path.read_text(encoding="utf-8"))
        subjects_data = json.loads(subjects_path.read_text(encoding="utf-8")) if subjects_path.exists() else {}

        # Handle inheritance via 'extends'
        if manifest_data.get("extends"):
            parent_pack = cls.load_pack(manifest_data["extends"])
            # Deep merge subjects / override
            merged_subjects = dict(parent_pack.subjects)
            merged_subjects.update(subjects_data)
            subjects_data = merged_subjects

        # Compute deterministic SHA-256 hash of resolved rulebook content
        hasher = hashlib.sha256()
        hasher.update(json.dumps(manifest_data, sort_keys=True).encode("utf-8"))
        hasher.update(json.dumps(subjects_data, sort_keys=True).encode("utf-8"))
        content_hash = hasher.hexdigest()

        # Schema validation checks
        cls._validate_pack(manifest_data, subjects_data)

        pack = ScopePack(
            pack_id=manifest_data["pack_id"],
            board=manifest_data["board"],
            version=manifest_data["version"],
            schema_version=manifest_data.get("schema_version", 1),
            extends=manifest_data.get("extends"),
            effective_years=manifest_data.get("effective_years", []),
            status=manifest_data.get("status", "active"),
            precision_mode=manifest_data.get("precision_mode", "EXACT"),
            exam_tiers=manifest_data.get("exam_tiers", []),
            notation_rules=manifest_data.get("notation_rules", []),
            subjects=subjects_data,
            content_hash=content_hash
        )

        cls._registry[pack.pack_id] = pack
        return pack

    @staticmethod
    def _validate_pack(manifest: dict, subjects: dict):
        required_manifest_keys = ["pack_id", "board", "version", "precision_mode"]
        for k in required_manifest_keys:
            if k not in manifest:
                raise ValueError(f"Missing required manifest key: {k}")

        # Validate regex patterns compile successfully
        for subj_key, subj_val in subjects.items():
            if "topics" in subj_val:
                for topic_key, topic_val in subj_val["topics"].items():
                    for pattern in topic_val.get("forbidden_patterns", []):
                        try:
                            re.compile(pattern)
                        except Exception as e:
                            raise ValueError(f"Invalid regex in {subj_key}.{topic_key}: '{pattern}' -> {e}")

def get_active_scope_pack(pack_id: str = "vce-2023-2027") -> ScopePack:
    return ScopeLoader.load_pack(pack_id)
