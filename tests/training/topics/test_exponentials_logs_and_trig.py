import pytest
from training.topics import exponentials_logs_and_trig as elt_topic

@pytest.mark.parametrize(
    "topic_str",
    ["exponentials_logs_and_trig", "Exponentials, Logs & Trig", "exponentials", "logarithms", "trigonometry"],
)
def test_topic_filter_matches_full_words(topic_str):
    assert elt_topic.TOPIC_FILTER_RE.search(topic_str) is not None

@pytest.mark.parametrize(
    "text,latex,ans",
    [
        ("Solve 2e^{3x} = 10 for x.", "2e^{3x} = 10", "\\frac{1}{3}\\log_e(5)"),
        ("Solve \\log_e(2x - 1) = 3.", "\\log_e(2x - 1) = 3", "\\frac{e^3 + 1}{2}"),
        ("Find the period and amplitude of y = 4\\sin(2x).", "y = 4\\sin(2x)", "\\pi, 4"),
        ("Solve 2\\cos(x) = 1 for 0 \\le x \\le 2\\pi.", "2\\cos(x) = 1", "\\frac{\\pi}{3}, \\frac{5\\pi}{3}"),
    ],
)
def test_gold_methods_cases(text, latex, ans):
    cls = elt_topic.classify(text, latex, ans)
    assert cls.track == "METHODS", f"Expected METHODS, got {cls.track} ({cls.promoted_reasons})"
    assert cls.promoted_reasons == []

@pytest.mark.parametrize(
    "text,latex,ans,expected_reason",
    [
        ("Evaluate \\arcsin\\left(-\\frac{\\sqrt{3}}{2}\\right).", "\\arcsin\\left(-\\frac{\\sqrt{3}}{2}\\right)", "-\\frac{\\pi}{3}", "inverse_circular_trig"),
        ("Solve \\sec(x) = 2 for 0 \\le x \\le 2\\pi.", "\\sec(x) = 2", "\\frac{\\pi}{3}, \\frac{5\\pi}{3}", "reciprocal_trig"),
        ("Solve \\cos(2x) = \\cos(x) for 0 \\le x \\le \\pi.", "\\cos(2x) = \\cos(x)", "0, \\frac{2\\pi}{3}", "compound_or_double_angle"),
        ("Express \\sqrt{3}\\cos(x) + \\sin(x) in the form R\\cos(x - \\alpha).", "\\sqrt{3}\\cos(x) + \\sin(x)", "2\\cos\\left(x - \\frac{\\pi}{6}\\right)", "linear_trig_combination"),
    ],
)
def test_gold_specialist_cases(text, latex, ans, expected_reason):
    cls = elt_topic.classify(text, latex, ans)
    assert cls.track == "SPECIALIST"
    assert expected_reason in cls.promoted_reasons
