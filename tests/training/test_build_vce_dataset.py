import json
from training.build_vce_dataset import build_staged_datasets, gate_candidate


def test_gate_candidate_normalizes_logs_and_rejects_bad_rows():
    good = gate_candidate(
        {
            "topic": "differentiation",
            "exam_type": "EXAM_1",
            "question_text": r"Differentiate y = \ln(2x).",
            "question_latex": r"y = \ln(2x)",
            "exact_answer_latex": r"\frac{1}{x}",
        }
    )
    assert good is not None
    assert good["track"] == "METHODS"
    assert r"\log_e(2x)" in good["messages"][2]["content"]
    assert "VCAA Assessment Rules:" in good["messages"][0]["content"]

    # Rejects multi-part scaffold
    assert (
        gate_candidate(
            {
                "topic": "differentiation",
                "question_text": "(a) Find f'(x). (b) Hence find f'(1).",
                "question_latex": "f(x) = x^2",
                "exact_answer_latex": "2",
            }
        )
        is None
    )

    # Rejects decimal-only answer in Exam 1
    assert (
        gate_candidate(
            {
                "topic": "probability_and_statistics",
                "exam_type": "EXAM_1",
                "question_text": r"Find \Pr(X > 2).",
                "question_latex": "X ~ N(0, 1)",
                "exact_answer_latex": "0.0228",
            }
        )
        is None
    )

    # Rejects track mismatch when Specialist technique is tagged METHODS
    assert (
        gate_candidate(
            {
                "topic": "differentiation",
                "track": "METHODS",
                "question_text": r"Differentiate y = \arcsin(x).",
                "question_latex": r"y = \arcsin(x)",
                "exact_answer_latex": r"\frac{1}{\sqrt{1 - x^2}}",
            }
        )
        is None
    )


def test_build_staged_datasets_dedups_and_separates_stages(tmp_path):
    rows = [
        {
            "topic": "integration",
            "question_text": "Find an antiderivative of 2x.",
            "question_latex": "2x",
            "exact_answer_latex": "x^2 + c",
        },
        {
            "topic": "integration",
            "question_text": "Find an antiderivative of 2x.",
            "question_latex": "2 x",
            "exact_answer_latex": "x^2 + c",
        },
        {
            "topic": "integration",
            "question_text": r"Evaluate \int x e^{2x}\,dx using integration by parts.",
            "question_latex": r"\int x e^{2x}\,dx",
            "exact_answer_latex": r"\frac{1}{2}xe^{2x} - \frac{1}{4}e^{2x} + c",
        },
    ]
    n1, n2, counts = build_staged_datasets(rows, tmp_path)
    assert n1 == 1
    assert n2 == 2
    assert counts == {"integration:METHODS": 1, "integration:SPECIALIST": 1}

    s1 = [
        json.loads(line)
        for line in (tmp_path / "stage1_methods.jsonl")
        .read_text(encoding="utf-8")
        .splitlines()
    ]
    assert len(s1) == 1
    assert "<track>METHODS</track>" in s1[0]["messages"][1]["content"]
