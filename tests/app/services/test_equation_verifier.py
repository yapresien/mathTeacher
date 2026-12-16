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
