"""Bound optional questions by the candidate's observed pace, with mandatory coverage first."""
from __future__ import annotations

from statistics import median

from .calibration import target

_CASE_LIMITS = {"technical": 6, "practical": 6, "problem_solving": 4}


def reserve(state) -> float:
    return min(60, state.time_budget_s * 0.1) if state.ask_candidate_questions and state.time_budget_s else 0


def estimate(state) -> float:
    if not state.exchange_times:
        return 45
    # A single outlier is insufficient reason to abandon every remaining competency.
    if len(state.exchange_times) == 1:
        return min(180, max(30, state.exchange_times[0]))
    return max(30, median(state.exchange_times[-5:]))


def record(state, elapsed: float):
    last = state.last_exchange_s
    state.last_exchange_s = elapsed
    if last is not None and elapsed - last >= 5:
        state.exchange_times = [*state.exchange_times, elapsed - last][-5:]


def room_for_probe(state, elapsed: float) -> bool:
    if state.time_budget_s is None:
        return True
    remaining = len(state.questions) - state.index - 1
    seconds = state.time_budget_s - elapsed - reserve(state)
    return seconds >= (remaining + 1) * estimate(state)


def add_case(state, elapsed: float):
    """Extend this competency with a different case, without changing its total score weight."""
    current = state.questions[state.index]
    phase = current.get("phase")
    if not phase or not state.time_budget_s or not state.exchange_times or not state.records[-1]["answers"]:
        return
    if not room_for_probe(state, elapsed):
        return
    remaining = len(state.questions) - state.index - 1
    pace = estimate(state)
    available = state.time_budget_s - reserve(state) - elapsed
    # Preserve time for later phases to explore an answer too.
    if available < (remaining * 2 + 1) * pace or elapsed - state.group_started_s + pace > state.group_budget_s:
        return
    group = [j for j, item in enumerate(state.questions[:state.index + 1]) if item.get("phase") == phase]
    if len(group) >= _CASE_LIMITS.get(phase, 3):
        return
    used = {r["question_id"].removesuffix("+p") for r in state.records}
    seen = {r["topic"] for r in state.records}
    level = target(state.calibration) or current["difficulty"]
    options = [q for q in state.group_options if q["difficulty"] == level
               and q["id"].removesuffix("+p") not in used and q["topic"] not in seen]
    if not options:
        return
    # Leave a fresh topic for each later phase that draws from this same pool.
    topics = {q["topic"] for q in options}
    reserved = 0
    for future in state.questions[state.index + 1:]:
        available = {q["topic"] for q in [future, *future.get("ladder", [])] if q["difficulty"] == level} - seen
        if available and available <= topics:
            reserved += 1
    if len(topics) <= reserved:
        return
    extra = max(options, key=lambda q: (q.get("freshness", 0), q.get("goal_fit", 0)))
    weight = sum(state.questions[j]["phase_weight"] for j in group) / (len(group) + 1)
    for j in group:
        state.questions[j]["phase_weight"] = state.records[j]["phase_weight"] = weight
    state.questions.insert(state.index + 1, dict(extra, phase_weight=weight, extension=True,
                           rubric={int(k): v for k, v in extra["rubric"].items()},
                           phase_budget_s=state.group_budget_s - (elapsed - state.group_started_s)))
