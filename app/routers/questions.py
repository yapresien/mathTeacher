import re
from fastapi import APIRouter, Form, HTTPException
from app.prompts import QUESTION_GEN_PROMPT
from app.schemas import GeneratedQuestion
from app.services.llm_client import run_text_prompt
from app.utils.xml_parser import extract_tag

router = APIRouter(tags=["Questions"])


@router.post("/generate-question", response_model=GeneratedQuestion)
async def generate_vce_question(
    topic: str = Form("Differentiation (Chain, Product & Quotient Rules)"),
    exam_type: str = Form("Exam 1 (Tech-Free)"),
    difficulty: str = Form("Medium"),
) -> GeneratedQuestion:
    """Generate an original VCAA VCE Mathematical Methods exam-style practice question."""
    try:
        user_prompt = (
            f"Topic: {topic}\n"
            f"Exam Format: {exam_type}\n"
            f"Difficulty: {difficulty}"
        )
        raw_output = await run_text_prompt(
            system_prompt=QUESTION_GEN_PROMPT,
            user_text=user_prompt,
            temperature=0.7,
            max_tokens=1200,
        )

        marks_raw = extract_tag(raw_output, "marks", "3")
        marks = int(re.sub(r"\D", "", marks_raw) or 3)

        question_text = extract_tag(
            raw_output, "text", "Solve the following VCE Mathematical Methods problem:"
        )
        question_latex = extract_tag(raw_output, "latex")
        exact_answer_latex = extract_tag(raw_output, "answer")

        if not question_latex:
            raise ValueError("Model did not return a valid mathematical expression.")

        return GeneratedQuestion(
            topic=topic,
            exam_type=exam_type,
            marks=marks,
            question_text=question_text,
            question_latex=question_latex,
            exact_answer_latex=exact_answer_latex,
        )
    except Exception as exc:
        import traceback
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=str(exc))

