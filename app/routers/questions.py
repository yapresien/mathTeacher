from app.services.equation_verifier import (
    build_differentiation_vcaa_steps,
    resolve_vcaa_worked_solution,
    verify_equation_answer,
)
from collections import deque
import random
import re
import traceback
from typing import Optional
from fastapi import APIRouter, Form, HTTPException
import sympy as sp
from app.config import REASONING_MODEL
from app.curriculum_profiles import get_board_profile
from app.schemas import GeneratedQuestion
from app.services.bank_retriever import load_exemplars
from app.services.llm_client import run_text_prompt
from app.services import history_db
from app.services.math_validator import parse_sympy, solve_reference_latex
from app.utils.xml_parser import extract_tag
from training.topics import get_topic_module
from training.topics.assessment import build_assessment_prompt_block
from app.services.equation_verifier import verify_equation_answer
from training.topics.base import normalize_vce_log_notation

router = APIRouter(tags=["Questions"])
_RECENT_PROBLEMS: deque[str] = deque(maxlen=16)

MULTI_PART_RE = re.compile(
    r"\b(?:in\s+the\s+following\s+cases|for\s+each\s+of\s+the\s+following|differentiate\s+the\s+following)\b",
    flags=re.IGNORECASE,
)

QUESTION_ACTION_RE = re.compile(
    r"\b(?:solve|express|resolve|convert|construct|prove|find|show|prove|differentiate|determine|calculate|evaluate|state|verify|obtain|deduce|hence|express)\b|\?",
    flags=re.IGNORECASE,
)

def _strip_delimiters(expr: str) -> str:
    cleaned = re.sub(r"\\\(|\\\)|\\\[|\\\]|\$\$|\$", "", expr or "")
    cleaned = re.sub(r"[\.,;]?\s*\(\d+(?:\.\d+)?\)\s*$", "", cleaned)
    return cleaned.strip()

def _norm_math(expr: str) -> str:
    return re.sub(r"\s+", "", _strip_delimiters(expr)).lower()

def _leaks_answer(candidate_latex: str, answer_latex: str) -> bool:
    cand = _norm_math(candidate_latex)
    ans = _norm_math(answer_latex)
    if not cand or not ans:
        return False
    if cand == ans or (len(cand) >= 4 and cand in ans):
        return True
    parts = [p for p in re.split(r";|,|\\text\{and\}|\\quad", ans) if len(p) >= 4]
    return cand in parts

def _is_mathematically_sound(question_text: str, question_latex: str) -> bool:
    """Reject singular evaluation points (x = a, f'(a), point (a, b)) or unparseable functions."""
    if not question_latex or "=" not in question_latex:
        return True
    lhs, rhs = question_latex.split("=", 1)
    lhs_s = lhs.strip()
    if not re.fullmatch(r"(?:y|[a-zA-Z]\(x\))", lhs_s):
        return True

    expr = parse_sympy(rhs)
    if expr is None:
        return False

    x = sp.Symbol("x")
    try:
        deriv = sp.diff(expr, x)
    except Exception:
        return False

    pt_patterns = [
        r"\bx\s*=\s*([-+]?\d+(?:/\d+)?)",
        r"\b[a-zA-Z]\s*'\s*\(\s*([-+]?\d+(?:/\d+)?)\s*\)",
        r"\bpoint\s*\\?\(?\s*([-+]?\d+(?:/\d+)?)\s*,",
    ]
    for pat in pt_patterns:
        for raw_pt in re.findall(pat, question_text):
            pt_val = parse_sympy(raw_pt)
            if pt_val is None:
                continue
            try:
                sub_val = sp.simplify(deriv.subs(x, pt_val))
                if (
                    sub_val.has(sp.zoo, sp.oo, -sp.oo, sp.nan)
                    or sub_val.is_finite is not True
                    or sub_val.is_real is not True
                ):
                    return False
            except Exception:
                return False
    return True

