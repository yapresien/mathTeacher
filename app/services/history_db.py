from collections import defaultdict
from datetime import datetime
import json
import os
from pathlib import Path
import re
import sqlite3
from typing import Any, Dict, List, Optional, Tuple
import uuid
from zoneinfo import ZoneInfo

DB_PATH = Path(os.getenv("HISTORY_DB_PATH", "data/history.db"))
SUBMISSIONS_DIR = Path(os.getenv("SUBMISSIONS_DIR", "static/submissions"))
LOCAL_TZ = ZoneInfo("Australia/Melbourne")

EXTRA_COLUMNS = {
    "study_date": "TEXT DEFAULT ''",
    "session_mode": "TEXT DEFAULT 'practice'",
    "session_id": "TEXT DEFAULT ''",
    "session_title": "TEXT DEFAULT ''",
    "exam_type": "TEXT DEFAULT 'Exam 1 (Tech-Free)'",
    "difficulty": "TEXT DEFAULT 'Medium'",
    "sub_skill": "TEXT DEFAULT ''",
    "question_type": "TEXT DEFAULT 'procedural_derivative'",
    "error_code": "TEXT DEFAULT 'NONE'",
    "first_failed_step": "INTEGER DEFAULT 0",
    "steps_count": "INTEGER DEFAULT 0",
    "valid_steps_count": "INTEGER DEFAULT 0",
    "marks_earned": "INTEGER DEFAULT 0",
    "time_spent_sec": "INTEGER DEFAULT 0",
    "stroke_count": "INTEGER DEFAULT 0",
    "undo_count": "INTEGER DEFAULT 0",
    "erase_count": "INTEGER DEFAULT 0",
    "input_device": "TEXT DEFAULT 'unknown'",
    "attempt_number": "INTEGER DEFAULT 1",
    "parent_submission_id": "TEXT DEFAULT ''",
    "raw_meta_json": "TEXT DEFAULT '{}'",
    "evaluation_pending": "INTEGER DEFAULT 0",
    "session_question_index": "INTEGER DEFAULT 0",
}

def _connect() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(DB_PATH))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL;")
    return conn

def init_db() -> None:
    with _connect() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS submissions (
                id TEXT PRIMARY KEY,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                board TEXT NOT NULL,
                topic TEXT NOT NULL,
                track TEXT NOT NULL,
                marks INTEGER DEFAULT 3,
                question_text TEXT,
                question_latex TEXT,
                image_url TEXT,
                problem_type TEXT,
                student_steps_json TEXT,
                final_answer_latex TEXT,
                reference_solution_latex TEXT,
                final_answer_correct INTEGER NOT NULL,
                step_by_step_json TEXT,
                tutor_hint TEXT
            )
            """
        )
        existing = {
            row["name"] for row in conn.execute("PRAGMA table_info(submissions)").fetchall()
        }
        for col, ddl in EXTRA_COLUMNS.items():
            if col not in existing:
                conn.execute(f"ALTER TABLE submissions ADD COLUMN {col} {ddl}")
        # Layer-3 whiteboard draft store: survives browser storage loss, so an
        # accidental reset / crash / reload never costs unsubmitted work.
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS drafts (
                draft_id TEXT PRIMARY KEY,
                payload_json TEXT NOT NULL,
                saved_at REAL NOT NULL,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        # Server-side test papers. A test id identifies a fixed 10-question
        # paper that can be loaded by any candidate until it is completed.
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS tests (
                test_id TEXT PRIMARY KEY,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                mode TEXT NOT NULL DEFAULT 'sac',
                topic TEXT NOT NULL DEFAULT 'differentiation',
                track TEXT NOT NULL DEFAULT 'METHODS',
                exam_type TEXT NOT NULL DEFAULT 'short-answer',
                target_sub_skill TEXT DEFAULT '',
                total INTEGER NOT NULL DEFAULT 10,
                questions_json TEXT NOT NULL DEFAULT '[]',
                status TEXT NOT NULL DEFAULT 'ready',
                created_by TEXT DEFAULT '',
                completed_by TEXT DEFAULT '',
                completed_session_id TEXT DEFAULT '',
                completed_at TIMESTAMP
            )
            """
        )
        existing_test_cols = {
            row["name"] for row in conn.execute("PRAGMA table_info(tests)").fetchall()
        }
        if "target_sub_skill" not in existing_test_cols:
            conn.execute(
                "ALTER TABLE tests ADD COLUMN target_sub_skill TEXT DEFAULT ''"
            )

