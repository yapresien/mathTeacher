from app.services.math_validator import check_final, evaluate_steps, solve_reference_latex

def test_sympy_step_validation_catches_slip_and_accepts_exact():
    prob = "x^3 - 2x"
    res_ok = evaluate_steps(["3x^2 - 2"], "DIFFERENTIATION", problem_latex=prob)
    assert res_ok[0].valid is True

    res_bad = evaluate_steps(["3x^2 - 2x"], "DIFFERENTIATION", problem_latex=prob)
    assert res_bad[0].valid is False

def test_continuation_equals_and_final_verification():
    steps = ["2(x^2 - 1)(2x)", "= 4x^3 - 4x"]
    res = evaluate_steps(steps, "DIFFERENTIATION", problem_latex="(x^2 - 1)^2")
    assert all(s.valid for s in res)

    is_corr, _ = check_final("4x^3 - 4x", solve_reference_latex("(x^2 - 1)^2", "DIFFERENTIATION"), "VCE")
    assert is_corr is True

def test_check_final_appends_vce_topic_deduction_note():
    from app.services.math_validator import check_final

    ok, msg = check_final("x^2", "x^2 + c", "VCE", topic="integration")
    assert ok is False
    assert "+ c" in msg
