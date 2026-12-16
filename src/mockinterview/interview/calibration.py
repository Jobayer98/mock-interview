"""Keep the interview at a level the candidate can work at: easier after a miss, harder after a strong answer.

Code decides the level (I7). A model's impression of an answer is only evidence for that decision. It is never spoken and
never part of the score, and the interviewer's wording stays neutral whatever the level (I17).
"""
from __future__ import annotations

LEVELS = ("foundation", "standard", "stretch")
READS = {"strong": 0.9, "partial": 0.55, "weak": 0.2, "none": 0.0}
STEP_UP = 0.75  # a rubric score of 4, or a strong read
STEP_DOWN = 0.35  # a rubric score of 2 or less, a weak read, or a declined question


def rank(difficulty: str | None) -> int:
    return LEVELS.index(difficulty) if difficulty in LEVELS else 1


def clean_read(value) -> str | None:
    return value if isinstance(value, str) and value in READS else None


def begin(requested: str | None) -> dict:
    """Start where the candidate asked to start. One step at a time from there."""
    return {"level": rank(requested), "start": rank(requested), "path": []}


def target(calibration: dict | None) -> str | None:
    return LEVELS[calibration["level"]] if calibration else None


def outcome(rec: dict) -> tuple[float, str] | None:
    """How the closed question went, from the best evidence available now. None means no evidence, so no change."""
    if not rec["answers"]:
        return 0.0, "declined"
    evaluation = rec.get("evaluation")
    if evaluation and isinstance(evaluation.get("score"), int):
        return (evaluation["score"] - 1) / 3, "grade"
    reads = [READS[r] for r in rec.get("reads", []) if r in READS]
    if reads:
        return reads[-1], "read"  # the last read reflects the answer after any follow-up
    return None


def update(calibration: dict, rec: dict) -> None:
    result = outcome(rec)
    before = calibration["level"]
    if result is not None:
        value, source = result
        if value >= STEP_UP:
            calibration["level"] = min(before + 1, len(LEVELS) - 1)
        elif value <= STEP_DOWN:
            calibration["level"] = max(before - 1, 0)
    else:
        value, source = None, "none"
    calibration["path"].append({
        "question_id": rec["question_id"], "difficulty": rec.get("difficulty"), "outcome": None if value is None else round(value, 2),
        "source": source, "from": LEVELS[before], "to": LEVELS[calibration["level"]],
    })
