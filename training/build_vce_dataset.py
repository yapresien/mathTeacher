from collections import defaultdict
import json
from pathlib import Path
import random
import re
from typing import Dict, Iterable, List, Optional, Tuple
from training.topics import classify_question, get_topic_module, normalize_vce_log_notation
from training.topics.assessment import build_assessment_prompt_block
from training.topics.base import TopicClassification
from app.services.math_validator import parse_sympy, solve_reference_latex

_MULTI_PART_RE = re.compile(
    r"(?:^|\s)\([a-d]\)\s+|(?:^|\s)[a-d]\)\s+|\b[a-d]\s+(?:i{1,3}|iv)\s+(?=[A-Z])",
    flags=re.IGNORECASE,
)
_DECIMAL_ONLY_RE = re.compile(r"^[+-]?\d+\.\d+$")
_CONTROL_CHAR_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_EXAMPLE_LEAK_RE = re.compile(r"^\s*(?:Worked\s+)?Example\s+\d+", flags=re.IGNORECASE)
_MATH_INDICATOR_RE = re.compile(r"=|\\|\^")
_ANSWER_FRAGMENT_RE = re.compile(
    r"^(?:exp|sin|cos|tan|log|log_e|ln|dx|dy)$", flags=re.IGNORECASE
)

def _canonical_key(question_latex: str) -> str:
    return re.sub(r"\s+", "", (question_latex or "").lower())

def _format_completion(marks: int, text: str, latex: str, answer: str) -> str:
    return (
        f"<marks>{marks}</marks>\n"
        f"<text>{text}</text>\n"
        f"<latex>{latex}</latex>\n"
        f"<answer>{answer}</answer>"
    )


def build_system_prompt(
    topic_slug: str,
    track: str,
    relation_form: str,
    rule_composition: str,
    exam_type: str = "EXAM_1",
) -> str:
    """Canonical system prompt matching the static parts of app/routers/questions.py."""
    topic_mod = get_topic_module(topic_slug)
    track_rule = topic_mod.build_track_instruction(track, relation_form, rule_composition)
    assessment_block = build_assessment_prompt_block(topic_slug, exam_type)
    return (
        "You are an expert Grade 12 VCE Mathematics teacher and exam writer.\n"
        "Always write natural logarithms as \\log_e(x) and exact values using surds, \\pi, and fractions.\n"
        f"{track_rule}\n"
        f"{assessment_block}\n"
        "Write ONLY ONE unsolved single-part question in <text> (1-2 sentences, inline math inside \\( ... \\)).\n"
        "Reply using ONLY <marks>, <text>, <latex>, and <answer> XML tags."
    )


def build_user_prompt(cls: TopicClassification) -> str:
    """Canonical user prompt (plain lines, as sent by /generate-question)."""
    return (
        f"Topic: {cls.topic}\n"
        f"Track: {cls.track}\n"
        f"Relation: {cls.relation_form}\n"
        f"Method: {cls.rule_composition}\n"
        f"Marks: {cls.marks}"
    )


def build_prompt_messages(
    topic_slug: str,
    cls: TopicClassification,
    exam_type: str,
    text: str,
    latex: str,
    answer: str,
) -> List[Dict[str, str]]:
    """Assemble the single canonical 3-message training example used by every pipeline."""
    return [
        {
            "role": "system",
            "content": build_system_prompt(
                topic_slug, cls.track, cls.relation_form, cls.rule_composition, exam_type
            ),
        },
        {"role": "user", "content": build_user_prompt(cls)},
        {"role": "assistant", "content": _format_completion(cls.marks, text, latex, answer)},
    ]


def _solver_agrees(topic_slug: str, latex: str, answer: str) -> bool:
    """Verify answer against the SymPy reference where the solver is defined.

    Only differentiation (explicit/implicit) and non-definite integration have a
    trustworthy reference; for definite integrals solve_reference_latex returns an
    expression in x, so those (and all other topics) are not solver-checked here.
    Unparseable inputs also pass -- correctness gates for those live in extraction.
    """
    if topic_slug == "differentiation":
        ref = solve_reference_latex(latex, "DIFFERENTIATION")
    elif topic_slug == "integration" and not re.search(r"\\int_\{|\\pi\s*\\int", latex):
        # solve_reference_latex double-integrates a full \int ... dx expression;
        # solve the bare integrand instead.
        m = re.match(r"\s*\\int\s+(.+?)\s*(?:\\,\s*dx|dx)\s*$", latex)
        ref = solve_reference_latex(m.group(1) if m else latex, "INTEGRATION")
    else:
        return True
    if not ref:
        return True
    ans_expr = parse_sympy(answer)
    ref_expr = parse_sympy(ref)
    if ans_expr is None or ref_expr is None:
        return True
    try:
        import sympy as sp

        return sp.simplify(ans_expr - ref_expr) == 0
    except Exception:
        return True

