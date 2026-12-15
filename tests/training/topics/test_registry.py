from training.topics import (
    TOPIC_MODULES,
    classify_question,
    get_topic_module,
    list_topics,
)


def test_registry_lists_all_seven_vce_topics():
    topics = list_topics()
    slugs = [t["slug"] for t in topics]
    assert slugs == [
        "functions_and_graphs",
        "exponentials_logs_and_trig",
        "differentiation",
        "integration",
        "probability_and_statistics",
        "logic_and_proof",
        "vectors",
    ]
    assert len(TOPIC_MODULES) == 7


def test_registry_resolves_slugs_labels_and_keywords():
    assert get_topic_module("functions_and_graphs").TOPIC_SLUG == "functions_and_graphs"
    assert get_topic_module("Functions & Graphs").TOPIC_SLUG == "functions_and_graphs"
    assert get_topic_module("probability").TOPIC_SLUG == "probability_and_statistics"
    assert get_topic_module("exponentials").TOPIC_SLUG == "exponentials_logs_and_trig"
    assert get_topic_module("integration").TOPIC_SLUG == "integration"
    assert get_topic_module("induction").TOPIC_SLUG == "logic_and_proof"
    assert get_topic_module("cross product").TOPIC_SLUG == "vectors"


def test_classify_question_delegates_to_topic_module():
    cls = classify_question("integration", "Evaluate \\int x e^{2x}\\,dx.", "\\int x e^{2x}\\,dx")
    assert cls.topic == "Integration"
    assert cls.track == "SPECIALIST"
    assert "integration_by_parts" in cls.promoted_reasons


def test_specialist_routine_drill_is_not_floored_at_three_marks():
    cls = classify_question(
        "exponentials_logs_and_trig",
        "Evaluate \\arctan(1).",
        "\\arctan(1)",
        "\\frac{\\pi}{4}",
    )
    assert cls.track == "SPECIALIST"
    assert cls.marks == 2