def detect_question_type(question_text: str, sub_skill: str) -> str:
    qt = (question_text or "").lower()
    if re.search(r"\b(?:show\s+that|prove\s+that|verify\s+that)\b", qt):
        return "show_that"
    if re.search(r"\b(?:stationary|turning\s+point|maximum|minimum|nature)\b", qt):
        return "stationary_points"
    if re.search(r"\b(?:tangent|normal)\b", qt):
        return "tangent_normal"
    if "implicit" in sub_skill or "parametric" in sub_skill:
        return "parametric_or_implicit"
    return "procedural_derivative"

def classify_mistake(
    *,
    final_correct: bool,
    sub_skill: str,
    question_type: str,
    steps: List[Dict[str, Any]],
    student_steps: List[str],
    final_answer: str,
    tutor_hint: str,
) -> Tuple[str, int]:
    """Derive deterministic mistake code & first failed step from stored raw evidence."""
    if final_correct:
        return "NONE", 0

    first_bad = next((int(s.get("step_number", 0)) for s in steps if not s.get("valid")), 0)
    if not student_steps or not (final_answer or "").strip():
        return "INCOMPLETE_WORK", first_bad

    diag_blob = " ".join(
        [(s.get("message") or "").lower() for s in steps if not s.get("valid")]
        + [(tutor_hint or "").lower()]
    )

    if question_type == "show_that" and first_bad == 0:
        return "SHOW_THAT_STEP_GAP", 0
    if question_type in {"tangent_normal", "stationary_points"} and first_bad == 0:
        return "PREMATURE_STOP", 0
    if "implicit" in sub_skill and ("dy/dx" in diag_blob or "implicit" in diag_blob):
        return "IMPLICIT_DYDX_OMITTED", first_bad
    if "quotient" in sub_skill and ("quotient" in diag_blob or "denominator" in diag_blob or "sign" in diag_blob):
        return "QUOTIENT_RULE_FORM", first_bad
    if "product" in sub_skill and ("product" in diag_blob or "u'v" in diag_blob):
        return "PRODUCT_RULE_FORM", first_bad
    if "chain" in sub_skill and ("inner" in diag_blob or "chain" in diag_blob or "missing factor" in diag_blob):
        return "CHAIN_INNER_DERIV", first_bad
    if re.search(r"\b(?:sign|negative|minus)\b", diag_blob):
        return "ALGEBRA_SIGN_SLIP", first_bad
    if re.search(r"\b(?:power|exponent|index|surd|root)\b", diag_blob):
        return "INDEX_OR_SURD_SLIP", first_bad
    if re.search(r"\b(?:exact|log|sin|cos|tan|pi|surd)\b", diag_blob):
        return "EXACT_VALUE_OR_LOG", first_bad
    if "chain" in sub_skill:
        return "CHAIN_INNER_DERIV", first_bad
    return "ALGEBRA_SIGN_SLIP", first_bad

def compute_marks_earned(total_marks: int, final_correct: bool, steps: List[Dict[str, Any]]) -> int:
    total = max(1, int(total_marks or 3))
    if final_correct:
        return total
    if not steps:
        return 0
    valid_cnt = sum(1 for s in steps if s.get("valid"))
    return min(total - 1, round(total * (valid_cnt / len(steps))))

