import pytest
from training.topics import functions_and_graphs as fg_topic

@pytest.mark.parametrize(
    "topic_str",
    ["functions_and_graphs", "Functions & Graphs", "functions", "polynomials", "composite functions"],
)
def test_topic_filter_matches_full_words(topic_str):
    assert fg_topic.TOPIC_FILTER_RE.search(topic_str) is not None

@pytest.mark.parametrize(
    "text,latex,ans",
    [
        ("Find the maximal domain of f(x) = \\sqrt{4 - 2x}.", "f(x) = \\sqrt{4 - 2x}", "(-\\infty, 2]"),
        ("Find the inverse function f^{-1}(x) for f(x) = 3x - 5.", "f(x) = 3x - 5", "\\frac{x + 5}{3}"),
        ("State the equations of the asymptotes of y = \\frac{2}{x - 1} + 3.", "y = \\frac{2}{x - 1} + 3", "x = 1, y = 3"),
        ("Find the remainder when P(x) = x^3 - 2x + 4 is divided by x - 2.", "P(x) = x^3 - 2x + 4", "8"),
    ],
)
def test_gold_methods_cases(text, latex, ans):
    cls = fg_topic.classify(text, latex, ans)
    assert cls.track == "METHODS", f"Expected METHODS, got {cls.track} ({cls.promoted_reasons})"
    assert cls.promoted_reasons == []

@pytest.mark.parametrize(
    "text,latex,ans,expected_reason",
    [
        ("Express z = 1 + \\sqrt{3}i in polar r \\operatorname{cis}(\\theta) form.", "z = 1 + \\sqrt{3}i", "2\\operatorname{cis}(\\frac{\\pi}{3})", "complex_numbers"),
        ("Resolve \\frac{5x + 1}{(x - 1)(x + 2)} into partial fractions.", "\\frac{5x + 1}{(x - 1)(x + 2)}", "\\frac{2}{x - 1} + \\frac{3}{x + 2}", "partial_fractions"),
        ("Find the oblique asymptote of y = \\frac{x^2 + 3x - 1}{x + 1}.", "y = \\frac{x^2 + 3x - 1}{x + 1}", "y = x + 2", "oblique_or_rational_function"),
        ("Find the semi-major axis of the ellipse \\frac{x^2}{16} + \\frac{y^2}{9} = 1.", "\\frac{x^2}{16} + \\frac{y^2}{9} = 1", "4", "conic_sections"),
    ],
)
def test_gold_specialist_cases(text, latex, ans, expected_reason):
    cls = fg_topic.classify(text, latex, ans)
    assert cls.track == "SPECIALIST"
    assert expected_reason in cls.promoted_reasons
