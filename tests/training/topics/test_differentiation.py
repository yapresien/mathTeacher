import pytest
from training.topics import differentiation as diff_topic
from training.topics.base import normalize_vce_log_notation

@pytest.mark.parametrize(
    "topic_str",
    ["differentiation", "Differentiation", "derivatives", "Chain Rule", "Implicit Differentiation"],
)
def test_topic_filter_matches_full_words(topic_str):
    assert diff_topic.TOPIC_FILTER_RE.search(topic_str) is not None

@pytest.mark.parametrize(
    "text,latex,ans",
    [
        ("Differentiate y = 3x^4 - 5x + 2.", "y = 3x^4 - 5x + 2", "12x^3 - 5"),
        ("Differentiate f(x) = e^{2x} \\sin(3x).", "f(x) = e^{2x} \\sin(3x)", "e^{2x}(2\\sin(3x) + 3\\cos(3x))"),
        ("Find the gradient of y = x^2 \\log_e(x) at x = 1.", "y = x^2 \\log_e(x)", "1"),
        ("Differentiate y = \\frac{\\cos(2x)}{x^2 + 1}.", "y = \\frac{\\cos(2x)}{x^2 + 1}", "\\frac{-2(x^2+1)\\sin(2x) - 2x\\cos(2x)}{(x^2+1)^2}"),
        ("Find k such that y = kx + 1 is tangent to y = e^{2x}.", "y = e^{2x}", "2e"),
    ],
)
def test_gold_methods_cases(text, latex, ans):
    cls = diff_topic.classify(text, latex, ans)
    assert cls.track == "METHODS", f"Expected METHODS, got {cls.track} ({cls.promoted_reasons})"
    assert cls.promoted_reasons == []

@pytest.mark.parametrize(
    "text,latex,ans,expected_reason",
    [
        ("Find dy/dx for x^2 + xy + y^3 = 7.", "x^2 + xy + y^3 = 7", "-\\frac{2x + y}{x + 3y^2}", "implicit_relation"),
        ("Differentiate y = \\sin^{-1}(x^2).", "y = \\sin^{-1}(x^2)", "\\frac{2x}{\\sqrt{1 - x^4}}", "inverse_circular_trig"),
        ("Find dy/dx for x = t^2 + 1, y = t^3 - 3t.", "x = t^2 + 1, y = t^3 - 3t", "\\frac{3t^2 - 3}{2t}", "parametric_derivative"),
        ("Find dy/dx for x = y^3 + 2y using dy/dx = 1 / (dx/dy).", "x = y^3 + 2y", "\\frac{1}{3y^2 + 2}", "reciprocal_derivative_rule"),
        ("Differentiate y = (x^2 + 1)^{x^2}.", "y = (x^2 + 1)^{x^2}", "2x(x^2+1)^{x^2}(x^2/(x^2+1) + \\log_e(x^2+1))", "variable_base_and_exponent"),
        ("Differentiate f(x) = |2x - 1|.", "f(x) = |2x - 1|", "\\frac{2(2x-1)}{|2x-1|}", "abs_value_calculus"),
    ],
)
def test_gold_specialist_cases(text, latex, ans, expected_reason):
    cls = diff_topic.classify(text, latex, ans)
    assert cls.track == "SPECIALIST"
    assert expected_reason in cls.promoted_reasons

def test_vce_log_notation_normalization():
    assert normalize_vce_log_notation(r"\ln(x) + \log(2x)") == r"\log_e(x) + \log_e (2x)"
