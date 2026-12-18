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
from app.services import history_db
from app.services.history_db import (
    compute_marks_earned,
    delete_pending_for_question,
    finalize_submission,
    list_pending_submissions,
    save_submission,
)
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



def _only_restated_problem(
    student_steps: List[str],
    final_answer: str,
    gt_prob: str,
) -> bool:
    """Return True when transcribed ink only echoes given problem equations."""
    norm = lambda s: normalize_latex(s or "").replace(" ", "").lower()
    given_parts = {
        norm(part)
        for part in (gt_prob or "").replace(";", ",").split(",")
        if norm(part)
    }
    if not given_parts:
        return False
    lines = [norm(s) for s in (student_steps or []) if norm(s)]
    if not lines and norm(final_answer):
        lines = [norm(final_answer)]
    if not lines:
        return True
    return all(line in given_parts for line in lines)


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
    session_question_index: Optional[int] = Form(0),
) -> StreamingResponse:
    raw_bytes = await image.read()
    test_mode = (session_mode or "").lower() in {"sac", "mock_exam"}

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
                user_text="Transcribe strictly the handwritten ink visible in the image, line by line. Do NOT solve the problem, complete missing steps, or infer an unwritten final answer.",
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
            steps_dump = [step.model_dump() for step in steps_eval]
            yield _format_sse(
                "part2_steps",
                {"step_by_step": steps_dump},
            )

            yield _format_sse(
                "status",
                {
                    "step": 3,
                    "total": 3,
                    "message": (
                        "Part 3/3: Verifying final answer..."
                        if test_mode
                        else "Part 3/3: Verifying final answer & generating tutor hint..."
                    ),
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

            if _only_restated_problem(
                ocr_data["student_steps_latex"],
                ocr_data["final_answer_latex"],
                gt_prob,
            ):
                is_correct = False
                summary = "Only the problem statement was written — add your solution steps and final answer."
            else:
                is_correct, summary = check_final(
                    student_latex=ocr_data["final_answer_latex"],
                    target_latex=ref_ans,
                    curriculum=curriculum,
                    topic=str(locals().get("topic") or "differentiation"),
                )

            if test_mode:
                summary = (
                    "Correct — your final answer is mathematically exact."
                    if is_correct
                    else "Not quite — your final answer does not match the expected answer."
                )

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
                step_by_step=steps_dump,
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
                session_question_index=int(session_question_index or 0),
            )
            total_marks = max(1, int(marks or 3))
            marks_earned = compute_marks_earned(total_marks, is_correct, steps_dump)
            verdict = {
                "submission_id": sub_id,
                "final_answer_correct": is_correct,
                "overall_feedback": summary,
                "reference_solution_latex": "" if test_mode else ref_ans,
                "targeted_hint": "" if test_mode else tutor_hint,
                "marks": total_marks,
                "marks_earned": marks_earned,
            }
            yield _format_sse("part3_verdict", verdict)

        except Exception as exc:
            yield _format_sse("error", {"message": str(exc)})

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.post("/test-submit")
async def submit_test_attempt(
    image: UploadFile = File(...),
    curriculum: str = Form("VCE"),
    ground_truth_latex: Optional[str] = Form(None),
    ground_truth_problem: Optional[str] = Form(None),
    topic: Optional[str] = Form("Differentiation"),
    track: Optional[str] = Form("METHODS"),
    marks: Optional[int] = Form(3),
    question_text: Optional[str] = Form(""),
    session_mode: Optional[str] = Form("sac"),
    session_id: Optional[str] = Form(""),
    session_title: Optional[str] = Form(""),
    exam_type: Optional[str] = Form("Exam 1 (Tech-Free)"),
    difficulty: Optional[str] = Form("Medium"),
    time_spent_sec: Optional[int] = Form(0),
    stroke_count: Optional[int] = Form(0),
    undo_count: Optional[int] = Form(0),
    erase_count: Optional[int] = Form(0),
    input_device: Optional[str] = Form("unknown"),
    session_question_index: Optional[int] = Form(0),
    attempt_number: Optional[int] = Form(1),
    test_id: Optional[str] = Form(""),
):
    """Save a SAC/Mock attempt without evaluating it yet. Reattempts replace it."""
    raw_bytes = await image.read()
    if (test_id or "").strip():
        test_row = history_db.get_test(test_id or "")
        if not test_row:
            raise HTTPException(status_code=404, detail="Test not found.")
        if not history_db.test_is_available(test_row, session_id or ""):
            raise HTTPException(status_code=409, detail="This test has already been attempted.")
    if not _has_handwritten_ink(raw_bytes):
        raise HTTPException(status_code=400, detail="Sheet is empty — write your solution before submitting.")
    if not (session_id or "").strip():
        raise HTTPException(status_code=400, detail="Missing test session id.")
    idx = max(0, int(session_question_index or 0))
    delete_pending_for_question(session_id, idx)
    sub_id = save_submission(
        raw_image_bytes=raw_bytes,
        board=curriculum,
        topic=(topic or "Differentiation"),
        track=(track or "METHODS"),
        marks=int(marks or 3),
        question_text=(question_text or ""),
        question_latex=(ground_truth_problem or ""),
        problem_type="PENDING",
        student_steps=[],
        final_answer_latex="",
        reference_solution_latex=(ground_truth_latex or ""),
        final_answer_correct=False,
        step_by_step=[],
        tutor_hint="",
        session_mode=(session_mode or "sac"),
        session_id=session_id,
        session_title=session_title or "",
        exam_type=exam_type or "Exam 1 (Tech-Free)",
        difficulty=difficulty or "Medium",
        sub_skill="",
        time_spent_sec=int(time_spent_sec or 0),
        stroke_count=int(stroke_count or 0),
        undo_count=int(undo_count or 0),
        erase_count=int(erase_count or 0),
        input_device=input_device or "unknown",
        attempt_number=int(attempt_number or 1),
        parent_submission_id="",
        raw_meta={
            "ground_truth_latex": ground_truth_latex or "",
            "ground_truth_problem": ground_truth_problem or "",
        },
        evaluation_pending=True,
        session_question_index=idx,
    )
    if (test_id or "").strip():
        # The first saved answer marks the paper as attempted: this candidate
        # (and only this session) may continue/finish, while other candidates
        # can no longer reuse the Test ID.
        history_db.complete_test(
            test_id or "",
            session_id=session_id,
            status="attempted",
        )
    return {
        "submission_id": sub_id,
        "status": "pending",
        "image_url": f"/static/submissions/{sub_id}.jpg",
        "session_question_index": idx,
    }


@router.post("/finish-test")
async def finish_test(
    session_id: str = Form(...),
    test_id: Optional[str] = Form(""),
):
    """Evaluate every pending SAC/Mock attempt once the student clicks Finished."""
    if (test_id or "").strip():
        test_row = history_db.get_test(test_id or "")
        if not test_row:
            raise HTTPException(status_code=404, detail="Test not found.")
        if not history_db.test_is_available(test_row, session_id):
            raise HTTPException(status_code=409, detail="This test has already been attempted.")
    pending = list_pending_submissions(session_id)
    if not pending:
        # Finishing a test with no attempted questions is valid: the client
        # renders the results sheet with every problem marked unattempted.
        if (test_id or "").strip():
            history_db.complete_test(test_id or "", session_id=session_id)
        return {
            "session_id": session_id,
            "total": 0,
            "correct": 0,
            "marks": 0,
            "marks_earned": 0,
            "items": [],
        }

    results = []
    total_marks = 0
    earned_marks = 0
    correct_count = 0

    for row in pending:
        img_path = history_db.SUBMISSIONS_DIR / f"{row['id']}.jpg"
        image_url = row.get("image_url") or f"/static/submissions/{row['id']}.jpg"
        if not img_path.exists():
            results.append({
                "submission_id": row["id"],
                "session_question_index": row.get("session_question_index", 0),
                "question_text": row.get("question_text", ""),
                "image_url": image_url,
                "final_answer_correct": False,
                "overall_feedback": "Saved image missing — could not evaluate this answer.",
                "marks": int(row.get("marks") or 0),
                "marks_earned": 0,
                "error_code": "MISSING_IMAGE",
                "evaluated": False,
                "error": "Saved image missing",
            })
            continue
        raw_bytes = img_path.read_bytes()
        topic = row.get("topic") or "Differentiation"
        question_text = row.get("question_text") or ""
        gt_ans = (row.get("reference_solution_latex") or "").strip()
        gt_prob = (row.get("question_latex") or "").strip()
        try:
            b64_img = await asyncio.to_thread(optimize_image_for_vlm, raw_bytes)
            ocr_raw = await run_vision_prompt(
                system_prompt=OCR_PROMPT,
                user_text="Transcribe strictly the handwritten ink visible in the image, line by line. Do NOT solve the problem, complete missing steps, or infer an unwritten final answer.",
                b64_image=b64_img,
                max_tokens=600,
            )
            student_steps = extract_all_tags(ocr_raw, "step")
            final_answer = extract_tag(ocr_raw, "final")
            if not final_answer and student_steps:
                final_answer = student_steps[-1]
            elif final_answer and student_steps and not _same_expr_text(student_steps[-1], final_answer):
                student_steps.append(final_answer)
            problem_type = extract_tag(ocr_raw, "type", "SIMPLIFICATION").upper()
            unsolved_problem = gt_prob or extract_tag(ocr_raw, "problem")
            steps_eval = evaluate_steps(
                steps=student_steps,
                problem_type=problem_type,
                problem_latex=unsolved_problem,
            )
            sympy_ref = solve_reference_latex(unsolved_problem, problem_type)
            verified_ref = (gt_ans if gt_ans else "") or sympy_ref or ""
            only_restated = _only_restated_problem(student_steps, final_answer, gt_prob)
            if only_restated:
                is_correct = False
            else:
                is_correct, _summary = check_final(
                    student_latex=final_answer,
                    target_latex=verified_ref,
                    curriculum=(row.get("board") or "VCE"),
                    topic=topic,
                )
            detected_sub_skill = ""
            if diff_topic.TOPIC_FILTER_RE.search(topic or ""):
                detected_sub_skill = diff_topic.classify(
                    question_text, unsolved_problem, verified_ref
                ).rule_composition
            updated = finalize_submission(
                row["id"],
                question_latex=unsolved_problem,
                problem_type=problem_type,
                student_steps=student_steps,
                final_answer_latex=final_answer,
                reference_solution_latex=verified_ref,
                final_answer_correct=is_correct,
                step_by_step=[step.model_dump() for step in steps_eval],
                tutor_hint="",
                sub_skill=detected_sub_skill,
            ) or {}
            marks = int(updated.get("marks") or row.get("marks") or 0)
            earned = int(updated.get("marks_earned") or 0)
            total_marks += marks
            earned_marks += earned
            if is_correct:
                correct_count += 1
            results.append({
                "submission_id": row["id"],
                "session_question_index": int(row.get("session_question_index") or 0),
                "question_text": question_text,
                "question_latex": unsolved_problem,
                "image_url": image_url,
                "final_answer_latex": final_answer,
                "final_answer_correct": bool(is_correct),
                "overall_feedback": (
                    "Only the problem statement was written — no solution steps found."
                    if only_restated
                    else (
                        "Correct — your final answer is mathematically exact."
                        if is_correct
                        else "Needs review — your final answer does not match the expected answer."
                    )
                ),
                "marks": marks,
                "marks_earned": earned,
                "error_code": updated.get("error_code", "NONE"),
                "step_by_step": json.loads(updated.get("step_by_step_json") or "[]"),
                "evaluated": True,
            })
        except Exception as exc:
            results.append({
                "submission_id": row["id"],
                "session_question_index": int(row.get("session_question_index") or 0),
                "question_text": question_text,
                "question_latex": gt_prob,
                "image_url": image_url,
                "final_answer_correct": False,
                "overall_feedback": f"Evaluation failed: {exc}",
                "marks": int(row.get("marks") or 0),
                "marks_earned": 0,
                "error_code": "EVALUATION_ERROR",
                "evaluated": False,
                "error": str(exc),
            })

    if (test_id or "").strip():
        history_db.complete_test(test_id or "", session_id=session_id)

    return {
        "session_id": session_id,
        "total": len(results),
        "correct": correct_count,
        "marks": total_marks,
        "marks_earned": earned_marks,
        "items": results,
    }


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