@router.post("/generate-question", response_model=GeneratedQuestion)
async def generate_practice_question(
    board: str = Form("VCE"),
    topic: str = Form("Differentiation"),
    track: str = Form("METHODS"),
    exam_type: str = Form("Exam 1 (Tech-Free)"),
    difficulty: str = Form("Medium"),
    target_sub_skill: Optional[str] = Form(""),
    test_id: Optional[str] = Form(""),
    session_id: Optional[str] = Form(""),
    question_index: Optional[int] = Form(-1),
) -> GeneratedQuestion:
    """Generate a syllabus-aligned question enforcing track boundaries & SymPy soundness."""
    try:
        if (test_id or "").strip():
            test_row = history_db.get_test(test_id or "")
            if not test_row:
                raise HTTPException(status_code=404, detail="Test not found")
            if not history_db.test_is_available(test_row, session_id or ""):
                raise HTTPException(
                    status_code=409,
                    detail="This test has already been attempted.",
                )
            cached_index = int(question_index if question_index is not None else -1)
            cached_questions = test_row.get("questions") or []
            if 0 <= cached_index < len(cached_questions) and cached_questions[cached_index]:
                # A test paper is immutable once a question is stored, so a
                # second candidate receives the same question for this index.
                return GeneratedQuestion(**cached_questions[cached_index])
        board_id = board.upper()
        requested_track = (
            track.upper() if track.upper() in {"METHODS", "SPECIALIST"} else "METHODS"
        )
        topic_mod = get_topic_module(topic)
        # Logic & Proof and Vectors are Specialist-only subjects: their classify()
        # always returns SPECIALIST, so a METHODS request could never be accepted.
        if topic_mod.TOPIC_SLUG in {"logic_and_proof", "vectors"}:
            requested_track = "SPECIALIST"
        is_diff_topic = topic_mod.TOPIC_SLUG == "differentiation"
        wanted_skill = (target_sub_skill or "").strip().lower()
        print(
            f"[GEN] model={REASONING_MODEL} board={board_id} topic={topic} "
            f"track={requested_track} skill={wanted_skill or 'auto'} exam={exam_type}",
            flush=True,
        )

        raw_exemplars = load_exemplars(
            board=board_id, topic=topic, exam_type=exam_type, limit=24
        )
        exemplars = []
        for ex in raw_exemplars:
            q_t = ex.get("question_text", "")
            q_l = ex.get("question_latex", "")
            q_a = ex.get("exact_answer_latex", "")
            if not QUESTION_ACTION_RE.search(q_t) or MULTI_PART_RE.search(q_t):
                continue
            if re.search(
                r"\b(?:Differentiating|Integrating|Replacing\s+x\s+by)\b",
                q_t,
                flags=re.IGNORECASE,
            ):
                continue
            ex_cls = topic_mod.classify(q_t, q_l, q_a)
            if ex_cls.track != requested_track:
                continue
            if wanted_skill and wanted_skill not in ex_cls.rule_composition.lower():
                continue
            if not _is_mathematically_sound(q_t, _strip_delimiters(q_l)):
                continue
            exemplars.append(ex)
            if len(exemplars) >= 3:
                break

        methods_rotations = [
            ("explicit", "chain_rule", 2, "Use an exponential or circular composite function like e^{ax^2+b} or \\sin(ax+b)."),
            ("explicit", "product_rule", 3, "Multiply a polynomial power x^n by \\log_e(kx) or e^{kx} and ask for the derivative or tangent gradient."),
            ("explicit", "quotient_rule", 3, "Use a rational quotient with a linear/quadratic denominator and a trig, log_e, or exponential numerator."),
            ("explicit", "chain_rule + product_rule", 4, "Combine product and chain rules and ask for stationary point coordinates or tangent equation."),
            ("explicit", "chain_rule + quotient_rule", 4, "Differentiate a quotient involving a square root (ax+b)^{1/2} or composite circular function."),
            ("explicit", "power_and_linearity", 3, "Include negative or fractional powers of x with a parameter k or tangent/normal condition."),
        ]
        specialist_rotations = [
            ("implicit", "implicit_relation", 4, "Use a mixed polynomial/trig implicit curve F(x, y) = c and ask for dy/dx or tangent gradient."),
            ("explicit", "inverse_circular_trig", 3, "Differentiate a composite \\sin^{-1}(g(x)), \\cos^{-1}(g(x)), or \\tan^{-1}(g(x)) function."),
            ("parametric", "parametric_derivative", 4, "Define x(t) and y(t) using polynomials, trig, or e^t and find dy/dx in terms of t."),
            ("explicit", "variable_base_and_exponent", 4, "Use logarithmic differentiation on a variable base raised to a variable power u(x)^{v(x)}."),
        ]
        topic_rotations = {
            "functions_and_graphs": {
                "METHODS": [
                    ("explicit", "domain_and_range", 2, "Find the maximal domain and range of a square-root or truncus function."),
                    ("inverse", "inverse_function", 3, "Find the rule and domain of the inverse function f^{-1}(x)."),
                    ("explicit", "composite_function", 3, "Form a composite function f(g(x)) and state its domain or solve f(g(x)) = k."),
                    ("explicit", "asymptotes", 3, "State the vertical and horizontal asymptotes and intercepts of a hyperbola."),
                ],
                "SPECIALIST": [
                    ("explicit", "complex_numbers", 3, "Convert z = a + bi to polar r \\operatorname{cis}(\\theta) form or apply De Moivre's theorem."),
                    ("explicit", "partial_fractions", 4, "Resolve a proper rational function into partial fractions."),
                    ("explicit", "oblique_or_rational_function", 4, "Find the oblique and vertical asymptotes of a rational function."),
                    ("implicit_conic", "conic_sections", 4, "Find the centre, vertices, and asymptotes of a conic section."),
                ],
            },
            "exponentials_logs_and_trig": {
                "METHODS": [
                    ("exponential", "exponential_equations", 2, "Solve an exponential equation involving e^{kx} for an exact value using \\log_e."),
                    ("logarithmic", "logarithm_laws", 3, "Combine or solve a logarithmic equation using \\log_e laws."),
                    ("trigonometric", "circular_functions", 3, "State exact period, amplitude, and range of a circular function."),
                    ("trigonometric", "equation_solving", 3, "Solve a circular function equation over a radian domain such as [0, 2\\pi]."),
                ],
                "SPECIALIST": [
                    ("inverse_circular", "inverse_circular_trig", 3, "Evaluate or solve an equation involving \\arcsin, \\arccos, or \\arctan."),
                    ("trigonometric", "reciprocal_trig", 3, "Solve an equation involving \\sec, \\csc, or \\cot over a radian domain."),
                    ("trigonometric", "compound_or_double_angle", 4, "Apply a double-angle or compound-angle identity to solve an equation."),
                    ("trigonometric", "linear_trig_combination", 4, "Express a\\cos(x) + b\\sin(x) in R\\cos(x - \\alpha) form."),
                ],
            },
            "integration": {
                "METHODS": [
                    ("indefinite", "antiderivative", 2, "Find an antiderivative of a polynomial, e^{kx}, or circular function."),
                    ("definite", "definite_integral", 3, "Evaluate an exact definite integral over a closed interval."),
                    ("definite", "area_calculation", 3, "Find the exact area bounded by a curve and the x-axis."),
                    ("definite", "average_value", 3, "Calculate the exact average value of a function over [a, b]."),
                ],
                "SPECIALIST": [
                    ("indefinite", "integration_by_substitution", 4, "Evaluate an integral using u-substitution."),
                    ("indefinite", "integration_by_parts", 4, "Evaluate an integral such as \\int x e^{kx}\\,dx using integration by parts."),
                    ("definite", "inverse_circular_integral", 3, "Evaluate a definite integral yielding \\sin^{-1} or \\tan^{-1}."),
                    ("differential_equation", "differential_equation", 4, "Solve a separable first-order differential equation with an initial condition."),
                ],
            },
            "probability_and_statistics": {
                "METHODS": [
                    ("discrete", "binomial_distribution", 3, "Find E(X), Var(X), or an exact probability for X \\sim \\operatorname{Bi}(n, p)."),
                    ("continuous", "continuous_pdf", 3, "Find the normalising constant k for a continuous probability density function."),
                    ("continuous", "normal_distribution", 3, "Use symmetry or Z-scores for a normal random variable N(\\mu, \\sigma^2)."),
                    ("inferential", "statistical_inference", 3, "Compute a confidence interval for a population proportion p from \\hat{p}."),
                ],
                "SPECIALIST": [
                    ("discrete", "linear_combination_of_rvs", 3, "Find E(aX + bY) and Var(aX - bY) for independent random variables X and Y."),
                    ("inferential", "sample_mean_and_clt", 3, "Determine the distribution of the sample mean \\bar{X} using the Central Limit Theorem."),
                    ("inferential", "confidence_interval_for_mean", 4, "Construct a 95% confidence interval for the population mean \\mu."),
                    ("inferential", "hypothesis_testing", 4, "State H_0 and H_1 and evaluate a p-value for a hypothesis test."),
                ],
            },
            "logic_and_proof": {
                "METHODS": [
                    ("deductive_proof", "direct_proof", 2, "Prove a direct divisibility or parity statement for an integer n."),
                    ("deductive_proof", "mathematical_induction", 3, "Prove a sum formula by mathematical induction, evaluating the base case."),
                    ("deductive_proof", "proof_by_contrapositive", 3, "Prove an implication using the contrapositive with an odd integer n = 2k + 1."),
                    ("deductive_proof", "proof_by_contradiction", 4, "Prove a statement by contradiction, assuming the negation leads to a contradiction."),
                ],
                "SPECIALIST": [
                    ("deductive_proof", "mathematical_induction", 4, "Prove a formula by mathematical induction showing base case, inductive hypothesis, and step."),
                    ("deductive_proof", "proof_by_contrapositive", 3, "Prove a number-theory implication via the contrapositive."),
                    ("deductive_proof", "proof_by_contradiction", 4, "Prove irrationality or a divisibility impossibility by contradiction."),
                    ("deductive_proof", "pseudocode", 3, "Trace a short pseudocode loop testing divisibility or computing a partial sum."),
                ],
            },
            "vectors": {
                "METHODS": [
                    ("vector_3d", "vector_algebra", 2, "Add, subtract, or scale 3D vectors in i, j, k component form."),
                    ("vector_3d", "scalar_product_and_projection", 3, "Find the dot product of two 3D vectors or a scalar resolute."),
                    ("vector_3d", "vector_product", 3, "Find the cross product of two 3D vectors."),
                    ("vector_function", "vector_calculus", 3, "Differentiate a position vector r(t) to find velocity."),
                ],
                "SPECIALIST": [
                    ("vector_3d", "vector_product", 4, "Find the cross product of two 3D vectors and state it in component form."),
                    ("vector_3d", "lines_and_planes_3d", 4, "Find the Cartesian equation of a plane from a point and a normal vector."),
                    ("vector_function", "vector_calculus", 4, "Differentiate or integrate a position vector r(t) to find exact speed or position."),
                    ("vector_3d", "scalar_product_and_projection", 3, "Find the exact scalar resolute or orthogonal projection of one vector onto another."),
                ],
            },
        }
        if is_diff_topic:
            pool = specialist_rotations if requested_track == "SPECIALIST" else methods_rotations
        else:
            pool = topic_rotations[topic_mod.TOPIC_SLUG][requested_track]
        if wanted_skill:
            matching_slots = [s for s in pool if wanted_skill in s[1].lower()]
            if matching_slots:
                pool = matching_slots

        start_offset = random.randrange(len(pool))
        marks = 3
        question_text = ""
        question_latex = ""
        exact_answer_latex = ""
        matched_candidate = None

        for attempt in range(4):
            rel_hint, method_hint, target_marks, variety_cue = pool[
                (start_offset + attempt) % len(pool)
            ]
            track_scope_rule = topic_mod.build_track_instruction(requested_track, rel_hint, method_hint)
            assessment_rules = build_assessment_prompt_block(
                topic_mod.TOPIC_SLUG,
                str(locals().get("exam_type") or "EXAM_1"),
            )
            avoid_list = list(_RECENT_PROBLEMS)[-6:]
            avoid_line = (
                "Do NOT repeat any of these recent expressions: " + "; ".join(avoid_list)
                if avoid_list
                else ""
            )
            style_ref = (
                f"Style reference (invent completely new functions & numbers): {exemplars[attempt % len(exemplars)].get('question_text', '')}"
                if exemplars
                else ""
            )
            system_prompt = (
                "You are an expert Grade 12 VCE Mathematics teacher and exam writer.\n"
                "Always write natural logarithms as \\log_e(x) and exact values using surds, \\pi, and fractions.\n"
                f"{track_scope_rule}\n"
                f"{assessment_rules}\n"
                f"Variety requirement: {variety_cue}\n"
                f"{style_ref}\n"
                f"{avoid_line}\n"
                "Write ONLY ONE unsolved single-part question in <text> (1-2 sentences, inline math inside \\( ... \\)).\n"
                "Reply using ONLY <marks>, <text>, <latex>, and <answer> XML tags."
            )
            user_prompt = (
                f"Topic: {topic}\n"
                f"Track: {requested_track}\n"
                f"Relation: {rel_hint}\n"
                f"Method: {method_hint}\n"
                f"Marks: {target_marks}"
            )

            raw_output = await run_text_prompt(
                system_prompt=system_prompt,
                user_text=user_prompt,
                temperature=0.62 + (0.08 * attempt),
                max_tokens=260,
            )

            marks_raw = extract_tag(raw_output, "marks", str(target_marks))
            marks = int(re.sub(r"\D", "", marks_raw) or target_marks)

            question_text = extract_tag(raw_output, "text", "")
            question_text = re.sub(
                r"^(?:Q|Question)\s*\d+[\.:]\s*", "", question_text, flags=re.IGNORECASE
            ).strip()
            question_text = re.split(
                r"\b(?:Differentiating|Integrating|Replacing\s+x\s+by|Solution)\b[,:]?",
                question_text,
                maxsplit=1,
                flags=re.IGNORECASE,
            )[0].strip()

            if (
                "question prompt with any inline math" in question_text.lower()
                or MULTI_PART_RE.search(question_text)
                or MULTI_PART_RE.search(raw_output)
                or not question_text
                or not QUESTION_ACTION_RE.search(question_text)
            ):
                continue

            question_latex = _strip_delimiters(extract_tag(raw_output, "latex"))
            exact_answer_latex = _strip_delimiters(extract_tag(raw_output, "answer"))

            if board_id == "VCE":
                question_text = normalize_vce_log_notation(question_text)
                question_latex = normalize_vce_log_notation(question_latex)
                exact_answer_latex = normalize_vce_log_notation(exact_answer_latex)

            inline_matches = [
                _strip_delimiters(a or b)
                for a, b in re.findall(
                    r"\\\((.*?)\\\)|\$([^$]+)\$", question_text, flags=re.DOTALL
                )
                if (a or b).strip() and not _leaks_answer(a or b, exact_answer_latex)
            ]

            if _leaks_answer(question_latex, exact_answer_latex):
                question_latex = inline_matches[0] if inline_matches else ""

            is_trivial_token = bool(
                re.fullmatch(
                    r"[a-zA-Z](?:\s*=\s*[-+0-9./\\pi]+)?", (question_latex or "").strip()
                )
            )
            if is_trivial_token:
                curve_cands = [
                    c
                    for c in inline_matches
                    if not re.fullmatch(r"[a-zA-Z](?:\s*=\s*[-+0-9./\\pi]+)?", c)
                    and len(c) >= 4
                ]
                if curve_cands:
                    question_latex = curve_cands[0]

            if not question_latex and inline_matches:
                question_latex = inline_matches[0]

            if not question_latex or not exact_answer_latex:
                continue

            if not _is_mathematically_sound(question_text, question_latex):
                continue

            cls = topic_mod.classify(question_text, question_latex, exact_answer_latex)
            print(
                f"[GEN] topic={topic_mod.TOPIC_SLUG} attempt={attempt + 1} got_track={cls.track} "
                f"skill={cls.rule_composition} latex={question_latex}",
                flush=True,
            )
            if cls.track != requested_track:
                continue
            marks = cls.marks
            if re.search(r"\bsolve\b", question_text, flags=re.IGNORECASE):
                eq_check = verify_equation_answer(
                    equation_latex=question_latex,
                    model_answer_latex=exact_answer_latex,
                    topic_slug=topic_mod.TOPIC_SLUG,
                )
                if eq_check is not None:
                    exact_answer_latex = eq_check.verified_answer_latex

            if is_diff_topic:
                show_m = re.search(
                    r"show\s+that\s+\\\(\s*(?:\\frac\{dy\}\{dx\}|f'\(x\)|y')\s*=\s*(.*?)\\\)",
                    question_text,
                    flags=re.IGNORECASE | re.DOTALL,
                )
                if show_m:
                    sym_ref = solve_reference_latex(question_latex, "DIFFERENTIATION")
                    s_rhs = parse_sympy(show_m.group(1))
                    t_rhs = parse_sympy(sym_ref) if sym_ref else None
                    if s_rhs is not None and t_rhs is not None:
                        try:
                            if sp.simplify(s_rhs - t_rhs) != 0:
                                continue
                        except Exception:
                            pass

            if _norm_math(question_latex) in _RECENT_PROBLEMS:
                continue

            matched_candidate = (marks, question_text, question_latex, exact_answer_latex)
            break

        if matched_candidate:
            marks, question_text, question_latex, exact_answer_latex = matched_candidate
        elif exemplars:
            fb = exemplars[0]
            question_text = fb.get("question_text", question_text)
            question_latex = _strip_delimiters(fb.get("question_latex", ""))
            exact_answer_latex = _strip_delimiters(fb.get("exact_answer_latex", ""))
        else:
            raise ValueError(
                f"Could not generate a valid {requested_track} question after 4 attempts."
            )

        pure_deriv_ask = bool(
            re.search(
                r"\b(?:differentiate|derivative|gradient\s+function|dy/dx|f'\(x\))\b",
                question_text,
                flags=re.IGNORECASE,
            )
        )
        has_followup_solve = bool(
            re.search(
                r"\b(?:at|where|when|point|coordinate|tangent|normal|stationary|turning|maximum|minimum|show|prove)\b|x\s*=",
                question_text,
                flags=re.IGNORECASE,
            )
        )
        if is_diff_topic and question_latex and pure_deriv_ask and not has_followup_solve:
            sympy_ans = solve_reference_latex(question_latex, "DIFFERENTIATION")
            if sympy_ans:
                exact_answer_latex = sympy_ans

        vcaa_steps = locals().get("vcaa_steps") or []
        _RECENT_PROBLEMS.append(_norm_math(question_latex))
        generated = GeneratedQuestion(
            board=board_id,
            topic=topic,
            exam_type=exam_type,
            marks=marks,
            question_text=question_text,
            question_latex=question_latex,
            exact_answer_latex=exact_answer_latex,
            diagram_path="",
            vcaa_steps=vcaa_steps,
        )
        if (test_id or "").strip() and int(question_index if question_index is not None else -1) >= 0:
            saved = history_db.save_test_question(
                test_id or "",
                int(question_index),
                generated.model_dump(),
                session_id=session_id or "",
            )
            if saved is None:
                raise HTTPException(
                    status_code=409,
                    detail="This test has already been attempted.",
                )
        return generated
    except HTTPException:
        # Preserve test-paper errors (404 / 409) instead of turning them into
        # an opaque 500 response.
        raise
    except Exception as exc:
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=str(exc))


