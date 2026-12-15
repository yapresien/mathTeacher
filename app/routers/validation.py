import asyncio
import io
from PIL import Image, ImageOps

def _has_handwritten_ink(raw_bytes: bytes, min_dark_pixels: int = 80) -> bool:
    try:
        img = ImageOps.grayscale(Image.open(io.BytesIO(raw_bytes)))
        # Count pixels darker than off-white paper (#f9f7f2 -> luma ~247; ink < 190)
        dark = sum(1 for px in img.getdata() if px < 190)
        return dark >= min_dark_pixels
    except Exception:
        return True

import json
from typing import AsyncGenerator, List, Optional
from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from fastapi.responses import StreamingResponse
from app.prompts import OCR_PROMPT, WORKED_SOLUTION_PROMPT
from app.schemas import WorkedSolutionResponse, WorkedStep
from app.services.llm_client import run_text_prompt, run_vision_prompt
from app.services.math_validator import (
    check_final,
    evaluate_steps,
    normalize_latex,
    solve_reference_latex,
)
from app.utils.image_ops import optimize_image_for_vlm
from app.services.history_db import save_submission
from app.utils.xml_parser import extract_all_tags, extract_tag
from training.topics import differentiation as diff_topic

router = APIRouter(tags=["Validation"])

GROUNDED_HINT_PROMPT = r"""
You are an experienced Grade 12 VCE mathematics teacher reviewing a student's handwritten solution.
Agree strictly with the SymPy-verified reference answer below and wrap math in \( ... \).
Write 1-2 short, encouraging sentences naming the specific calculus rule or algebraic term to fix.

Example format:
<answer>3x^2 - 3</answer>
<hint>Good start differentiating \( x^3 \) to \( 3x^2 \), now check the sign and value when differentiating \( -3x \) and substituting \( x = 1 \).</hint>
"""


def _format_sse(event_type: str, payload: dict) -> str:
    return f"event: {event_type}\ndata: {json.dumps(payload)}\n\n"


def _same_expr_text(a: str, b: str) -> bool:
    na = normalize_latex(a).replace(" ", "")
    nb = normalize_latex(b).replace(" ", "")
    return bool(na and nb and na == nb)

