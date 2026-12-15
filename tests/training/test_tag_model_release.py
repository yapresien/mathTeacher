import json
import pytest
from training.tag_model_release import format_ollama_tag, write_release_manifest


def test_format_ollama_tag_normalizes_segments():
    assert (
        format_ollama_tag(
            name="MathMentor_VCE",
            size="8B",
            revision="R2",
            purpose="gen_val",
        )
        == "mathmentor-vce:8b-r2-gen-val"
    )


@pytest.mark.parametrize("field", ["name", "size", "revision", "purpose"])
def test_format_ollama_tag_rejects_empty_segment(field):
    kwargs = {"name": "mathmentor-vce", "size": "8b", "revision": "r1", "purpose": "gen-val"}
    kwargs[field] = "   "
    with pytest.raises(ValueError):
        format_ollama_tag(**kwargs)


def test_write_release_manifest_writes_expected_metadata(tmp_path):
    adapter_dir = tmp_path / "stage2_mixed"
    manifest = write_release_manifest(
        adapter_dir=adapter_dir,
        name="mathmentor-vce",
        size="8b",
        revision="r1",
        purpose="gen-val",
    )
    manifest_path = adapter_dir / "release_manifest.json"
    assert manifest_path.exists()

    saved = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert saved == manifest
    assert saved["ollama_tag"] == "mathmentor-vce:8b-r1-gen-val"
    assert saved["adapter_dir"] == str(adapter_dir)
    assert saved["created_utc"]
