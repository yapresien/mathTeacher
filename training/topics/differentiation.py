import re
from typing import List, Tuple
from training.topics.base import TopicClassification

TOPIC_SLUG = "differentiation"
TOPIC_LABEL = "Differentiation"
TOPIC_FILTER_RE = re.compile(
    r"\b(?:diff\w*|deriv\w*|tangent|normal|stationary|rate|chain|(?<!cross\s)(?<!dot\s)(?<!scalar\s)(?<!vector\s)product|quotient|implicit)\b",
    flags=re.IGNORECASE,
)

SPECIALIST_PATTERNS: List[Tuple[str, str]] = [
    (
        "inverse_circular_trig",
        r"\\(?:arcsin|arccos|arctan|sin\s*\^\s*\{?-1\}?|cos\s*\^\s*\{?-1\}?|tan\s*\^\s*\{?-1\}?)",
    ),
    (
        "reciprocal_trig",
        r"\\(?:csc|cosec|cot)\b|\\sec(?!\s*\^\s*\{?2\}?)",
    ),
    (
        "complex_notation",
        r"\\(?:operatorname|text)\s*\{\s*cis\s*\}|\bcis\s*\(",
    ),
    (
        "reciprocal_derivative_rule",
        r"\\frac\s*\{\s*dx\s*\}\s*\{\s*dy\s*\}|\bdx\s*/\s*dy\b",
    ),
    (
        "parametric_derivative",
        r"\\frac\s*\{\s*dy\s*\}\s*\{\s*dt\s*\}.*\\frac\s*\{\s*dx\s*\}\s*\{\s*dt\s*\}"
        r"|\\frac\s*\{\s*dx\s*\}\s*\{\s*dt\s*\}.*\\frac\s*\{\s*dy\s*\}\s*\{\s*dt\s*\}"
        r"|\bx\s*=[^,\n]*\bt\b[^,\n]*[,;\s]+y\s*=[^,\n]*\bt\b"
        r"|\by\s*=[^,\n]*\bt\b[^,\n]*[,;\s]+x\s*=[^,\n]*\bt\b",
    ),
    (
        "variable_base_and_exponent",
        r"(?:\([^\)]*[xt][^\)]*\)|\\(?:sin|cos|tan|log_e|log|ln)\s*\([^\)]*[xt][^\)]*\)|\b[xt](?:\^\{?\d+\}?)?)"
        r"\s*\^\s*(?:\{[^}]*[xt][^}]*\}|\([^\)]*[xt][^\)]*\)|\b[xt]\b)",
    ),
    (
        "abs_value_calculus",
        r"\\left\||\|[^|]*[xt][^|]*\|",
    ),
    (
        "coupled_related_rates",
        r"\brelated\s+rates?\b|\\frac\s*\{\s*d[A-Za-z]\s*\}\s*\{\s*dt\s*\}\s*=\s*\\frac\s*\{\s*d[A-Za-z]\s*\}\s*\{\s*d[A-Za-z]\s*\}\s*(?:\\cdot|\*)\s*\\frac\s*\{\s*d[A-Za-z]\s*\}\s*\{\s*dt\s*\}",
    ),
    (
        "lhopital_or_indeterminate_limit",
        r"l['’]?h[oô]pital|\\lim_\{[^}]*\\to[^}]*\}\s*\\frac",
    ),
    (
        "one_sided_differentiability_proof",
        r"left[- ]hand\s+derivative|right[- ]hand\s+derivative|f['’]_\s*[\{\(]?[-+]|differentiab(?:le|ility)\s+at",
    ),
    (
        "coupled_second_order_ode",
        r"\\frac\s*\{\s*d\^2\s*y\s*\}\s*\{\s*dx\^2\s*\}.*\by\b|\by\b.*\\frac\s*\{\s*d\^2\s*y\s*\}\s*\{\s*dx\^2\s*\}",
    ),
]

METHODS_SCOPE_RULE = (
    "METHODS scope ONLY: explicit y = f(x) using linearity, chain, product, and quotient rules "
    "(constants/parameters allowed; NO implicit F(x, y) = 0, NO u(x)^{v(x)}, NO inverse circular "
    "derivatives, NO |g(x)| calculus, NO coupled related rates, NO one-sided differentiability proofs)."
)

def _is_implicit_xy_relation(latex_expr: str) -> bool:
    cleaned = re.sub(r"\\frac\s*\{\s*d(?:\^2)?\s*y\s*\}\s*\{\s*dx(?:\^2)?\s*\}", "", latex_expr)
    cleaned = re.sub(r"\by\s*'{1,2}", "", cleaned)
    if "=" not in cleaned:
        return False
    lhs, rhs = cleaned.split("=", 1)
    if lhs.strip() in {"y", "f(x)", "g(x)", "h(x)"} and not re.search(r"\by\b", rhs):
        return False
    return bool(re.search(r"\bx\b", cleaned) and re.search(r"\by\b", cleaned))

