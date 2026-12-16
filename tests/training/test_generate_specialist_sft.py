import json
from training.generate_specialist_sft import generate_mixed_vce_sft

def test_generate_mixed_vce_sft_produces_both_tracks_across_all_topics(tmp_path):
    report = generate_mixed_vce_sft(out_dir=tmp_path, per_topic_track=4, seed=11)
    assert len(report["gated"]) == 12
    assert "logic_and_proof:SPECIALIST" in report["gated"]
    assert "vectors:SPECIALIST" in report["gated"]
    assert report["stage2_mixed"] > report["stage1_methods"]

    stage2_lines = (tmp_path / "stage2_mixed.jsonl").read_text(encoding="utf-8").splitlines()
    tracks = {
        "<track>SPECIALIST</track>" in json.loads(line)["messages"][1]["content"]
        for line in stage2_lines
    }
    assert tracks == {True, False}