def gate_candidate(row: Dict[str, object]) -> Optional[Dict[str, object]]:
    """Validate and canonically relabel a candidate training item."""
    raw_topic = str(row.get("topic") or "differentiation")
    topic_slug = get_topic_module(raw_topic).TOPIC_SLUG
    exam_type = str(row.get("exam_type") or "EXAM_1").upper()

    # Check raw fields first: normalization strips leading control whitespace.
    raw_blob = "\n".join(
        str(row.get(k) or "") for k in ("question_text", "question_latex", "exact_answer_latex")
    )
    if _CONTROL_CHAR_RE.search(raw_blob):
        return None

    text = normalize_vce_log_notation(str(row.get("question_text") or ""))
    latex = normalize_vce_log_notation(str(row.get("question_latex") or ""))
    answer = normalize_vce_log_notation(str(row.get("exact_answer_latex") or ""))

    if not text or not latex or not answer:
        return None
    if _MULTI_PART_RE.search(text) or _EXAMPLE_LEAK_RE.search(text):
        return None
    # Prose fragments masquerading as latex: no =, LaTeX command, or power, and
    # several long alphabetic words (terse expressions like "2x" pass freely).
    if not _MATH_INDICATOR_RE.search(latex) and len(re.findall(r"[A-Za-z]{3,}", latex)) >= 4:
        return None
    if _ANSWER_FRAGMENT_RE.match(answer.strip()):
        return None
    if exam_type == "EXAM_1" and _DECIMAL_ONLY_RE.match(answer.strip()):
        return None

    cls = classify_question(topic_slug, text, latex, answer)
    requested_track = str(row.get("track") or "").upper()
    if requested_track in {"METHODS", "SPECIALIST"} and cls.track != requested_track:
        return None
    if not _solver_agrees(topic_slug, latex, answer):
        return None

    return {
        "topic": topic_slug,
        "track": cls.track,
        "sub_skill": cls.rule_composition,
        "exam_type": exam_type,
        "marks": cls.marks,
        "dedup_key": f"{topic_slug}:{_canonical_key(latex)}",
        "messages": build_prompt_messages(topic_slug, cls, exam_type, text, latex, answer),
    }

def build_staged_datasets(
    candidates: Iterable[Dict[str, object]],
    out_dir: Path,
    max_per_topic_track: int = 400,
    seed: int = 42,
) -> Tuple[int, int, Dict[str, int]]:
    """Write Stage 1 (METHODS only) and Stage 2 (balanced METHODS + SPECIALIST) JSONL files."""
    seen = set()
    buckets: Dict[Tuple[str, str], List[Dict[str, object]]] = defaultdict(list)

    for raw in candidates:
        gated = gate_candidate(raw)
        if gated is None:
            continue
        key = str(gated["dedup_key"])
        if key in seen:
            continue
        seen.add(key)
        buckets[(str(gated["topic"]), str(gated["track"]))].append(gated)

    rng = random.Random(seed)
    stage1_rows: List[Dict[str, object]] = []
    stage2_rows: List[Dict[str, object]] = []
    counts: Dict[str, int] = {}

    for (topic_slug, track), rows in sorted(buckets.items()):
        rng.shuffle(rows)
        capped = rows[:max_per_topic_track]
        counts[f"{topic_slug}:{track}"] = len(capped)
        if track == "METHODS":
            stage1_rows.extend(capped)
        stage2_rows.extend(capped)

    rng.shuffle(stage1_rows)
    rng.shuffle(stage2_rows)

    out_dir.mkdir(parents=True, exist_ok=True)
    for filename, payload in (
        ("stage1_methods.jsonl", stage1_rows),
        ("stage2_mixed.jsonl", stage2_rows),
    ):
        target = out_dir / filename
        lines = [json.dumps({"messages": r["messages"]}, ensure_ascii=False) for r in payload]
        target.write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")

    return len(stage1_rows), len(stage2_rows), counts
