from training.train_vce_lora import build_default_stages, tokenize_completion_only

def test_tokenize_completion_only_masks_prompt_tokens():
    messages = [
        {"role": "system", "content": "SYS"},
        {"role": "user", "content": "USR"},
        {"role": "assistant", "content": "<marks>2</marks>"},
    ]
    sample = tokenize_completion_only(
        messages,
        encode_fn=lambda text: [ord(ch) for ch in text],
        eos_token_id=999,
        max_seq_len=256,
    )
    assert len(sample["input_ids"]) == len(sample["labels"]) == len(sample["attention_mask"])
    assert sample["labels"][0] == -100
    assert sample["labels"][-1] == 999
    assert any(tok != -100 for tok in sample["labels"])

def test_build_default_stages_orders_methods_before_mixed(tmp_path):
    stages = build_default_stages(sft_dir=tmp_path / "sft", adapter_root=tmp_path / "models")
    assert [s.name for s in stages] == ["stage1_methods", "stage2_mixed"]
    assert stages[0].learning_rate > stages[1].learning_rate
