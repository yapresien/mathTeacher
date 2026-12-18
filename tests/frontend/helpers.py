import re


def parse_multipart(post: str) -> dict:
    fields = {}
    for part in post.split("--"):
        if 'name="' in part and "\r\n\r\n" in part:
            name = part.split('name="', 1)[1].split('"', 1)[0]
            val = part.split("\r\n\r\n", 1)[1]
            if val.endswith("\r\n"):
                val = val[:-2]
            fields[name] = val
    return fields


def question_payload(n: int, *, topic="differentiation", track="METHODS") -> dict:
    return {
        "question_text": (
            f"Question {n}: Differentiate \\(y = x^{{{n}}} \\log_e(5x)\\) "
            "with respect to x."
        ),
        "question_latex": f"y = x^{{{n}}} \\log_e(5x)",
        "exact_answer_latex": f"{n}x^{{{n - 1}}}",
        "marks": 3,
        "exam_type": "Exam 1 (Tech-Free)",
        "topic": topic,
        "track": track,
        "difficulty": "Medium",
    }


def paper_from_post(post: str, test_id: str) -> dict:
    fields = parse_multipart(post)
    return {
        "test_id": test_id,
        "available": True,
        "mode": fields.get("mode", "sac"),
        "topic": fields.get("topic", "differentiation"),
        "track": fields.get("track", "METHODS"),
        "exam_type": fields.get("exam_type", "short-answer"),
        "target_sub_skill": fields.get("target_sub_skill", ""),
    }


def submission_response(count: int) -> dict:
    return {
        "submission_id": f"sub{count}",
        "status": "pending",
        "image_url": "/static/submissions/fake.jpg",
        "session_question_index": count - 1,
    }


def finish_test_response(test_submits: list) -> dict:
    return {
        "session_id": "fake",
        "total": len(test_submits),
        "correct": 1 if test_submits else 0,
        "marks": len(test_submits) * 3,
        "marks_earned": 3 if test_submits else 0,
        "items": [
            {
                "submission_id": f"sub{i + 1}",
                "session_question_index": i,
                "question_text": "faketext",
                "image_url": "/static/submissions/fake.jpg",
                "final_answer_correct": i == 0,
                "overall_feedback": "ok",
                "marks": 3,
                "marks_earned": 3 if i == 0 else 0,
                "evaluated": True,
            }
            for i in range(len(test_submits))
        ],
    }
