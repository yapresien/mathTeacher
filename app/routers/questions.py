import re
import traceback
from fastapi import APIRouter, Form, HTTPException
from app.curriculum_profiles import get_board_profile
from app.schemas import GeneratedQuestion
from app.services.bank_retriever import load_exemplars
from app.services.llm_client import run_text_prompt
import sympy as sp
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
    # Strip trailing textbook equation tags like ". (1.1)" or "(2.4)"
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
        requested_track = track.upper() if track.upper() in {"METHODS", "SPECIALIST"} else "METHODS"
        is_diff_topic = bool(diff_topic.TOPIC_FILTER_RE.search(topic))
        profile = get_board_profile(board_id)

        raw_exemplars = load_exemplars(
            board=board_id, topic=topic, exam_type=exam_type, limit=16
        )
        exemplars = []
        for ex in raw_exemplars:
            q_t = ex.get("question_text", "")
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

        diagram_ex = next(
            (
                ex
                for ex in exemplars
                if ex.get("diagram_path") and ex.get("diagram_verified") is True
            ),
            None,
        )
        if diagram_ex:
            return GeneratedQuestion(
                board=board_id,
                topic=diagram_ex.get("topic", topic),
                exam_type=diagram_ex.get("question_style", exam_type),
                marks=int(diagram_ex.get("marks", 3)),
                question_text=diagram_ex.get("question_text", ""),
                question_latex=_strip_delimiters(diagram_ex.get("question_latex", "")),
                exact_answer_latex=_strip_delimiters(diagram_ex.get("exact_answer_latex", "")),
                diagram_path=diagram_ex.get("diagram_path", ""),
            )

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

        track_scope_rule = (
            diff_topic.METHODS_SCOPE_RULE
            if (is_diff_topic and requested_track == "METHODS")
            else f"{requested_track} scope: extended {topic.lower()} rules permitted."
        )

        system_prompt = TEACHER_GEN_PROMPT.format(
            board_name=profile.display_name,
            track_scope_rule=track_scope_rule,
            notation_rules=profile.notation_rules,
            pedagogy_notes=profile.pedagogy_notes,
            exemplar_block=exemplar_block,
        )
        user_prompt = (
            f"Topic: {topic}\n"
            f"Track: {requested_track}\n"
            f"Exam Format / Style: {exam_type}\n"
            f"Difficulty: {difficulty}"
        )

        marks = 3
        question_text = ""
        question_latex = ""
        exact_answer_latex = ""
        last_valid_candidate = None

        for attempt in range(4):
            raw_output = await run_text_prompt(
                system_prompt=system_prompt,
                user_text=user_prompt,
                temperature=0.65 + (0.1 * attempt),
                max_tokens=1000,
            )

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

            # Reject theorem definitions or incomplete sentences with no question/action verb
            if "question prompt with any inline math" in question_text.lower():
                continue
            if not question_text or not QUESTION_ACTION_RE.search(question_text):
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
                inline_exprs = re.findall(
                    r"\\\((.*?)\\\)|\$([^$]+)\$", question_text, flags=re.DOTALL
                )
                given_candidates = [
                    _strip_delimiters(a or b)
                    for a, b in inline_exprs
                    if (a or b).strip() and not _leaks_answer(a or b, exact_answer_latex)
                ]
                if given_candidates:
                    question_latex = given_candidates[0]

            if not question_latex or not exact_answer_latex:
                continue

            last_valid_candidate = (marks, question_text, question_latex, exact_answer_latex)

            # Enforce METHODS vs SPECIALIST boundary & verify Show-That derivatives with SymPy
            if is_diff_topic:
                cls = diff_topic.classify(question_text, question_latex, exact_answer_latex)
                if cls.track != requested_track:
                    continue
                marks = cls.marks
                show_m = re.search(
                    r"show\s+that\s+\\\(\s*(?:\\frac\{dy\}\{dx\}|f\'\(x\)|y\')\s*=\s*(.*?)\\\)",
                    question_text,
                    flags=re.IGNORECASE | re.DOTALL,
                )
                if show_m and question_latex:
                    sym_ref = solve_reference_latex(question_latex, "DIFFERENTIATION")
                    s_rhs = parse_sympy(show_m.group(1))
                    t_rhs = parse_sympy(sym_ref) if sym_ref else None
                    if s_rhs is not None and t_rhs is not None:
                        try:
                            if sp.simplify(s_rhs - t_rhs) != 0:
                                continue
                        except Exception:
                            pass

            break

        else:
            if last_valid_candidate:
                marks, question_text, question_latex, exact_answer_latex = last_valid_candidate
            elif exemplars:
                fallback = exemplars[0]
                question_text = fallback.get("question_text", question_text)
                question_latex = _strip_delimiters(fallback.get("question_latex", ""))
                exact_answer_latex = _strip_delimiters(fallback.get("exact_answer_latex", ""))

        has_inline_math = bool(re.search(r"\\\(.*?\\\)|\$[^$]+\$", question_text))
        if not question_latex and not has_inline_math:
            raise ValueError("Model did not return a valid mathematical expression.")

        # Verify explicit derivative answers with SymPy when no evaluation point is asked
        pure_deriv_ask = bool(re.search(r"\b(?:differentiate|derivative|gradient\s+function|dy/dx|f'\(x\))\b", question_text, flags=re.IGNORECASE))
        has_followup_solve = bool(re.search(r"\b(?:at|where|when|point|coordinate|tangent|normal|stationary|turning|maximum|minimum|show|prove)\b|x\s*=", question_text, flags=re.IGNORECASE))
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