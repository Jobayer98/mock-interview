"""Local reviewer corrections are applied in order over the immutable source."""
from __future__ import annotations

import copy
from pathlib import Path
from time import time

from mockinterview.evaluate.evaluator import answer_revision, quote_in_answer
from mockinterview.privacy import redact_answer
from .scorecard import build_scorecard


def reviewed(data: dict) -> dict:
    session = copy.deepcopy(data["session"])
    for revision in data.get("reviews", []):
        q = next((q for q in session["questions"] if q["question_id"] == revision["question_id"]), None)
        if not q or "phase" not in q or not q["answers"] or not q["evaluation"]:
            raise ValueError("No phase evaluation to review")
        if revision["answer_revision"] != answer_revision(q["answers"]):
            raise ValueError("Stale review")
        ev = q["evaluation"]
        evidence = revision["evidence"]
        if not isinstance(evidence, dict) or set(evidence) - {s["id"] for s in ev["signals"]}:
            raise ValueError("Unknown signal")
        for signal in ev["signals"]:
            quote = evidence.get(signal["id"], "")
            if signal["id"] in evidence and (not isinstance(quote, str) or not any(quote_in_answer(quote, a) for a in q["answers"])):
                raise ValueError("Unsupported review quote")
            signal.update(hit=bool(quote), quote=quote)
        score = revision["score"]
        if type(score) is not int or not evidence or not 1 <= score <= min(4, len(evidence) + 1):
            raise ValueError("Invalid review level")
        ev.update(score=score, confidence="reviewed", strengths=[], gaps=[], review_reason=revision["reason"])
    return session


def correct(path: Path, request: dict) -> dict:
    from mockinterview.storage import atomic_write, read_session

    data = read_session(path)
    if data["session"]["ended_reason"] == "crisis":
        raise ValueError("Suppressed assessment")
    history = data.setdefault("reviews", [])
    if request["expected_revision"] != len(history):
        raise ValueError("Review has changed")
    entry = {k: request[k] for k in ("question_id", "answer_revision", "score", "evidence", "reviewer", "reason")}
    for field in ("reason", "reviewer"):
        text = entry[field]
        if not isinstance(text, str) or not text.strip() or len(text) > 500:
            raise ValueError("Reviewer and reason required")
        entry[field] = redact_answer(text.strip())
    entry["at"] = time()
    history.append(entry)
    card = build_scorecard(reviewed(data))
    data.update(report_status="ready", scorecard=card)
    atomic_write(path, data)
    return card
