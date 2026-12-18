import sympy as sp

from app.services import math_validator as mv


def test_parse_sympy_empty_and_reference_none():
    assert mv.parse_sympy("") is None
    assert mv.parse_sympy(r"\( \)") is None
    assert mv.solve_reference_latex("", "DIFFERENTIATION") is None
    assert mv.solve_reference_latex("x^2", "SIMPLIFICATION") is None


def test_solve_reference_latex_equality_branches(monkeypatch):
    # parse_sympy returns an Equality for these branches in symbolic use.
    def fake_parse(latex):
        if "y" in latex:
            return sp.Eq(sp.Symbol("x") ** 2 + sp.Symbol("y") ** 2, 7)
        return sp.Eq(sp.Symbol("x") ** 2, 4)

    monkeypatch.setattr(mv, "parse_sympy", fake_parse)
    implicit = mv.solve_reference_latex("x^2 + y^2 = 7", "DIFFERENTIATION")
    assert implicit is not None
    assert "x" in implicit and "y" in implicit

    explicit_eq = mv.solve_reference_latex("x^2 = 4", "DIFFERENTIATION")
    assert explicit_eq == "0"


def test_check_transition_all_supported_rule_shapes():
    x = mv.x
    assert mv._check_transition(sp.Eq(x, 1), sp.Eq(x, 1), "DIFFERENTIATION") == (
        True,
        "Valid equation step",
    )
    assert mv._check_transition(sp.Eq(x, 1), sp.Eq(x, 2), "DIFFERENTIATION") == (
        False,
        "Check equation balance",
    )
    assert mv._check_transition(x**2, x**3 / 3, "INTEGRATION") == (
        True,
        "Valid integration",
    )
    assert mv._check_transition(x, 1 / x, "DIFFERENTIATION") == (
        True,
        "Valid reciprocal rule (dy/dx = 1 / (dx/dy))",
    )
    assert mv._check_transition(x + 1, x + 2, "ARITHMETIC") == (
        True,
        "Intermediate calculation",
    )
    assert mv._check_transition(x + 1, x + 2, "DIFFERENTIATION")[0] is False


def test_evaluate_steps_handles_missing_problem_and_symbolic_exceptions(monkeypatch):
    no_problem = mv.evaluate_steps(["2*x"], "DIFFERENTIATION", problem_latex="")
    assert no_problem[0].valid is True
    assert no_problem[0].message == "Starting line"

    invalid_first = mv.evaluate_steps(["\frac{"], "DIFFERENTIATION", problem_latex="x^2")
    assert invalid_first[0].valid is True
    assert invalid_first[0].message == "Starting line"

    invalid_second = mv.evaluate_steps(["x^2", "\frac{"], "DIFFERENTIATION")
    assert invalid_second[1].valid is True
    assert invalid_second[1].message == "Notation step"

    def boom(*args, **kwargs):
        raise RuntimeError("symbolic failure")

    monkeypatch.setattr(mv, "_check_transition", boom)
    fallback = mv.evaluate_steps(["2*x", "4*x"], "DIFFERENTIATION")
    assert fallback[0].message == "Starting line"
    assert fallback[1].valid is True
    assert fallback[1].message == "Symbolic transition"


def test_topic_deduction_note_covers_constant_asymptote_and_empty_fallback():
    assert (
        mv._topic_deduction_note("integration", "x^2", "x^2 + c")
        == mv._DEDUCTION_MESSAGES["missing_constant_of_integration"]
    )
    assert (
        mv._topic_deduction_note(
            "functions_and_graphs", "2", "y = 2"
        )
        == mv._DEDUCTION_MESSAGES["asymptote_not_equation"]
    )
    # No applicable mapping for logic_and_proof's custom check codes.
    assert mv._topic_deduction_note("logic_and_proof", "x", "x") == ""


def test_check_final_parse_failure_asymptote_decimal_and_exception_paths(monkeypatch):
    ok, msg = mv.check_final("", "x^2", "VCE")
    assert ok is False
    assert "Compare your final line" in msg

    ok, msg = mv.check_final("2", "y = 2", "VCE", topic="functions_and_graphs")
    assert ok is False
    assert "asymptotes as equations" in msg

    # Decimal-vs-exact guard: feed Float/Rational objects through parser.
    original_parse = mv.parse_sympy

    def fake_parse(text):
        if text == "0.5":
            return sp.Float("0.5")
        if text == r"\frac{1}{2}":
            return sp.Rational(1, 2)
        return original_parse(text)

    monkeypatch.setattr(mv, "parse_sympy", fake_parse)
    ok, msg = mv.check_final("0.5", r"\frac{1}{2}", "VCE")
    assert ok is False
    assert "exact value" in msg
    monkeypatch.undo()

    ok, msg = mv.check_final("0.3333", r"\frac{1}{3}", "AP")
    assert ok is True
    assert "3-decimal-place" in msg

    def boom(*args, **kwargs):
        raise RuntimeError("symbolic failure")

    monkeypatch.setattr(mv.sp, "simplify", boom)
    ok, msg = mv.check_final("2x", "2x", "VCE")
    assert ok is False
    assert "Check the hint and worked solution" in msg


def test_topic_deduction_note_false_condition_branches():
    assert (
        mv._topic_deduction_note("integration", "x^2", "x^2")
        == mv._DEDUCTION_MESSAGES["missing_constant_of_integration"]
    )
    assert (
        mv._topic_deduction_note("functions_and_graphs", "2", "y = 2")
        == mv._DEDUCTION_MESSAGES["asymptote_not_equation"]
    )
    assert (
        mv._topic_deduction_note("functions_and_graphs", "y = 2", "y = 2")
        == mv._DEDUCTION_MESSAGES["missing_domain_restriction"]
    )


def test_check_final_ap_outside_tolerance_returns_not_quite():
    ok, msg = mv.check_final("0.3", r"\frac{1}{3}", "AP")
    assert ok is False
    assert "Not quite there yet" in msg