def _detect_rules(combined: str) -> List[str]:
    rules: List[str] = []
    if re.search(r"\\frac\s*\{[^}]*[xt][^}]*\}\s*\{[^}]*[xt][^}]*\}", combined):
        rules.append("quotient_rule")
    if re.search(
        r"(?:[xt]\^?\{?\d*\}?|e\^|\\log_e|\\sin|\\cos|\\tan)\s*(?:\\cdot|\*)?\s*(?:e\^|\\log_e|\\sin|\\cos|\\tan|\([^\)]*[xt])",
        combined,
    ):
        rules.append("product_rule")
    if re.search(
        r"(?:e\^\s*\{[^}]*[xt]|\\log_e\s*(?:\\left)?\([^\)]*[xt]|\\(?:sin|cos|tan)\s*(?:\\left)?\([^\)]*[xt]|\([^\)]*[xt][^\)]*\)\s*\^)",
        combined,
    ):
        rules.append("chain_rule")
    return rules or ["power_and_linearity"]

def classify(question_text: str, question_latex: str, answer_latex: str = "") -> TopicClassification:
    combined = f"{question_text}\n{question_latex}\n{answer_latex}"
    reasons: List[str] = []

    relation_form = "explicit"
    is_param_pair = bool(re.search(r"\bx\s*=[^,\n]*\bt\b.*\by\s*=[^,\n]*\bt\b|\by\s*=[^,\n]*\bt\b.*\bx\s*=[^,\n]*\bt\b", combined))
    if not is_param_pair and _is_implicit_xy_relation(question_latex):
        relation_form = "implicit"
        reasons.append("implicit_relation")

    for reason, pattern in SPECIALIST_PATTERNS:
        if re.search(pattern, combined, flags=re.IGNORECASE | re.DOTALL):
            if reason == "parametric_derivative":
                relation_form = "parametric"
            elif reason == "reciprocal_derivative_rule" and relation_form == "explicit":
                relation_form = "inverse_relation"
            reasons.append(reason)

    track = "SPECIALIST" if reasons else "METHODS"
    rules = _detect_rules(combined)

    score = 1 + len(rules)
    if re.search(
        r"\b(?:tangent|normal|stationary|turning\s+point|maximum|minimum|inflection|optimi[sz])\b",
        combined,
        flags=re.IGNORECASE,
    ):
        score += 1
    if re.search(r"\b(?:show\s+that|prove\s+that|hence)\b", combined, flags=re.IGNORECASE):
        score += 1
    if track == "SPECIALIST":
        score = max(score, 3)

    return TopicClassification(
        topic=TOPIC_LABEL,
        track=track,
        relation_form=relation_form,
        rule_composition=" + ".join(rules[:3]),
        marks=max(1, min(5, score)),
        promoted_reasons=sorted(set(reasons)),
    )

SPECIALIST_METHOD_HINTS = {
    "implicit_relation": (
        "Write an implicit equation F(x, y) = c where y is mixed with x (e.g., x^2 + xy + y^3 = 7) "
        "and ask the student to find dy/dx or the tangent gradient at a point."
    ),
    "parametric_derivative": (
        "Define x = x(t) and y = y(t) explicitly in terms of parameter t (e.g., x = t^2 + 1, y = t^3 - 3t) "
        "and ask the student to find dy/dx in terms of t or at a given value of t."
    ),
    "reciprocal_derivative_rule": (
        "Define x = g(y) explicitly in terms of y (e.g., x = y^3 + 2y) and ask the student to find dy/dx "
        "in terms of y using dy/dx = 1 / (dx/dy)."
    ),
    "inverse_circular_trig": (
        "Include \\sin^{-1}(g(x)), \\cos^{-1}(g(x)), or \\tan^{-1}(g(x)) in the function to differentiate."
    ),
    "variable_base_and_exponent": (
        "Use a variable base raised to a variable exponent such as x^{\\sin x} or (x^2 + 1)^x "
        "requiring logarithmic differentiation."
    ),
    "coupled_second_order_ode": (
        "Give an explicit or implicit relation and ask the student to show a second-order differential "
        "equation involving \\frac{d^2y}{dx^2} and y."
    ),
}

def build_track_instruction(track: str, relation: str = "", method: str = "") -> str:
    if track.upper() == "METHODS":
        return (
            "METHODS scope ONLY: write an explicit function y = f(x) using only polynomials, rational powers, "
            "e^{kx}, \\log_e(g(x)), and \\sin/\\cos/\\tan via chain, product, and quotient rules. "
            "NEVER raise an expression containing x to an exponent containing x, NEVER mix x and y implicitly, "
            "and NEVER use \\sin^{-1}, \\cos^{-1}, \\tan^{-1}, or parametric t."
        )
    for key, hint in SPECIALIST_METHOD_HINTS.items():
        if key in method or key.split("_")[0] in relation:
            return f"SPECIALIST scope REQUIRED: {hint}"
    return (
        "SPECIALIST scope REQUIRED: use implicit differentiation F(x, y) = c, parametric equations (x(t), y(t)), "
        "inverse circular derivatives (\\sin^{-1}, \\cos^{-1}, \\tan^{-1}), or logarithmic differentiation u(x)^{v(x)}."
    )
