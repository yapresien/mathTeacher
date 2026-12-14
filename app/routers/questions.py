import re
import traceback
from fastapi import APIRouter, Form, HTTPException
import sympy as sp
from app.curriculum_profiles import get_board_profile
from app.schemas import GeneratedQuestion
from app.services.bank_retriever import load_exemplars
from app.services.llm_client import run_text_prompt
from app.services.math_validator import parse_sympy, solve_reference_latex
from app.utils.xml_parser import extract_tag
from training.topics import differentiation as diff_topic
from training.topics.base import normalize_vce_log_notation

router = APIRouter(tags=["Questions"])

TEACHER_GEN_PROMPT = r"""
You are an expert Grade 12 Mathematics teacher and exam writer for {board_name}.
Write ONE brand-new, original practice question matching the exact syllabus depth,
mark value, and style of the curriculum.

Write ONLY the unsolved question prompt in <text> (1-2 sentences, ending with what the student must find or show; do NOT include the differentiation steps or final answer in <text>).

Track & Scope Rules:
{track_scope_rule}

Board Notation Rules:
{notation_rules}

Pedagogy & Exam Style:
{pedagogy_notes}

{exemplar_block}

Reply using ONLY these exact XML tags (no JSON, no markdown):
<marks>3</marks>
<text>Differentiate \( f(x) = e^{{2x}} \sin(3x) \) with respect to \( x \).</text>
<latex>f(x) = e^{{2x}} \sin(3x)</latex>
<answer>f'(x) = e^{{2x}}(2\sin(3x) + 3\cos(3x))</answer>

CRITICAL: Write a brand-new math problem inside <text>, <latex>, and <answer>. Never repeat the example above.
"""

