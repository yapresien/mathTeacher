import pytest
from training.topics import logic_and_proof as lp_topic


@pytest.mark.parametrize(
    "topic_str",
    ["logic_and_proof", "Logic & Proof", "mathematical induction", "contrapositive", "pseudocode"],
)
def test_topic_filter_matches_full_words(topic_str):
    assert lp_topic.TOPIC_FILTER_RE.search(topic_str) is not None


@pytest.mark.parametrize(
    "text,expected_reason",
    [
        ("Prove by mathematical induction that 1 + 2 + ... + n = n(n+1)/2 for n >= 1.", "mathematical_induction"),
        ("Prove by contradiction that \\sqrt{2} is irrational.", "contradiction_or_contrapositive"),
        ("Prove that if n^2 is divisible by 3 then n is divisible by 3.", "direct_or_divisibility_proof"),
    ],
)
def test_specialist_proof_classifications(text, expected_reason):
    cls = lp_topic.classify(text, text)
    assert cls.track == "SPECIALIST"
    assert expected_reason in cls.promoted_reasons
