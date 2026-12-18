import sympy as sp
from app.services.equation_verifier import verify_equation_answer

def test_verifies_log_equation_and_overrides_wrong_model_answer():
    res = verify_equation_answer(
        equation_latex=r"\log_e(2x) = 1 + \log_e(x - 4)",
        model_answer_latex=r"\frac{e^{2} + 8}{2}",
        topic_slug="exponentials_logs_and_trig",
    )
    assert res is not None
    assert res.model_answer_matched is False
    from app.services.math_validator import parse_sympy
    expected = 4 * sp.E / (sp.E - 2)
    parsed = parse_sympy(res.verified_answer_latex)
    assert parsed is not None
    assert sp.simplify(parsed - expected) == 0
    assert len(res.vcaa_steps) >= 3

def test_filters_extraneous_log_root_and_records_domain_step():
    res = verify_equation_answer(
        equation_latex=r"\log_e(x) + \log_e(x - 2) = \log_e(3)",
        model_answer_latex="3",
        topic_slug="exponentials_logs_and_trig",
    )
    assert res is not None
    assert res.verified_answer_latex == "3"
    assert res.domain_filtered_count == 1
    assert any("Domain check" in step for step in res.vcaa_steps)


def test_verifies_bounded_trig_equation_over_radian_interval():
    res = verify_equation_answer(
        equation_latex=r"2\sin(4x) + 1 = 0,\ x \in [0, 2\pi]",
        model_answer_latex=r"\frac{\pi}{8}",
        topic_slug="exponentials_logs_and_trig",
    )
    assert res is not None
    assert res.model_answer_matched is False
    roots = [r.strip() for r in res.verified_answer_latex.split(",")]
    assert len(roots) == 8
    assert roots[0] == r"\frac{7 \pi}{24}"
    assert len(res.vcaa_steps) >= 3


def test_build_differentiation_vcaa_steps_chain_product_and_quotient():
    from app.services.equation_verifier import build_differentiation_vcaa_steps
    from app.services.math_validator import parse_sympy

    x = sp.Symbol("x")
    cases = [
        (r"y = \sin(3x^2)", "Chain Rule", 6 * x * sp.cos(3 * x**2)),
        (r"y = x^2 \log_e(5x)", "Product Rule", 2 * x * sp.log(5 * x) + x),
        (
            r"y = \frac{\sin(2x)}{4x + 1}",
            "Quotient Rule",
            (2 * sp.cos(2 * x) * (4 * x + 1) - 4 * sp.sin(2 * x)) / (4 * x + 1) ** 2,
        ),
    ]
    for curve, expected_badge, expected_expr in cases:
        res = build_differentiation_vcaa_steps(curve_latex=curve, topic_slug="differentiation")
        assert res is not None
        assert any(step.startswith(f"{expected_badge} —") for step in res.vcaa_steps)
        assert res.vcaa_steps[-1].startswith("Answer —")
        parsed = parse_sympy(
            res.verified_answer_latex.replace(r"\log_{e}", r"\ln").replace(r"\log_e", r"\ln")
        )
        assert parsed is not None
        assert sp.simplify(parsed - expected_expr) == 0


def test_build_integration_vcaa_steps_definite_inverse_tan():
    from app.services.equation_verifier import build_integration_vcaa_steps

    res = build_integration_vcaa_steps(r"\int_0^1 \frac{1}{1 + x^2}\,dx")
    assert res is not None
    assert res.verified_answer_latex == r"\frac{\pi}{4}"
    assert any(step.startswith("Antiderivative —") for step in res.vcaa_steps)
    assert any(step.startswith("Fundamental Theorem —") for step in res.vcaa_steps)
    assert any(step.startswith("Evaluate Bounds —") for step in res.vcaa_steps)


def test_resolve_vcaa_worked_solution_dispatches_by_form_across_topics():
    from app.services.equation_verifier import resolve_vcaa_worked_solution

    pdf_res = resolve_vcaa_worked_solution(
        question_latex=r"\int_0^1 2x\,dx",
        question_text="Find the probability over [0, 1].",
        topic_slug="probability_and_statistics",
    )
    assert pdf_res is not None
    assert pdf_res.verified_answer_latex == "1"
    assert any(step.startswith("Fundamental Theorem —") for step in pdf_res.vcaa_steps)


def test_build_implicit_differentiation_vcaa_steps_and_dispatch():
    from app.services.equation_verifier import (
        build_implicit_differentiation_vcaa_steps,
        resolve_vcaa_worked_solution,
    )
    from app.services.math_validator import parse_sympy

    assert build_implicit_differentiation_vcaa_steps("x^2 = 4") is None
    assert build_implicit_differentiation_vcaa_steps(r"x^2 + y = 1,\ x \in [0, 1]") is None
    assert build_implicit_differentiation_vcaa_steps("x^2 = 7 + 0*y") is None

    res = resolve_vcaa_worked_solution(
        question_latex="x^2 + xy + y^3 = 7",
        question_text="Differentiate implicitly to find dy/dx.",
        topic_slug="differentiation",
    )
    assert res is not None
    assert any(step.startswith("Differentiate Implicitly —") for step in res.vcaa_steps)
    assert any(step.startswith("Collect dy/dx Terms —") for step in res.vcaa_steps)
    assert any(step.startswith("Isolate dy/dx —") for step in res.vcaa_steps)
    assert res.vcaa_steps[-1].startswith("Answer —")

    x, y = sp.symbols("x y")
    expected = -(2 * x + y) / (x + 3 * y**2)
    parsed = parse_sympy(res.verified_answer_latex)
    assert parsed is not None
    assert sp.simplify(parsed - expected) == 0