QUESTION_ACTION_RE = re.compile(
    r"\b(?:find|show|prove|differentiate|determine|calculate|evaluate|state|verify|obtain|deduce|hence|express)\b|\?",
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

@router.post("/generate-question", response_model=GeneratedQuestion)
async def generate_practice_question(
    board: str = Form("VCE"),
    topic: str = Form("Differentiation"),
    track: str = Form("METHODS"),
    exam_type: str = Form("Exam 1 (Tech-Free)"),
    difficulty: str = Form("Medium"),
) -> GeneratedQuestion:
    """Generate a syllabus-aligned question enforcing METHODS vs SPECIALIST boundaries."""
    try:
        board_id = board.upper()
        requested_track = (
            track.upper() if track.upper() in {"METHODS", "SPECIALIST"} else "METHODS"
        )
        is_diff_topic = bool(diff_topic.TOPIC_FILTER_RE.search(topic))
        profile = get_board_profile(board_id)
        from app.config import REASONING_MODEL
        print(f"[GEN] model={REASONING_MODEL} board={board_id} topic={topic} track={requested_track} exam={exam_type}", flush=True)

        raw_exemplars = load_exemplars(
            board=board_id, topic=topic, exam_type=exam_type, limit=24
        )
        exemplars = []
        for ex in raw_exemplars:
            q_t = ex.get("question_text", "")
            if not QUESTION_ACTION_RE.search(q_t):
                continue
            if re.search(
                r"\b(?:Differentiating|Integrating|Replacing\s+x\s+by)\b",
                q_t,
                flags=re.IGNORECASE,
            ):
                continue
            if is_diff_topic:
                ex_cls = diff_topic.classify(
                    q_t,
                    ex.get("question_latex", ""),
                    ex.get("exact_answer_latex", ""),
                )
                if ex_cls.track != requested_track:
                    continue
            exemplars.append(ex)
            if len(exemplars) >= 3:
                break

        if exemplars:
            examples_text = "\n\n".join(
                f"Textbook Example {i + 1} ({ex.get('sub_skill', '')}):\n"
                f"Prompt: {ex.get('question_text')}\n"
                f"Math: {ex.get('question_latex')}\n"
                f"Answer: {ex.get('exact_answer_latex')}"
                for i, ex in enumerate(exemplars)
            )
            exemplar_block = (
                "Reference Textbook Examples (use these as structural & difficulty templates, "
                "but invent NEW functions, numbers, and wording so the student gets a fresh problem):\n"
                f"{examples_text}"
            )
        else:
            exemplar_block = "Create an authentic exam-standard problem for this topic."

        specialist_rotations = [
            ("implicit", "implicit_relation"),
            ("explicit", "inverse_circular_trig"),
            ("parametric", "parametric_derivative"),
            ("explicit", "variable_base_and_exponent"),
        ]

        marks = 3
        question_text = ""
        question_latex = ""
        exact_answer_latex = ""
        matched_candidate = None

        for attempt in range(4):
            rel_hint, method_hint = (
                specialist_rotations[attempt % len(specialist_rotations)]
                if (is_diff_topic and requested_track == "SPECIALIST")
                else ("explicit", "")
            )
            track_scope_rule = (
                diff_topic.build_track_instruction(requested_track, rel_hint, method_hint)
                if is_diff_topic
                else f"{requested_track} scope: extended {topic.lower()} rules permitted."
            )
            system_prompt = (
                "You are an expert Grade 12 Mathematics teacher and exam writer.\n"
                "Always write natural logarithms as \\log_e(x) and exact values using surds, \\pi, and fractions.\n"
                f"{track_scope_rule}\n"
                "Write ONLY the unsolved question prompt in <text> (1-2 sentences, inline math inside \\( ... \\)).\n"
                "Reply using ONLY <marks>, <text>, <latex>, and <answer> XML tags."
            )
            user_prompt = (
                f"Topic: {topic}\n"
                f"Track: {requested_track}\n"
                f"Relation: {rel_hint}\n"
                f"Method: {method_hint or 'chain_rule + product_rule'}\n"
                "Marks: 4"
            )

            raw_output = await run_text_prompt(
                system_prompt=system_prompt,
                user_text=user_prompt,
                temperature=0.35 + (0.08 * attempt),
                max_tokens=900,
            )

            print(f"[GEN-RAW] attempt={attempt+1} len={len(raw_output)} raw={raw_output[:200]!r}", flush=True)
            marks_raw = extract_tag(raw_output, "marks", "3")
            marks = int(re.sub(r"\D", "", marks_raw) or 3)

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

            if "question prompt with any inline math" in question_text.lower():
                continue
            if not question_text or not QUESTION_ACTION_RE.search(question_text):
                print(f"[GEN-TEXT-SKIP] attempt={attempt+1} raw={raw_output[:160]!r}", flush=True)
                continue

            question_latex = _strip_delimiters(extract_tag(raw_output, "latex"))
            exact_answer_latex = _strip_delimiters(extract_tag(raw_output, "answer"))

            if board_id == "VCE":
                question_text = normalize_vce_log_notation(question_text)
                question_latex = normalize_vce_log_notation(question_latex)
                exact_answer_latex = normalize_vce_log_notation(exact_answer_latex)

            if _leaks_answer(question_latex, exact_answer_latex):
                inline_exprs = re.findall(
                    r"\\\((.*?)\\\)|\$([^$]+)\$", question_text, flags=re.DOTALL
                )
                given_candidates = [
                    _strip_delimiters(a or b)
                    for a, b in inline_exprs
                    if (a or b).strip() and not _leaks_answer(a or b, exact_answer_latex)
                ]
                question_latex = given_candidates[0] if given_candidates else ""

            has_inline_math = bool(re.search(r"\\\(.*?\\\)|\$[^$]+\$", question_text))
            if not question_latex and has_inline_math:
                for a, b in re.findall(
                    r"\\\((.*?)\\\)|\$([^$]+)\$", question_text, flags=re.DOTALL
                ):
                    cand = _strip_delimiters(a or b)
                    if cand and not _leaks_answer(cand, exact_answer_latex):
                        question_latex = cand
                        break

            if not question_latex or not exact_answer_latex:
                print(f"[GEN-SKIP] attempt={attempt+1} q_latex={question_latex!r} ans={exact_answer_latex!r} raw={raw_output[:160]!r}")
                continue

            if is_diff_topic:
                cls = diff_topic.classify(question_text, question_latex, exact_answer_latex)
                print(
                    f"[GEN] attempt={attempt + 1} got_track={cls.track} "
                    f"reasons={cls.promoted_reasons} latex={question_latex}", flush=True
                )
                if cls.track != requested_track:
                    continue
                marks = cls.marks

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

            matched_candidate = (marks, question_text, question_latex, exact_answer_latex)
            break

        if matched_candidate:
            marks, question_text, question_latex, exact_answer_latex = matched_candidate
        elif exemplars:
            valid_fb = None
            for fb in exemplars:
                fb_t = fb.get("question_text", "")
                fb_l = _strip_delimiters(fb.get("question_latex", ""))
                fb_a = _strip_delimiters(fb.get("exact_answer_latex", ""))
                if is_diff_topic and diff_topic.classify(fb_t, fb_l, fb_a).track != requested_track:
                    continue
                valid_fb = (fb_t, fb_l, fb_a)
                break
            if not valid_fb:
                raise ValueError(f"Could not generate a valid {requested_track} question after 4 attempts.")
            question_text, question_latex, exact_answer_latex = valid_fb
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

        return GeneratedQuestion(
            board=board_id,
            topic=topic,
            exam_type=exam_type,
            marks=marks,
            question_text=question_text,
            question_latex=question_latex,
            exact_answer_latex=exact_answer_latex,
            diagram_path="",
        )
    except Exception as exc:
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=str(exc))
