from types import ModuleType
from typing import Dict, List
from training.topics.base import TopicClassification, normalize_vce_log_notation
from training.topics import (
    functions_and_graphs,
    exponentials_logs_and_trig,
    differentiation,
    integration,
    probability_and_statistics,
    logic_and_proof,
    vectors,
)

TOPIC_MODULES: Dict[str, ModuleType] = {
    functions_and_graphs.TOPIC_SLUG: functions_and_graphs,
    exponentials_logs_and_trig.TOPIC_SLUG: exponentials_logs_and_trig,
    differentiation.TOPIC_SLUG: differentiation,
    integration.TOPIC_SLUG: integration,
    probability_and_statistics.TOPIC_SLUG: probability_and_statistics,
    logic_and_proof.TOPIC_SLUG: logic_and_proof,
    vectors.TOPIC_SLUG: vectors,
}

_ALIASES: Dict[str, str] = {}
for _slug, _mod in TOPIC_MODULES.items():
    _ALIASES[_slug.lower()] = _slug
    _ALIASES[_mod.TOPIC_LABEL.lower()] = _slug


def get_topic_module(topic: str) -> ModuleType:
    key = (topic or "").strip().lower()
    if key in _ALIASES:
        return TOPIC_MODULES[_ALIASES[key]]
    for mod in TOPIC_MODULES.values():
        if mod.TOPIC_FILTER_RE.search(topic or ""):
            return mod
    return differentiation


def list_topics() -> List[Dict[str, str]]:
    return [
        {"slug": mod.TOPIC_SLUG, "label": mod.TOPIC_LABEL}
        for mod in TOPIC_MODULES.values()
    ]


def classify_question(
    topic: str,
    question_text: str,
    question_latex: str,
    answer_latex: str = "",
) -> TopicClassification:
    mod = get_topic_module(topic)
    return mod.classify(question_text, question_latex, answer_latex)


__all__ = [
    "TopicClassification",
    "normalize_vce_log_notation",
    "TOPIC_MODULES",
    "get_topic_module",
    "list_topics",
    "classify_question",
    "functions_and_graphs",
    "exponentials_logs_and_trig",
    "differentiation",
    "integration",
    "probability_and_statistics",
    "logic_and_proof",
    "vectors",
]
