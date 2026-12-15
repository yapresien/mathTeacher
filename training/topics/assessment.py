from dataclasses import dataclass
from typing import Dict, Tuple

@dataclass(frozen=True)
class TopicAssessmentRule:
    topic_slug: str
    required_notation: Tuple[str, ...]
    exam1_exact_required: bool
    deduction_checks: Tuple[str, ...]
    sac_stages: Tuple[str, ...] = ("formulation", "solution", "interpretation")

VCE_ASSESSMENT_WEIGHTS: Dict[str, object] = {
    "unit3_sac_pct": 20,
    "unit4_sac_pct": 20,
    "exam1_pct": 20,
    "exam1_marks": 40,
    "exam1_minutes": 60,
    "exam1_reading_minutes": 15,
    "exam2_pct": 40,
    "exam2_marks": 80,
    "exam2_minutes": 120,
    "exam2_reading_minutes": 15,
    "cas_restricted_from_year": 2027,
}

TOPIC_ASSESSMENT_RULES: Dict[str, TopicAssessmentRule] = {
    "functions_and_graphs": TopicAssessmentRule(
        topic_slug="functions_and_graphs",
        required_notation=(
            "State maximal domains using interval notation.",
            "Write asymptotes as full equations (x = a, y = b), not bare numbers.",
            "State dom(f^{-1}) = ran(f) when defining an inverse function.",
        ),
        exam1_exact_required=True,
        deduction_checks=(
            "missing_domain_restriction",
            "asymptote_not_equation",
            "missing_conjugate_root",
        ),
    ),
    "exponentials_logs_and_trig": TopicAssessmentRule(
        topic_slug="exponentials_logs_and_trig",
        required_notation=(
            "Write natural logarithms as \\log_e(g(x)) with g(x) > 0.",
            "Give circular function solutions in radians across the stated interval.",
            "Respect principal ranges for \\arcsin, \\arccos, and \\arctan.",
        ),
        exam1_exact_required=True,
        deduction_checks=(
            "extraneous_log_root",
            "degree_instead_of_radian",
            "decimal_in_exam1",
        ),
    ),
    "differentiation": TopicAssessmentRule(
        topic_slug="differentiation",
        required_notation=(
            "Label derivatives explicitly with \\frac{dy}{dx} or f'(x).",
            "Show every algebraic transition in 'show that' questions.",
            "Include \\frac{dy}{dx} on every differentiated y-term in implicit relations.",
        ),
        exam1_exact_required=True,
        deduction_checks=(
            "missing_inner_derivative",
            "omitted_implicit_dydx",
            "show_that_step_gap",
        ),
    ),
    "integration": TopicAssessmentRule(
        topic_slug="integration",
        required_notation=(
            "Include + c on indefinite antiderivatives and keep dx/dt differentials.",
            "Update definite integral terminals when applying u-substitution.",
            "Split regions at x-intercepts so area is non-negative.",
        ),
        exam1_exact_required=True,
        deduction_checks=(
            "missing_constant_of_integration",
            "unconverted_substitution_bounds",
            "signed_integral_as_area",
        ),
    ),
    "probability_and_statistics": TopicAssessmentRule(
        topic_slug="probability_and_statistics",
        required_notation=(
            "State distribution parameters for Bi(n, p) or N(\\mu, \\sigma^2).",
            "Use \\sigma / \\sqrt{n} for the standard deviation of sample mean \\bar{X}.",
            "State H_0, H_1, p-value comparison, and a contextual conclusion.",
        ),
        exam1_exact_required=True,
        deduction_checks=(
            "missing_context_conclusion",
            "sample_mean_sd_error",
            "premature_rounding",
        ),
    ),
    "logic_and_proof": TopicAssessmentRule(
        topic_slug="logic_and_proof",
        required_notation=(
            "State the base case, inductive hypothesis, and inductive step explicitly.",
            "Define integer variables (e.g., n = 2k, k in Z) before algebraic manipulation.",
            "Conclude with a clear closing statement tying back to the claim.",
        ),
        exam1_exact_required=True,
        deduction_checks=(
            "missing_base_case",
            "assumed_conclusion_in_proof",
            "incomplete_quantifier_definition",
        ),
    ),
    "vectors": TopicAssessmentRule(
        topic_slug="vectors",
        required_notation=(
            "Distinguish vectors (i, j, k or bold) from scalar magnitudes and resolutes.",
            "Give angles in radians unless degrees are explicitly requested.",
            "Write plane equations in Cartesian form ax + by + cz = d with normal vector.",
        ),
        exam1_exact_required=True,
        deduction_checks=(
            "scalar_vector_resolute_confused",
            "missing_unit_vector_normalization",
            "incorrect_normal_vector",
        ),
    ),
}

def get_assessment_rule(topic_slug: str) -> TopicAssessmentRule:
    return TOPIC_ASSESSMENT_RULES.get(
        topic_slug,
        TOPIC_ASSESSMENT_RULES["differentiation"],
    )

def build_assessment_prompt_block(topic_slug: str, exam_type: str = "EXAM_1") -> str:
    rule = get_assessment_rule(topic_slug)
    lines = list(rule.required_notation)
    if exam_type.upper() == "EXAM_1" and rule.exam1_exact_required:
        lines.append("Exam 1 tech-free rule: require exact values (surds, \\pi, fractions, \\log_e).")
    return "VCAA Assessment Rules:\n- " + "\n- ".join(lines)
