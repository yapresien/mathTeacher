from training.topics import TOPIC_MODULES
from training.topics.assessment import (
    TOPIC_ASSESSMENT_RULES,
    VCE_ASSESSMENT_WEIGHTS,
    build_assessment_prompt_block,
    get_assessment_rule,
)

def test_assessment_weights_sum_to_100():
    total = (
        VCE_ASSESSMENT_WEIGHTS["unit3_sac_pct"]
        + VCE_ASSESSMENT_WEIGHTS["unit4_sac_pct"]
        + VCE_ASSESSMENT_WEIGHTS["exam1_pct"]
        + VCE_ASSESSMENT_WEIGHTS["exam2_pct"]
    )
    assert total == 100
    assert VCE_ASSESSMENT_WEIGHTS["cas_restricted_from_year"] == 2027

def test_every_registered_topic_has_assessment_rules():
    assert set(TOPIC_ASSESSMENT_RULES.keys()) == set(TOPIC_MODULES.keys())
    for slug in TOPIC_MODULES:
        rule = get_assessment_rule(slug)
        assert len(rule.required_notation) >= 3
        assert len(rule.deduction_checks) >= 3
        prompt = build_assessment_prompt_block(slug, "EXAM_1")
        assert "Exam 1 tech-free rule" in prompt