@router.post("/validate-stream")
async def validate_stream(
    image: UploadFile = File(...),
    curriculum: str = Form("VCE"),
    ground_truth_latex: Optional[str] = Form(None),
    ground_truth_problem: Optional[str] = Form(None),
    topic: Optional[str] = Form("Differentiation"),
    track: Optional[str] = Form("METHODS"),
    marks: Optional[int] = Form(3),
    question_text: Optional[str] = Form(""),
    session_mode: Optional[str] = Form("practice"),
    session_id: Optional[str] = Form(""),
    session_title: Optional[str] = Form(""),
    exam_type: Optional[str] = Form("Exam 1 (Tech-Free)"),
    difficulty: Optional[str] = Form("Medium"),
    time_spent_sec: Optional[int] = Form(0),
    stroke_count: Optional[int] = Form(0),
    undo_count: Optional[int] = Form(0),
    erase_count: Optional[int] = Form(0),
    input_device: Optional[str] = Form("unknown"),
    attempt_number: Optional[int] = Form(1),
    parent_submission_id: Optional[str] = Form(""),
) -> StreamingResponse:
    raw_bytes = await image.read()

    async def event_generator() -> AsyncGenerator[str, None]:
        try:
            if not _has_handwritten_ink(raw_bytes):
                yield _format_sse("error", {"message": "Sheet is empty — write your solution before submitting."})
                return
            yield _format_sse(
                "status",
                {
                    "step": 1,
                    "total": 3,
                    "message": "Part 1/3: Transcribing handwriting to LaTeX...",
                },
            )
            b64_img = await asyncio.to_thread(optimize_image_for_vlm, raw_bytes)

            ocr_raw = await run_vision_prompt(
                system_prompt=OCR_PROMPT,
                user_text=(
                    f"Known problem: {ground_truth_problem.strip()}. Transcribe ONLY the student's handwritten steps and final answer."
                    if (ground_truth_problem or "").strip()
                    else "Transcribe the problem and each handwritten line."
                ),
                b64_image=b64_img,
                max_tokens=600,
            )

            student_steps = extract_all_tags(ocr_raw, "step")
            final_answer = extract_tag(ocr_raw, "final")
            if not final_answer and student_steps:
                final_answer = student_steps[-1]
            elif final_answer and student_steps and not _same_expr_text(student_steps[-1], final_answer):
                student_steps.append(final_answer)

            ocr_data = {
                "problem_type": extract_tag(ocr_raw, "type", "SIMPLIFICATION").upper(),
                "unsolved_problem_latex": (ground_truth_problem or "").strip() or extract_tag(ocr_raw, "problem"),
                "student_steps_latex": student_steps,
                "final_answer_latex": final_answer,
            }
            yield _format_sse("part1_ocr", ocr_data)

            yield _format_sse(
                "status",
                {
                    "step": 2,
                    "total": 3,
                    "message": "Part 2/3: Checking calculus steps with SymPy...",
                },
            )
            steps_eval = evaluate_steps(
                steps=ocr_data["student_steps_latex"],
                problem_type=ocr_data["problem_type"],
                problem_latex=ocr_data["unsolved_problem_latex"],
            )
            yield _format_sse(
                "part2_steps",
                {"step_by_step": [step.model_dump() for step in steps_eval]},
            )

            yield _format_sse(
                "status",
                {
                    "step": 3,
                    "total": 3,
                    "message": "Part 3/3: Verifying final answer & generating tutor hint...",
                },
            )

            gt_ans = (ground_truth_latex or "").strip()
            gt_prob = (ground_truth_problem or "").strip()
            ocr_prob = (ocr_data.get("unsolved_problem_latex") or "").strip()
            same_problem = bool(gt_ans) and (
                not gt_prob
                or not ocr_prob
                or gt_prob.replace(" ", "") == ocr_prob.replace(" ", "")
            )
            sympy_ref = solve_reference_latex(
                ocr_data["unsolved_problem_latex"], ocr_data["problem_type"]
            )
            verified_ref = (gt_ans if same_problem else "") or sympy_ref or ""

            ref_ans = verified_ref or ""
            first_bad = next((s for s in steps_eval if not s.valid), None)
            if first_bad:
                tutor_hint = (
                    rf"Check Step {first_bad.step_number} (\( {first_bad.latex} \)): "
                    f"{first_bad.message}."
                )
            elif ref_ans:
                tutor_hint = (
                    f"Good progression through your calculus steps. "
                    rf"Compare your final line against \( {ref_ans} \) and ensure all parts of the question are answered."
                )
            else:
                tutor_hint = "Check each differentiation step and confirm all parts of the prompt are answered."

            is_correct, summary = check_final(
                student_latex=ocr_data["final_answer_latex"],
                target_latex=ref_ans,
                curriculum=curriculum,topic=str(locals().get("topic") or "differentiation"))

            detected_sub_skill = ""
            if diff_topic.TOPIC_FILTER_RE.search(topic or ""):
                detected_sub_skill = diff_topic.classify(
                    question_text or "",
                    ocr_data["unsolved_problem_latex"],
                    ref_ans,
                ).rule_composition
            sub_id = save_submission(
                raw_image_bytes=raw_bytes,
                board=curriculum,
                topic=(topic or "Differentiation"),
                track=(track or "METHODS"),
                marks=int(marks or 3),
                question_text=(question_text or ""),
                question_latex=ocr_data["unsolved_problem_latex"],
                problem_type=ocr_data["problem_type"],
                student_steps=ocr_data["student_steps_latex"],
                final_answer_latex=ocr_data["final_answer_latex"],
                reference_solution_latex=ref_ans,
                final_answer_correct=is_correct,
                step_by_step=[step.model_dump() for step in steps_eval],
                tutor_hint=tutor_hint,
                session_mode=session_mode or "practice",
                session_id=session_id or "",
                session_title=session_title or "",
                exam_type=exam_type or "Exam 1 (Tech-Free)",
                difficulty=difficulty or "Medium",
                sub_skill=detected_sub_skill,
                time_spent_sec=int(time_spent_sec or 0),
                stroke_count=int(stroke_count or 0),
                undo_count=int(undo_count or 0),
                erase_count=int(erase_count or 0),
                input_device=input_device or "unknown",
                attempt_number=int(attempt_number or 1),
                parent_submission_id=parent_submission_id or "",
            )
            yield _format_sse(
                "part3_verdict",
                {
                    "submission_id": sub_id,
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
