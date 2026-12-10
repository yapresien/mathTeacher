import asyncio
import json
from typing import AsyncGenerator, List, Optional
from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from fastapi.responses import StreamingResponse
from app.prompts import OCR_PROMPT, SOLVE_AND_HINT_PROMPT, WORKED_SOLUTION_PROMPT
from app.schemas import WorkedSolutionResponse, WorkedStep
from app.services.llm_client import run_text_prompt, run_vision_prompt
from app.services.math_validator import check_final, evaluate_steps
from app.utils.image_ops import optimize_image_for_vlm
from app.utils.xml_parser import extract_all_tags, extract_tag

router = APIRouter(tags=["Validation"])


def _format_sse(event_type: str, payload: dict) -> str:
    """Format a dictionary payload as a Server-Sent Events (SSE) message block."""
    return f"event: {event_type}\ndata: {json.dumps(payload)}\n\n"


@router.post("/validate-stream")
async def validate_stream(
    image: UploadFile = File(...),
    curriculum: str = Form("VCE"),
    ground_truth_latex: Optional[str] = Form(None),
) -> StreamingResponse:
    """Stream 3-stage handwriting OCR, SymPy step verification, and tutor verdict via SSE."""
    raw_bytes = await image.read()

    async def event_generator() -> AsyncGenerator[str, None]:
        try:
            # -------------------------------------------------
            # PART 1: Image Optimization + Vision OCR -> XML
            # -------------------------------------------------
            yield _format_sse(
                "status",
                {"step": 1, "total": 3, "message": "Part 1/3: Transcribing handwriting to LaTeX..."},
            )
            b64_img = await asyncio.to_thread(optimize_image_for_vlm, raw_bytes)

            ocr_raw = await run_vision_prompt(
                system_prompt=OCR_PROMPT,
                user_text="Transcribe the problem and each handwritten line.",
                b64_image=b64_img,
                max_tokens=600,
            )

            student_steps = extract_all_tags(ocr_raw, "step")
            final_answer = extract_tag(ocr_raw, "final")
            if not final_answer and student_steps:
                final_answer = student_steps[-1]

            ocr_data = {
                "problem_type": extract_tag(ocr_raw, "type", "SIMPLIFICATION").upper(),
                "unsolved_problem_latex": extract_tag(ocr_raw, "problem"),
                "student_steps_latex": student_steps,
                "final_answer_latex": final_answer,
            }
            yield _format_sse("part1_ocr", ocr_data)

            # -------------------------------------------------
            # PART 2: Deterministic SymPy Step Verification
            # -------------------------------------------------
            yield _format_sse(
                "status",
                {"step": 2, "total": 3, "message": "Part 2/3: Checking calculus steps with SymPy..."},
            )
            steps_eval = evaluate_steps(
                steps=ocr_data["student_steps_latex"],
                problem_type=ocr_data["problem_type"],
            )
            yield _format_sse(
                "part2_steps",
                {"step_by_step": [step.model_dump() for step in steps_eval]},
            )

            # -------------------------------------------------
            # PART 3: Reference Answer + Targeted Tutor Hint
            # -------------------------------------------------
            yield _format_sse(
                "status",
                {"step": 3, "total": 3, "message": "Part 3/3: Verifying final answer & generating tutor hint..."},
            )
            hint_prompt_input = (
                f"Curriculum: {curriculum}\n"
                f"Problem: {ocr_data['unsolved_problem_latex']}\n"
                f"Student steps: {ocr_data['student_steps_latex']}\n"
                f"Student final: {ocr_data['final_answer_latex']}"
            )
            hint_raw = await run_text_prompt(
                system_prompt=SOLVE_AND_HINT_PROMPT,
                user_text=hint_prompt_input,
                temperature=0.1,
                max_tokens=400,
            )

            # Prefer verified ground_truth_latex from Question Generator if supplied
            ref_ans = (ground_truth_latex or "").strip() or extract_tag(hint_raw, "answer")
            tutor_hint = extract_tag(
                hint_raw, "hint", "Check your algebraic and calculus steps carefully."
            )

            is_correct, summary = check_final(
                student_latex=ocr_data["final_answer_latex"],
                target_latex=ref_ans,
                curriculum=curriculum,
            )

            yield _format_sse(
                "part3_verdict",
                {
                    "final_answer_correct": is_correct,
                    "overall_feedback": summary,
                    "reference_solution_latex": ref_ans,
                    "targeted_hint": tutor_hint,
                },
            )

        except Exception as exc:
            yield _format_sse("error", {"message": str(exc)})

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.post("/worked-solution", response_model=WorkedSolutionResponse)
async def get_worked_solution(
    problem_latex: str = Form(...),
    curriculum: str = Form("VCE"),
) -> WorkedSolutionResponse:
    """Generate a step-by-step worked solution on demand."""
    try:
        raw_output = await run_text_prompt(
            system_prompt=WORKED_SOLUTION_PROMPT,
            user_text=f"Curriculum: {curriculum}. Problem: {problem_latex}",
            temperature=0.1,
            max_tokens=800,
        )

        blocks = extract_all_tags(raw_output, "worked_step") or extract_all_tags(
            raw_output, "step"
        )
        steps: List[WorkedStep] = []
        for idx, block in enumerate(blocks):
            explanation = (
                extract_tag(block, "exp")
                or extract_tag(block, "explanation")
                or f"Step {idx + 1}"
            )
            latex = extract_tag(block, "latex") or block
            if latex:
                steps.append(WorkedStep(explanation=explanation, latex=latex))

        return WorkedSolutionResponse(worked_solution=steps)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))
