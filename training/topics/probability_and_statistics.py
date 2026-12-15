import re
from typing import List, Tuple
from training.topics.base import (
    TopicClassification,
    compute_rubric_marks,
    select_specialist_hint,
)

TOPIC_SLUG = "probability_and_statistics"
TOPIC_LABEL = "Probability & Statistics"
TOPIC_FILTER_RE = re.compile(
    r"\b(?:probab\w*|stat\w*|random\s+variable|discrete|continuous|pdf|density|binomial|normal|standard\s+normal|expected\s+value|variance|standard\s+deviation|sample\s+proportion|sample\s+mean|confidence\s+interval|hypothesis|p-value|central\s+limit)\b",
    flags=re.IGNORECASE,
)

SPECIALIST_PATTERNS: List[Tuple[str, str]] = [
    (
        "linear_combination_of_rvs",
        r"\b(?:independent\s+random\s+variables|linear\s+combination)\b|\b(?:E|Var|SD)\s*\(\s*\d*[A-Z]\s*[+-]\s*\d*[A-Z]\s*\)",
    ),
    (
        "sample_mean_and_clt",
        r"\b(?:sample\s+mean|central\s+limit\s+theorem)\b|\\bar\s*\{\s*X\s*\}",
    ),
    (
        "confidence_interval_for_mean",
        r"\bconfidence\s+interval\b[^.\n]*\b(?:mean|\\mu)\b|\b(?:mean|\\mu)\b[^.\n]*\bconfidence\s+interval\b",
    ),
    (
        "hypothesis_testing",
        r"\b(?:hypothesis\s+test|null\s+hypothesis|alternative\s+hypothesis|significance\s+level|p-value|type\s+I|type\s+II|one-tailed|two-tailed)\b|H_0|H_1",
    ),
]

METHODS_SCOPE_RULE = (
    "METHODS scope ONLY: discrete random variables (E(X), Var(X), SD(X)), binomial Bi(n, p), continuous PDFs, "
    "normal distribution N(\\mu, \\sigma^2) & Z-scores, sample proportion \\hat{P}, and confidence intervals for proportion p "
    "(NO linear combinations aX + bY, NO sample mean \\bar{X}/CLT, NO confidence intervals for \\mu, NO hypothesis testing)."
)


def _detect_concepts(combined: str) -> List[str]:
    concepts: List[str] = []
    if re.search(r"\bbinomial\b|\bBi\s*\(", combined, flags=re.IGNORECASE):
        concepts.append("binomial_distribution")
    if re.search(r"\bnormal\b|\bN\s*\(|\bZ\b", combined, flags=re.IGNORECASE):
        concepts.append("normal_distribution")
    if re.search(r"\b(?:pdf|density\s+function|continuous)\b", combined, flags=re.IGNORECASE):
        concepts.append("continuous_pdf")
    if re.search(r"\b(?:expected\s+value|mean|variance|standard\s+deviation)\b|\b(?:E|Var|SD)\s*\(", combined, flags=re.IGNORECASE):
        concepts.append("moments_and_spread")
    if re.search(r"\b(?:sample\s+proportion|confidence\s+interval)\b|\\hat\s*\{\s*p\s*\}", combined, flags=re.IGNORECASE):
        concepts.append("statistical_inference")
    return concepts or ["probability_calculation"]


def classify(question_text: str, question_latex: str, answer_latex: str = "") -> TopicClassification:
    combined = f"{question_text}\n{question_latex}\n{answer_latex}"
    reasons: List[str] = []

    relation_form = "discrete"
    if re.search(r"\b(?:pdf|density|continuous|normal)\b", combined, flags=re.IGNORECASE):
        relation_form = "continuous"
    if re.search(r"\b(?:sample|confidence\s+interval|hypothesis)\b", combined, flags=re.IGNORECASE):
        relation_form = "inferential"

    for reason, pattern in SPECIALIST_PATTERNS:
        if re.search(pattern, combined, flags=re.IGNORECASE | re.DOTALL):
            reasons.append(reason)

    track = "SPECIALIST" if reasons else "METHODS"
    concepts = _detect_concepts(combined)
    marks = compute_rubric_marks(
        combined,
        len(concepts),
        track == "SPECIALIST",
        r"\b(?:conditional|given\s+that|confidence\s+interval|p-value)\b",
    )

    return TopicClassification(
        topic=TOPIC_LABEL,
        track=track,
        relation_form=relation_form,
        rule_composition=" + ".join(concepts[:3]),
        marks=marks,
        promoted_reasons=sorted(set(reasons)),
    )


SPECIALIST_METHOD_HINTS = {
    "linear_combination_of_rvs": (
        "Given independent random variables X and Y with known means and variances, find E(aX + bY) and Var(aX - bY)."
    ),
    "sample_mean_and_clt": (
        "Ask for the distribution, mean, or standard deviation of the sample mean \\bar{X} using the Central Limit Theorem."
    ),
    "confidence_interval_for_mean": (
        "Construct or interpret a 95% confidence interval for a population mean \\mu given sample mean \\bar{x} and \\sigma."
    ),
    "hypothesis_testing": (
        "State null and alternative hypotheses H_0, H_1, compute a one-tailed or two-tailed p-value, and test at \\alpha = 0.05."
    ),
}


def build_track_instruction(track: str, relation: str = "", method: str = "") -> str:
    if track.upper() == "METHODS":
        return (
            "METHODS scope ONLY: focus on discrete probability distributions (E(X), Var(X)), binomial Bi(n, p), "
            "continuous PDFs, normal distributions N(\\mu, \\sigma^2), or sample proportion \\hat{P} confidence intervals. "
            "NEVER include linear combinations aX + bY, sample mean \\bar{X}/CLT, confidence intervals for \\mu, or hypothesis tests."
        )
    return select_specialist_hint(
        SPECIALIST_METHOD_HINTS,
        relation,
        method,
        "include linear combinations of independent random variables (aX + bY), "
        "sample mean \\bar{X} / Central Limit Theorem, confidence intervals for population mean \\mu, or hypothesis testing.",
    )
