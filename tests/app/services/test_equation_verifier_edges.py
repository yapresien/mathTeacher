import sympy as sp
import pytest

from app.services import equation_verifier as ev


def test_equation_split_and_verify_reject_incomplete_or_unsuitable_equations():
    assert ev._split_equation("x + 1") is None
    assert ev._split_equation("x = 1 = 2") is None
    assert ev._split_equation("= 1") is None
    assert ev._split_equation("x = ") is None

    assert ev.verify_equation_answer("y = x^2") is None
    assert ev.verify_equation_answer("f(x) = x^2") is None
    assert ev.verify_equation_answer(r"x = \frac{") is None
    assert ev.verify_equation_answer("2 = 2") is None
    assert ev.verify_equation_answer(r"x^2 = 4, x \in [bad!, 2]") is None
    assert ev.verify_equation_answer(r"x^2 = 4, x \in [\frac{, 2]") is None
    assert ev.verify_equation_answer(r"x^2 = 4, x \in [2, \frac{]") is None
    assert ev.verify_equation_answer(r"0 = 0, x \in [0, 1]") is None
    assert ev.verify_equation_answer("x = ") is None


def test_verify_equation_answer_covers_log_pair_polynomial_and_empty_solution_cases():
    log_pair = ev.verify_equation_answer(r"\log_e(2x) = \log_e(8)")
    assert log_pair is not None
    assert log_pair.verified_answer_latex == "4"

    polynomial = ev.verify_equation_answer("x^2 = 4")
    assert polynomial is not None
    assert "2" in polynomial.verified_answer_latex
    assert "-2" in polynomial.verified_answer_latex

    assert ev.verify_equation_answer("e^x = 0") is None
    assert ev.verify_equation_answer(r"\log_e(x) = \log_e(-1)") is None
    assert ev.verify_equation_answer(r"\log_e(2x) = 1 + \log_e(x - 4)") is not None


def test_verify_equation_answer_handles_solver_exception_and_model_compare_failure(
    monkeypatch,
):
    def boom(*args, **kwargs):
        raise RuntimeError("symbolic failure")

    monkeypatch.setattr(ev.sp, "solve", boom)
    assert ev.verify_equation_answer("x^2 = 4") is None
    monkeypatch.undo()

    original_parse = ev.parse_sympy

    class BadAnswer:
        pass

    def fake_parse(text):
        if text == "3":
            return BadAnswer()
        return original_parse(text)

    monkeypatch.setattr(ev, "parse_sympy", fake_parse)
    res = ev.verify_equation_answer("x^2 = 4", model_answer_latex="3")
    assert res is not None
    assert res.model_answer_matched is False


def test_log_domain_check_handles_unresolved_candidate_without_raising():
    x, y = sp.symbols("x y")
    # A non-numeric candidate cannot be evaluated as a complex number; the
    # domain check must treat that defensively as not satisfying the log.
    assert ev._satisfies_log_domains(sp.log(x), sp.Integer(0), x, y) is False


def test_differentiation_rule_badge_and_invalid_build_inputs():
    x = sp.Symbol("x")
    badge, hint = ev._describe_differentiation_rule(x**2 + 3 * x, x)
    assert badge == "Term-by-Term"
    assert "linearity" in hint

    assert ev.build_differentiation_vcaa_steps(r"y = \frac{") is None
    assert ev.build_differentiation_vcaa_steps("y = 5") is None


def test_integration_builder_rejects_bad_inputs_and_handles_non_elementary():
    assert ev.build_integration_vcaa_steps("x^2") is None
    assert ev.build_integration_vcaa_steps(r"\int x^2") is None
    assert ev.build_integration_vcaa_steps(r"\int dx") is None
    assert ev.build_integration_vcaa_steps(r"\int \bad{x}\,dx") is None
    assert ev.build_integration_vcaa_steps(r"\int_{\bad}^{1} x\,dx") is None
    assert ev.build_integration_vcaa_steps(r"\int x^x\,dx") is None

    indefinite = ev.build_integration_vcaa_steps(r"\int x^2\,dx")
    assert indefinite is not None
    assert indefinite.verified_answer_latex == r"\frac{x^{3}}{3} + c"
    assert any(step.startswith("Answer —") for step in indefinite.vcaa_steps)


def test_implicit_builder_rejects_missing_equation_or_unparseable_sides():
    assert ev.build_implicit_differentiation_vcaa_steps("x^2 + y^2") is None
    assert ev.build_implicit_differentiation_vcaa_steps(r"x = \frac{") is None
    assert ev.build_implicit_differentiation_vcaa_steps("x = 2") is None


def test_resolve_vcaa_worked_solution_covers_all_dispatch_branches():
    eq_ok = ev.resolve_vcaa_worked_solution(
        "x^2 = 4", topic_slug="probability_and_statistics"
    )
    assert eq_ok is not None
    assert eq_ok.verified_answer_latex

    eq_bad = ev.resolve_vcaa_worked_solution(
        r"x = \frac{", topic_slug="probability_and_statistics"
    )
    assert eq_bad is None

    diff_ok = ev.resolve_vcaa_worked_solution(
        "f(x) = x^2 + 4x",
        question_text="Differentiate",
        topic_slug="probability_and_statistics",
    )
    assert diff_ok is not None
    assert "2 x + 4" in diff_ok.verified_answer_latex

    diff_bad = ev.resolve_vcaa_worked_solution(
        r"y = \frac{",
        question_text="Differentiate",
        topic_slug="probability_and_statistics",
    )
    assert diff_bad is None

    assert ev.resolve_vcaa_worked_solution(
        "x + 1", question_text="hello", topic_slug="probability_and_statistics"
    ) is None


def test_verify_equation_answer_with_unparseable_model_answer_marks_unmatched():
    res = ev.verify_equation_answer("x^2 = 4", model_answer_latex=r"\frac{")
    assert res is not None
    assert res.model_answer_matched is False


def test_build_vcaa_steps_without_required_notation_rules(monkeypatch):
    from types import SimpleNamespace

    monkeypatch.setattr(
        ev,
        "get_assessment_rule",
        lambda topic_slug: SimpleNamespace(required_notation=()),
    )
    res = ev.verify_equation_answer("x^2 = 4")
    assert res is not None
    assert all("VCAA notation" not in step for step in res.vcaa_steps)


def test_resolve_integral_that_cannot_be_built_falls_through():
    assert (
        ev.resolve_vcaa_worked_solution(
            r"\int x^2",
            question_text="",
            topic_slug="integration",
        )
        is None
    )


def test_build_differentiation_handles_mul_with_only_one_variable_factor():
    res = ev.build_differentiation_vcaa_steps("y = 3x^2")
    assert res is not None
    assert res.verified_answer_latex