def save_submission(
    *,
    raw_image_bytes: bytes,
    board: str,
    topic: str,
    track: str,
    marks: int,
    question_text: str,
    question_latex: str,
    problem_type: str,
    student_steps: List[str],
    final_answer_latex: str,
    reference_solution_latex: str,
    final_answer_correct: bool,
    step_by_step: List[Dict[str, Any]],
    tutor_hint: str,
    session_mode: str = "practice",
    session_id: str = "",
    session_title: str = "",
    exam_type: str = "Exam 1 (Tech-Free)",
    difficulty: str = "Medium",
    sub_skill: str = "",
    time_spent_sec: int = 0,
    stroke_count: int = 0,
    undo_count: int = 0,
    erase_count: int = 0,
    input_device: str = "unknown",
    attempt_number: int = 1,
    parent_submission_id: str = "",
    raw_meta: Optional[Dict[str, Any]] = None,
    evaluation_pending: bool = False,
    session_question_index: int = 0,
) -> str:
    init_db()
    sub_id = uuid.uuid4().hex[:16]
    SUBMISSIONS_DIR.mkdir(parents=True, exist_ok=True)
    img_filename = f"{sub_id}.jpg"
    (SUBMISSIONS_DIR / img_filename).write_bytes(raw_image_bytes)
    image_url = f"/static/submissions/{img_filename}"

    total_marks = max(1, int(marks or 3))
    q_type = detect_question_type(question_text, sub_skill)
    if evaluation_pending:
        err_code, first_bad, earned = "PENDING", 0, 0
    else:
        err_code, first_bad = classify_mistake(
            final_correct=final_answer_correct,
            sub_skill=sub_skill,
            question_type=q_type,
            steps=step_by_step,
            student_steps=student_steps,
            final_answer=final_answer_latex,
            tutor_hint=tutor_hint,
        )
        earned = compute_marks_earned(total_marks, final_answer_correct, step_by_step)
    study_date = datetime.now(LOCAL_TZ).strftime("%Y-%m-%d")

    with _connect() as conn:
        conn.execute(
            """
            INSERT INTO submissions (
                id, study_date, board, topic, track, marks,
                session_mode, session_id, session_title, exam_type, difficulty,
                sub_skill, question_type, error_code, first_failed_step,
                steps_count, valid_steps_count, marks_earned,
                time_spent_sec, stroke_count, undo_count, erase_count, input_device,
                attempt_number, parent_submission_id, raw_meta_json,
                question_text, question_latex, image_url,
                problem_type, student_steps_json, final_answer_latex,
                reference_solution_latex, final_answer_correct,
                step_by_step_json, tutor_hint, evaluation_pending,
                session_question_index
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                sub_id,
                study_date,
                board,
                topic,
                track,
                total_marks,
                (session_mode or "practice").lower(),
                session_id or "",
                session_title or "",
                exam_type or "Exam 1 (Tech-Free)",
                difficulty or "Medium",
                sub_skill or "",
                q_type,
                err_code,
                first_bad,
                len(step_by_step),
                sum(1 for s in step_by_step if s.get("valid")),
                earned,
                max(0, int(time_spent_sec or 0)),
                max(0, int(stroke_count or 0)),
                max(0, int(undo_count or 0)),
                max(0, int(erase_count or 0)),
                input_device or "unknown",
                max(1, int(attempt_number or 1)),
                parent_submission_id or "",
                json.dumps(raw_meta or {}, ensure_ascii=False),
                question_text,
                question_latex,
                image_url,
                problem_type,
                json.dumps(student_steps, ensure_ascii=False),
                final_answer_latex,
                reference_solution_latex,
                1 if final_answer_correct else 0,
                json.dumps(step_by_step, ensure_ascii=False),
                tutor_hint,
                1 if evaluation_pending else 0,
                max(0, int(session_question_index or 0)),
            ),
        )
    return sub_id

def recompute_all_analytics() -> int:
    """Re-derive question_type, error_code, first_failed_step & marks_earned from stored raw data."""
    init_db()
    updated = 0
    with _connect() as conn:
        rows = conn.execute("SELECT * FROM submissions").fetchall()
        for r in rows:
            if r["evaluation_pending"]:
                continue
            steps = json.loads(r["step_by_step_json"] or "[]")
            s_steps = json.loads(r["student_steps_json"] or "[]")
            q_type = detect_question_type(r["question_text"] or "", r["sub_skill"] or "")
            err_code, first_bad = classify_mistake(
                final_correct=bool(r["final_answer_correct"]),
                sub_skill=r["sub_skill"] or "",
                question_type=q_type,
                steps=steps,
                student_steps=s_steps,
                final_answer=r["final_answer_latex"] or "",
                tutor_hint=r["tutor_hint"] or "",
            )
            earned = compute_marks_earned(r["marks"] or 3, bool(r["final_answer_correct"]), steps)
            conn.execute(
                """
                UPDATE submissions
                SET question_type = ?, error_code = ?, first_failed_step = ?, marks_earned = ?
                WHERE id = ?
                """,
                (q_type, err_code, first_bad, earned, r["id"]),
            )
            updated += 1
    return updated

def list_submissions(
    limit: int = 50,
    status: str = "all",
    session_mode: str = "all",
    error_code: str = "",
    topic: str = "",
) -> List[Dict[str, Any]]:
    init_db()
    clauses: List[str] = ["evaluation_pending = 0"]
    params: List[Any] = []
    if status == "correct":
        clauses.append("final_answer_correct = 1")
    elif status == "incorrect":
        clauses.append("final_answer_correct = 0")
    if session_mode and session_mode != "all":
        clauses.append("session_mode = ?")
        params.append(session_mode.lower())
    if error_code:
        clauses.append("error_code = ?")
        params.append(error_code.upper())
    if topic:
        clauses.append("LOWER(topic) = LOWER(?)")
        params.append(topic)

    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    params.append(limit)

    with _connect() as conn:
        rows = conn.execute(
            f"""
            SELECT id, created_at, study_date, board, topic, track, marks, marks_earned,
                   session_mode, session_id, session_title, exam_type, difficulty,
                   sub_skill, question_type, error_code, first_failed_step,
                   time_spent_sec, input_device, attempt_number,
                   question_text, question_latex, image_url,
                   final_answer_latex, final_answer_correct,
                   evaluation_pending, session_question_index
            FROM submissions
            {where}
            ORDER BY datetime(created_at) DESC, rowid DESC
            LIMIT ?
            """,
            params,
        ).fetchall()

    return [
        {**dict(r), "final_answer_correct": bool(r["final_answer_correct"])}
        for r in rows
    ]

def get_submission(sub_id: str) -> Optional[Dict[str, Any]]:
    init_db()
    with _connect() as conn:
        row = conn.execute("SELECT * FROM submissions WHERE id = ?", (sub_id,)).fetchone()
    if not row:
        return None
    d = dict(row)
    d["final_answer_correct"] = bool(d["final_answer_correct"])
    d["student_steps_latex"] = json.loads(d.pop("student_steps_json") or "[]")
    d["step_by_step"] = json.loads(d.pop("step_by_step_json") or "[]")
    d["raw_meta"] = json.loads(d.pop("raw_meta_json") or "{}")
    return d

def get_analytics_report(topic: str = "") -> Dict[str, Any]:
    """Compute full assessment breakdown & repeated-mistake patterns from raw history."""
    init_db()
    where = "WHERE evaluation_pending = 0"
    params: Tuple[Any, ...] = ()
    if topic:
        where += " AND LOWER(topic) = LOWER(?)"
        params = (topic,)

    with _connect() as conn:
        rows = conn.execute(
            f"SELECT * FROM submissions {where} ORDER BY datetime(created_at) ASC, rowid ASC",
            params,
        ).fetchall()

    total_attempts = len(rows)
    correct_count = sum(1 for r in rows if r["final_answer_correct"])
    total_marks = sum(r["marks"] or 0 for r in rows)
    earned_marks = sum(r["marks_earned"] or 0 for r in rows)

    by_topic: Dict[str, Dict[str, Any]] = {}
    by_skill: Dict[Tuple[str, str, str], Dict[str, Any]] = {}
    by_mode: Dict[str, Dict[str, Any]] = {}
    error_history: Dict[Tuple[str, str, str], List[Dict[str, Any]]] = defaultdict(list)

    for r in rows:
        top_name = (r["topic"] or "Differentiation").strip()
        top_key = top_name.lower()
        if top_key not in by_topic:
            by_topic[top_key] = {
                "topic": top_name,
                "attempts": 0,
                "correct": 0,
                "marks": 0,
                "marks_earned": 0,
                "total_sec": 0,
            }
        t_rec = by_topic[top_key]
        t_rec["attempts"] += 1
        t_rec["marks"] += r["marks"] or 0
        t_rec["marks_earned"] += r["marks_earned"] or 0
        t_rec["total_sec"] += r["time_spent_sec"] or 0
        if r["final_answer_correct"]:
            t_rec["correct"] += 1

        skill = r["sub_skill"] or "general"
        trk = r["track"] or "METHODS"
        sk_key = (top_key, skill, trk)
        if sk_key not in by_skill:
            by_skill[sk_key] = {
                "topic": top_name,
                "sub_skill": skill,
                "track": trk,
                "attempts": 0,
                "correct": 0,
                "marks": 0,
                "marks_earned": 0,
                "total_sec": 0,
                "recent_streak": 0,
            }
        s_rec = by_skill[sk_key]
        s_rec["attempts"] += 1
        s_rec["marks"] += r["marks"] or 0
        s_rec["marks_earned"] += r["marks_earned"] or 0
        s_rec["total_sec"] += r["time_spent_sec"] or 0
        if r["final_answer_correct"]:
            s_rec["correct"] += 1
            s_rec["recent_streak"] = max(1, s_rec["recent_streak"] + 1)
        else:
            s_rec["recent_streak"] = min(-1, s_rec["recent_streak"] - 1)

        mode = r["session_mode"] or "practice"
        if mode not in by_mode:
            by_mode[mode] = {
                "session_mode": mode,
                "attempts": 0,
                "correct": 0,
                "marks": 0,
                "marks_earned": 0,
            }
        by_mode[mode]["attempts"] += 1
        by_mode[mode]["marks"] += r["marks"] or 0
        by_mode[mode]["marks_earned"] += r["marks_earned"] or 0
        if r["final_answer_correct"]:
            by_mode[mode]["correct"] += 1

        err = r["error_code"] or "NONE"
        if not r["final_answer_correct"] and err != "NONE":
            error_history[(top_key, skill, err)].append(
                {
                    "id": r["id"],
                    "study_date": r["study_date"],
                    "question_latex": r["question_latex"],
                }
            )

    repeated_mistakes = []
    for (top_k, skill, err), occurrences in error_history.items():
        clean_streak = max(
            0,
            by_skill.get((top_k, skill, "METHODS"), {}).get("recent_streak", 0),
            by_skill.get((top_k, skill, "SPECIALIST"), {}).get("recent_streak", 0),
        )
        status = (
            "resolved"
            if clean_streak >= 2
            else ("recurring" if len(occurrences) >= 2 else "single")
        )
        top_label = by_topic.get(top_k, {}).get("topic", top_k.title())
        repeated_mistakes.append(
            {
                "topic": top_label,
                "sub_skill": skill,
                "error_code": err,
                "repeat_count": len(occurrences),
                "status": status,
                "last_seen": occurrences[-1]["study_date"],
                "recent_examples": occurrences[-3:],
            }
        )
    repeated_mistakes.sort(key=lambda x: (-x["repeat_count"], x["sub_skill"]))

    return {
        "totals": {
            "attempts": total_attempts,
            "correct": correct_count,
            "accuracy_pct": round((correct_count / total_attempts) * 100, 1) if total_attempts else 0.0,
            "marks": total_marks,
            "marks_earned": earned_marks,
            "mastery_pct": round((earned_marks / total_marks) * 100, 1) if total_marks else 0.0,
        },
        "by_topic": sorted(by_topic.values(), key=lambda x: -x["attempts"]),
        "by_sub_skill": sorted(by_skill.values(), key=lambda x: -x["attempts"]),
        "by_session_mode": list(by_mode.values()),
        "repeated_mistakes": repeated_mistakes,
    }

def _test_dict(row: sqlite3.Row) -> Dict[str, Any]:
    data = dict(row)
    try:
        questions = json.loads(data.pop("questions_json") or "[]")
    except (TypeError, ValueError):
        questions = []
    if not isinstance(questions, list):
        questions = []
    data["questions"] = questions
    data["total"] = int(data.get("total") or len(questions) or 10)
    data["available"] = data.get("status") not in {
        "completed",
        "cancelled",
        "attempted",
    }
    return data


def create_test(
    *,
    mode: str = "sac",
    topic: str = "differentiation",
    track: str = "METHODS",
    exam_type: str = "short-answer",
    target_sub_skill: str = "",
    total: int = 10,
    created_by: str = "",
    questions: Optional[List[Any]] = None,
) -> Dict[str, Any]:
    """Create a shareable test paper and persist it in SQLite."""
    init_db()
    test_id = "TST-" + uuid.uuid4().hex[:10].upper()
    count = max(1, int(total or 10))
    seed = list(questions or [])[:count]
    seed += [None] * (count - len(seed))
    with _connect() as conn:
        conn.execute(
            """
            INSERT INTO tests (
                test_id, mode, topic, track, exam_type, target_sub_skill, total,
                questions_json, status, created_by
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'ready', ?)
            """,
            (
                test_id,
                (mode or "sac").lower(),
                (topic or "differentiation").lower(),
                (track or "METHODS").upper(),
                (exam_type or "short-answer"),
                (target_sub_skill or "").strip(),
                count,
                json.dumps(seed, ensure_ascii=False),
                created_by or "",
            ),
        )
    return get_test(test_id) or {}


def get_test(test_id: str) -> Optional[Dict[str, Any]]:
    init_db()
    if not (test_id or "").strip():
        return None
    with _connect() as conn:
        row = conn.execute(
            "SELECT * FROM tests WHERE UPPER(test_id) = UPPER(?)",
            ((test_id or "").strip(),),
        ).fetchone()
    return _test_dict(row) if row else None


def save_test_question(
    test_id: str,
    question_index: int,
    question: Dict[str, Any],
    *,
    session_id: str = "",
) -> Optional[Dict[str, Any]]:
    """Store one generated question on a test paper (idempotent per index)."""
    init_db()
    if not (test_id or "").strip():
        return None
    idx = int(question_index)
    with _connect() as conn:
        row = conn.execute(
            "SELECT * FROM tests WHERE UPPER(test_id) = UPPER(?)",
            ((test_id or "").strip(),),
        ).fetchone()
        if not row:
            return None
        if (row["status"] or "").lower() in {"completed", "cancelled"}:
            return None
        questions = json.loads(row["questions_json"] or "[]")
        if not isinstance(questions, list):
            questions = []
        total = int(row["total"] or 10)
        if idx < 0 or idx >= total:
            return None
        while len(questions) < total:
            questions.append(None)
        questions[idx] = question
        conn.execute(
            """
            UPDATE tests
            SET questions_json = ?, updated_at = CURRENT_TIMESTAMP
            WHERE test_id = ?
            """,
            (json.dumps(questions[:total], ensure_ascii=False), row["test_id"]),
        )
    return get_test(test_id)


def complete_test(
    test_id: str,
    *,
    session_id: str = "",
    completed_by: str = "",
    status: str = "completed",
) -> Optional[Dict[str, Any]]:
    """Mark a test as consumed so it cannot be reused by another candidate."""
    init_db()
    if not (test_id or "").strip():
        return None
    final_status = (status or "completed").lower()
    with _connect() as conn:
        row = conn.execute(
            "SELECT * FROM tests WHERE UPPER(test_id) = UPPER(?)",
            ((test_id or "").strip(),),
        ).fetchone()
        if not row:
            return None
        conn.execute(
            """
            UPDATE tests
            SET status = ?, completed_by = ?, completed_session_id = ?,
                completed_at = CURRENT_TIMESTAMP, updated_at = CURRENT_TIMESTAMP
            WHERE test_id = ?
            """,
            (
                final_status,
                completed_by or "",
                session_id or "",
                row["test_id"],
            ),
        )
    return get_test(test_id)


def test_is_available(test: Optional[Dict[str, Any]], session_id: str = "") -> bool:
    if not test:
        return False
    if test.get("available"):
        return True
    # A retry from the same test session is still allowed (e.g. idempotent
    # finish requests), but another candidate cannot reuse a completed test.
    return bool(
        session_id
        and (test.get("completed_session_id") or "") == session_id
    )


def upsert_draft(draft_id: str, payload: Dict[str, Any]) -> Dict[str, Any]:
    """Store (or replace) a whiteboard draft. Returns the stored envelope."""
    init_db()
    saved_at = payload.get("savedAt") if isinstance(payload.get("savedAt"), (int, float)) else None
    if saved_at is None:
        import time as _time

        saved_at = _time.time() * 1000
    payload = {**payload, "draftId": draft_id, "savedAt": saved_at}
    with _connect() as conn:
        conn.execute(
            """
            INSERT INTO drafts (draft_id, payload_json, saved_at) VALUES (?, ?, ?)
            ON CONFLICT(draft_id) DO UPDATE SET
                payload_json = excluded.payload_json,
                saved_at = excluded.saved_at,
                updated_at = CURRENT_TIMESTAMP
            """,
            (draft_id, json.dumps(payload), float(saved_at)),
        )
        # Retention: archived workspaces are kept, but bound the store to the
        # newest 20 drafts so it cannot grow without limit.
        conn.execute(
            """
            DELETE FROM drafts WHERE draft_id NOT IN (
                SELECT draft_id FROM drafts ORDER BY saved_at DESC LIMIT 20
            )
            """
        )
    return payload


def get_draft(draft_id: str) -> Optional[Dict[str, Any]]:
    init_db()
    with _connect() as conn:
        row = conn.execute(
            "SELECT payload_json FROM drafts WHERE draft_id = ?", (draft_id,)
        ).fetchone()
    if not row:
        return None
    try:
        return json.loads(row["payload_json"])
    except (ValueError, TypeError):
        return None


def get_latest_draft() -> Optional[Dict[str, Any]]:
    init_db()
    with _connect() as conn:
        row = conn.execute(
            "SELECT payload_json FROM drafts ORDER BY saved_at DESC LIMIT 1"
        ).fetchone()
    if not row:
        return None
    try:
        return json.loads(row["payload_json"])
    except (ValueError, TypeError):
        return None


def delete_draft(draft_id: str) -> bool:
    init_db()
    with _connect() as conn:
        cur = conn.execute("DELETE FROM drafts WHERE draft_id = ?", (draft_id,))
    return cur.rowcount > 0


def delete_submission(sub_id: str) -> bool:
    init_db()
    with _connect() as conn:
        row = conn.execute("SELECT image_url FROM submissions WHERE id = ?", (sub_id,)).fetchone()
        if not row:
            return False
        conn.execute("DELETE FROM submissions WHERE id = ?", (sub_id,))
    img_path = SUBMISSIONS_DIR / f"{sub_id}.jpg"
    if img_path.exists():
        img_path.unlink()
    return True


def delete_pending_for_question(session_id: str, question_index: int) -> int:
    """Replace any prior pending attempt for this test question."""
    init_db()
    with _connect() as conn:
        rows = conn.execute(
            """
            SELECT id FROM submissions
            WHERE evaluation_pending = 1 AND session_id = ? AND session_question_index = ?
            """,
            (session_id, int(question_index or 0)),
        ).fetchall()
        for row in rows:
            conn.execute("DELETE FROM submissions WHERE id = ?", (row["id"],))
    for row in rows:
        img_path = SUBMISSIONS_DIR / f"{row['id']}.jpg"
        if img_path.exists():
            img_path.unlink()
    return len(rows)


def list_pending_submissions(session_id: str) -> List[Dict[str, Any]]:
    init_db()
    with _connect() as conn:
        rows = conn.execute(
            """
            SELECT * FROM submissions
            WHERE evaluation_pending = 1 AND session_id = ?
            ORDER BY session_question_index ASC, datetime(created_at) ASC, rowid ASC
            """,
            (session_id,),
        ).fetchall()
    return [dict(r) for r in rows]


def finalize_submission(
    sub_id: str,
    *,
    question_latex: str,
    problem_type: str,
    student_steps: List[str],
    final_answer_latex: str,
    reference_solution_latex: str,
    final_answer_correct: bool,
    step_by_step: List[Dict[str, Any]],
    tutor_hint: str,
    sub_skill: str,
) -> Optional[Dict[str, Any]]:
    """Evaluate a previously saved pending test attempt and persist the verdict."""
    init_db()
    with _connect() as conn:
        row = conn.execute("SELECT * FROM submissions WHERE id = ?", (sub_id,)).fetchone()
        if not row:
            return None
        q_type = detect_question_type(row["question_text"] or "", sub_skill or "")
        err_code, first_bad = classify_mistake(
            final_correct=final_answer_correct,
            sub_skill=sub_skill or "",
            question_type=q_type,
            steps=step_by_step,
            student_steps=student_steps,
            final_answer=final_answer_latex,
            tutor_hint=tutor_hint,
        )
        earned = compute_marks_earned(row["marks"] or 3, final_answer_correct, step_by_step)
        conn.execute(
            """
            UPDATE submissions
            SET question_latex = ?, problem_type = ?, student_steps_json = ?,
                final_answer_latex = ?, reference_solution_latex = ?,
                final_answer_correct = ?, step_by_step_json = ?,
                tutor_hint = ?, sub_skill = ?, question_type = ?,
                error_code = ?, first_failed_step = ?, steps_count = ?,
                valid_steps_count = ?, marks_earned = ?, evaluation_pending = 0
            WHERE id = ?
            """,
            (
                question_latex,
                problem_type,
                json.dumps(student_steps, ensure_ascii=False),
                final_answer_latex,
                reference_solution_latex,
                1 if final_answer_correct else 0,
                json.dumps(step_by_step, ensure_ascii=False),
                tutor_hint,
                sub_skill or "",
                q_type,
                err_code,
                first_bad,
                len(step_by_step),
                sum(1 for s in step_by_step if s.get("valid")),
                earned,
                sub_id,
            ),
        )
        updated = conn.execute("SELECT * FROM submissions WHERE id = ?", (sub_id,)).fetchone()
    return {**dict(updated), "final_answer_correct": bool(updated["final_answer_correct"])} if updated else None
