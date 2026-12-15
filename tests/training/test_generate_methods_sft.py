import json
from training.generate_methods_sft import generate_clean_methods_sft

def test_generate_clean_methods_sft_covers_all_five_topics(tmp_path):
    report = generate_clean_methods_sft(out_dir=tmp_path, per_topic=6, seed=7)
    assert len(report["gated"]) == 5
    lines = (tmp_path / "stage1_methods.jsonl").read_text(encoding="utf-8").splitlines()
    assert len(lines) == report["stage1_methods"]
    sample = json.loads(lines[0])["messages"][2]["content"]
    assert "<marks>" in sample and "<answer>" in sample
    assert "Exercise" not in sample and "Solution" not in sample
