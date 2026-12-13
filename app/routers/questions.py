import re
import traceback
from fastapi import APIRouter, Form, HTTPException
from app.curriculum_profiles import get_board_profile
from app.schemas import GeneratedQuestion
from app.services.bank_retriever import load_exemplars
from app.services.llm_client import run_text_prompt
from app.utils.xml_parser import extract_tag

router = APIRouter(tags=["Questions"])

TEACHER_GEN_PROMPT = r"""
You are an expert Grade 12 Mathematics teacher and exam writer for {board_name}.
Write ONE brand-new, original practice question matching the exact syllabus depth,
mark value, and style of the curriculum.

Write ONLY the unsolved question prompt in <text> (1-2 sentences, ending with what the student must find or show; do NOT include the differentiation steps or final answer in <text>).

Board Notation Rules:
{notation_rules}

Pedagogy & Exam Style:
{pedagogy_notes}

{exemplar_block}

Reply using ONLY these exact XML tags (no JSON, no markdown):
<marks>3</marks>
<text>Question prompt with any inline math wrapped in \( ... \)</text>
<latex>ONLY the given mathematical function, integral, or equation to solve in clean LaTeX</latex>
<answer>Exact final answer in clean LaTeX</answer>
"""
def _norm_math(expr: str) -> str:
    """Normalize LaTeX spacing and delimiters for topic-agnostic equality checks."""
    return re.sub(r"\s+", "", _strip_delimiters(expr)).lower()

def _leaks_answer(candidate_latex: str, answer_latex: str) -> bool:
    """Return True if candidate_latex equals the full answer or any sub-part of it."""
    cand = _norm_math(candidate_latex)
    ans = _norm_math(answer_latex)
    if not cand or not ans:
        return False
    if cand == ans or (len(cand) >= 4 and cand in ans):
        return True
    # Split multi-part answers (e.g. separated by ';', ',', or '\text{and}')
    parts = [p for p in re.split(r";|,|\\text\{and\}|\\quad", ans) if len(p) >= 4]
    return cand in parts

def _strip_delimiters(expr: str) -> str:
    cleaned = re.sub(r"\\\(|\\\)|\\\[|\\\]|\$\$|\$", "", expr or "")
    return cleaned.strip()

@router.post("/generate-question", response_model=GeneratedQuestion)
async def generate_practice_question(
    board: str = Form("VCE"),
    topic: str = Form("Differentiation"),
    exam_type: str = Form("Exam 1 (Tech-Free)"),
    difficulty: str = Form("Medium"),
) -> GeneratedQuestion:
    """Generate a syllabus-aligned practice question without dropping missing <latex> tags."""
    try:
        board_id = board.upper()
        profile = get_board_profile(board_id)

        exemplars = [
            ex
            for ex in load_exemplars(
                board=board_id, topic=topic, exam_type=exam_type, limit=8
            )
            if not re.search(
                r"\b(?:Differentiating|Integrating|Replacing\s+x\s+by)\b",
                ex.get("question_text", ""),
                flags=re.IGNORECASE,
            )
        ][:3]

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

        system_prompt = TEACHER_GEN_PROMPT.format(
            board_name=profile.display_name,
            notation_rules=profile.notation_rules,
            pedagogy_notes=profile.pedagogy_notes,
            exemplar_block=exemplar_block,
        )
        user_prompt = (
            f"Topic: {topic}\n"
            f"Exam Format / Style: {exam_type}\n"
            f"Difficulty: {difficulty}"
        )

        marks = 3
        question_text = ""
        question_latex = ""
        exact_answer_latex = ""

        for attempt in range(2):
            raw_output = await run_text_prompt(
                system_prompt=system_prompt,
                user_text=user_prompt,
                temperature=0.7 + (0.15 * attempt),
                max_tokens=1000,
            )
            marks_raw = extract_tag(raw_output, "marks", "3")
            marks = int(re.sub(r"\D", "", marks_raw) or 3)
            question_text = extract_tag(
                raw_output, "text", f"Solve the following {profile.board_id} problem:"
            )
            question_text = re.sub(
                r"^(?:Q|Question)\s*\d+[\.:]\s*", "", question_text, flags=re.IGNORECASE
            ).strip()
            question_text = re.split(
                r"\b(?:Differentiating|Integrating|Replacing\s+x\s+by|Solution)\b[,:]?",
                question_text,
                maxsplit=1,
                flags=re.IGNORECASE,
            )[0].strip()

            question_latex = _strip_delimiters(extract_tag(raw_output, "latex"))
            exact_answer_latex = _strip_delimiters(extract_tag(raw_output, "answer"))
            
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
            if question_latex or has_inline_math:
                break

            if not question_latex:
                inline_exprs = re.findall(
                    r"\\\((.*?)\\\)|\$([^$]+)\$", question_text, flags=re.DOTALL
                )
                flat = [a or b for a, b in inline_exprs if (a or b).strip()]
                if flat:
                    question_latex = _strip_delimiters(flat[-1])

            if question_latex:
                break

        if not question_latex and exemplars:
            fallback = exemplars[0]
            question_text = fallback.get("question_text", question_text)
            question_latex = _strip_delimiters(fallback.get("question_latex", ""))
            exact_answer_latex = _strip_delimiters(fallback.get("exact_answer_latex", ""))

        if not question_latex:
            raise ValueError("Model did not return a valid mathematical expression.")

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
