import pytest
from training.topics import integration as int_topic

@pytest.mark.parametrize(
    "topic_str",
    ["integration", "Integration", "antiderivatives", "definite integral", "kinematics"],
)
def test_topic_filter_matches_full_words(topic_str):
    assert int_topic.TOPIC_FILTER_RE.search(topic_str) is not None

@pytest.mark.parametrize(
    "text,latex,ans",
    [
        ("Find an antiderivative of f(x) = 6x^2 - 4x + 1.", "f(x) = 6x^2 - 4x + 1", "2x^3 - 2x^2 + x"),
        ("Evaluate \\int_{0}^{2} e^{3x}\\,dx.", "\\int_{0}^{2} e^{3x}\\,dx", "\\frac{e^6 - 1}{3}"),
        ("Find the area bounded by y = x^2, the x-axis, and x = 3.", "y = x^2", "9"),
        ("Find the average value of f(x) = \\sin(x) over [0, \\pi].", "f(x) = \\sin(x)", "\\frac{2}{\\pi}"),
    ],
)
def test_gold_methods_cases(text, latex, ans):
    cls = int_topic.classify(text, latex, ans)
    assert cls.track == "METHODS", f"Expected METHODS, got {cls.track} ({cls.promoted_reasons})"
    assert cls.promoted_reasons == []

@pytest.mark.parametrize(
    "text,latex,ans,expected_reason",
    [
        ("Evaluate \\int x\\sqrt{x^2 + 1}\\,dx using substitution.", "\\int x\\sqrt{x^2 + 1}\\,dx", "\\frac{1}{3}(x^2 + 1)^{3/2} + c", "integration_by_substitution"),
        ("Evaluate \\int x e^{2x}\\,dx using integration by parts.", "\\int x e^{2x}\\,dx", "\\frac{1}{2}x e^{2x} - \\frac{1}{4}e^{2x} + c", "integration_by_parts"),
        ("Evaluate \\int_{0}^{1} \\frac{1}{1 + x^2}\\,dx.", "\\int_{0}^{1} \\frac{1}{1 + x^2}\\,dx", "\\frac{\\pi}{4}", "inverse_circular_integral"),
        ("Find the volume of the solid of revolution formed when y = x is rotated about the x-axis for 0 \\le x \\le 2.", "\\pi \\int_{0}^{2} x^2\\,dx", "\\frac{8\\pi}{3}", "solid_of_revolution_or_arc_length"),
        ("Solve the differential equation \\frac{dy}{dx} = 2xy given y(0) = 3.", "\\frac{dy}{dx} = 2xy", "y = 3e^{x^2}", "differential_equation"),
    ],
)
def test_gold_specialist_cases(text, latex, ans, expected_reason):
    cls = int_topic.classify(text, latex, ans)
    assert cls.track == "SPECIALIST"
    assert expected_reason in cls.promoted_reasons