def filter_hint_steps(steps: list[str]) -> list[str]:
    """Turn worked steps into non-spoiler coaching nudges without computed results."""
    spoiler_prefixes = (
        "answer —",
        "answer:",
        "isolate ",
        "evaluate bounds —",
        "simplify —",
    )
    hints: list[str] = []
    for raw in steps:
        text = str(raw or "").strip()
        low = text.lower()
        if not text or low.startswith(spoiler_prefixes):
            continue
        if " — " in text:
            label, body = text.split(" — ", 1)
        else:
            label, body = "Hint", text
        # Drop computed result clauses after a colon or "This gives ..."
        nudge = re.split(r":\s*\\\(|(?:\.\s*)?This gives\s+\\\(", body, maxsplit=1)[0].strip()
        nudge = nudge.rstrip(" .:")
        if not nudge:
            continue
        hints.append(f"{label.strip()} — {nudge}.")
    return hints


@router.post("/vcaa-worked-solution")
async def generate_worked_solution(
    topic: str = Form("differentiation"),
    exam_type: str = Form("Exam 1 (Tech-Free)"),
    question_text: str = Form(""),
    question_latex: str = Form(""),
    exact_answer_latex: str = Form(""),
    hints_only: bool = Form(False),
) -> dict:
    """Workflow 2: Return VCAA step-by-step worked solution for the right-hand pane."""
    slug = get_topic_module(topic).TOPIC_SLUG
    sympy_steps: list[str] = []
    verified_ans = (exact_answer_latex or "").strip()

    resolved = resolve_vcaa_worked_solution(
        question_latex=question_latex,
        question_text=question_text,
        model_answer_latex=verified_ans,
        topic_slug=slug,
    )
    if resolved is not None:
        sympy_steps = list(resolved.vcaa_steps)
        verified_ans = resolved.verified_answer_latex

    if sympy_steps:
        out_steps = filter_hint_steps(sympy_steps) if hints_only else sympy_steps
        return {
            "topic": slug,
            "exact_answer_latex": "" if hints_only else verified_ans,
            "steps": out_steps,
            "source": "sympy_vcaa",
        }

    sys_prompt = (
        "You are a Grade 12 VCE Mathematics teacher writing concise VCAA marking steps.\n"
        f"{build_assessment_prompt_block(slug, exam_type)}\n"
        "Output numbered lines using 'Label — explanation' format (e.g. Setup — ..., Method — ..., Simplification — ..., Answer — ...). "
        "Wrap inline math in \\( ... \\)."
    )
    user_prompt = (
        f"Question: {question_text}\n"
        f"Expression: {question_latex}\n"
        f"Exact answer: {verified_ans}"
    )
    raw = await run_text_prompt(sys_prompt, user_prompt, temperature=0.1, max_tokens=320)
    lines = [
        re.sub(r"^\s*\d+[.)]\s*", "", line).strip()
        for line in (raw or "").splitlines()
        if line.strip()
    ]
    out_lines = filter_hint_steps(lines) if hints_only else lines
    return {
        "topic": slug,
        "exact_answer_latex": "" if hints_only else verified_ans,
        "steps": out_lines,
        "source": "model_vcaa",
    }
