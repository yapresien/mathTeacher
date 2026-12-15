import training.solve_methods_book_candidates as smbc

def test_solve_methods_candidates_keeps_only_solved_rows(monkeypatch):
    def fake_solver(latex: str, problem_type: str):
        return "6x" if "3x^2" in latex else None

    monkeypatch.setattr(smbc, "solve_reference_latex", fake_solver)
    solved, counts = smbc.solve_methods_candidates(
        [
            {"topic": "differentiation", "question_latex": "y = 3x^2"},
            {"topic": "differentiation", "question_latex": "unparseable"},
        ]
    )
    assert len(solved) == 1
    assert solved[0]["exact_answer_latex"] == "6x"
    assert counts == {"differentiation": 1}
