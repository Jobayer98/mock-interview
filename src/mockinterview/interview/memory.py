"""Retrieve short source excerpts from this session. Never pass this context to the grader."""
from __future__ import annotations

import re

from .adaptive import concepts

_CORRECTION = re.compile(r"\b(?:actually|correction|i meant|let me correct|i misspoke|to clarify)\b", re.I)


def retrieve(state, question):
    """Preserve the introduction and corrections even when recent follow-ups fill the rolling window."""
    intro = (state.warmup_record or {}).get("answer")
    selected = []
    if intro:
        selected.append(" ".join(intro.split()[:80]))
    terms = concepts(question["question"] + " " + " ".join(question.get("topic_keywords", [])))
    snippets = []
    for event in state.events:
        if event["type"] != "candidate" or event["reply_kind"] not in {"answer", "continuation"}:
            continue
        if event["question_id"] == question["id"]:
            continue
        for line in re.split(r"(?<=[.!?])\s+", event["text"][:2500]):
            overlap = len(terms & concepts(line))
            correction = bool(_CORRECTION.search(line))
            if correction or overlap:
                snippets.append((correction, overlap, event["seq"], " ".join(line.split()[:40])))
    for _, _, _, quote in sorted(snippets, reverse=True)[:3]:
        if quote and not any(quote in existing for existing in selected):
            selected.append(quote)
    for previous, quote in state.memory:
        if previous != question["id"] and quote and not any(quote in existing for existing in selected):
            selected.append(quote)
    return selected
