import pytest
from training.topics import probability_and_statistics as prob_topic

@pytest.mark.parametrize(
    "topic_str",
    ["probability_and_statistics", "Probability & Statistics", "probability", "binomial", "normal distribution"],
)
def test_topic_filter_matches_full_words(topic_str):
    assert prob_topic.TOPIC_FILTER_RE.search(topic_str) is not None

@pytest.mark.parametrize(
    "text,latex,ans",
    [
        ("For X \\sim \\operatorname{Bi}(10, 0.4), find E(X) and \\operatorname{Var}(X).", "X \\sim \\operatorname{Bi}(10, 0.4)", "4, 2.4"),
        ("Find k so that f(x) = kx for 0 \\le x \\le 2 is a valid probability density function.", "f(x) = kx", "\\frac{1}{2}"),
        ("If X \\sim N(50, 4^2), find \\Pr(X > 54).", "X \\sim N(50, 4^2)", "0.1587"),
        ("Calculate an approximate 95% confidence interval for the population proportion p when \\hat{p} = 0.6 and n = 100.", "\\hat{p} = 0.6", "(0.504, 0.696)"),
    ],
)
def test_gold_methods_cases(text, latex, ans):
    cls = prob_topic.classify(text, latex, ans)
    assert cls.track == "METHODS", f"Expected METHODS, got {cls.track} ({cls.promoted_reasons})"
    assert cls.promoted_reasons == []

@pytest.mark.parametrize(
    "text,latex,ans,expected_reason",
    [
        ("Given independent random variables X and Y, find E(2X - 3Y) and Var(2X - 3Y).", "E(2X - 3Y)", "2E(X) - 3E(Y)", "linear_combination_of_rvs"),
        ("By the Central Limit Theorem, find the standard deviation of the sample mean \\bar{X} for n = 36.", "\\bar{X}", "\\frac{\\sigma}{6}", "sample_mean_and_clt"),
        ("Construct a 95% confidence interval for the population mean \\mu given \\bar{x} = 72 and \\sigma = 8.", "\\bar{x} = 72", "(70.43, 73.57)", "confidence_interval_for_mean"),
        ("Perform a two-tailed hypothesis test at the 5% significance level and compute the p-value.", "H_0: \\mu = 50", "p = 0.032", "hypothesis_testing"),
    ],
)
def test_gold_specialist_cases(text, latex, ans, expected_reason):
    cls = prob_topic.classify(text, latex, ans)
    assert cls.track == "SPECIALIST"
    assert expected_reason in cls.promoted_reasons
