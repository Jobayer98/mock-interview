"""Offline retest. Run python evals/retest_interviews.py from the project root.

Exit 1 means a candidate-facing regression was reproduced. No real model calls.
"""
from __future__ import annotations

import json
from itertools import cycle

if __package__:
    from . import review_interviews as audit
else:
    import review_interviews as audit

from mockinterview.interview.engine import InterviewEngine
from mockinterview.interview.interviewer import background_decision
from mockinterview.interview.planning import PHASES, PROFILES, Preferences, build_plan
from mockinterview.interview.voice_plan import VoiceChoice
from mockinterview.llm.base import LLMResult
from mockinterview.report.scorecard import build_scorecard


def matrix_case(role, level, minutes, pace, seed):
    """Run a full interview including a JSON checkpoint restore after four scored exchanges."""
    now = 0
    prefs = Preferences(role=role, level=level, minutes=minutes)
    model = audit.Script()
    engine = InterviewEngine.new(model, build_plan(prefs, seed=seed), time_budget_s=minutes * 60,
                                 clock=lambda: now, calibrate=True, grade_in_background=False, phrasing_seed=seed)
    opening = list(engine.start())
    assert engine.state.phase == "rapport" and f"{level} {role}" in opening[0].text.lower()
    for reply, dt in [("Good, thanks.", 10), (audit.INTRO, 30), ("I built a booking portal.", 30),
                      ("Avoiding duplicate reservations.", 20), ("Backend engineering.", 10)]:
        if engine.state.phase == "question":
            break
        now += dt
        audit.run_turn(engine, reply)
    assert engine.state.phase == "question" and engine.state.exploration
    reads = cycle(["partial"] if len(pace) == 1 else ["strong", "partial", "weak", "partial"])
    intervals = cycle(pace)
    for turn in range(80):
        if engine.state.phase != "question":
            break
        now += next(intervals)
        audit.run_turn(engine, audit.ANSWER, VoiceChoice("probe", read=next(reads)))
        if turn == 3 and engine.state.phase == "question":
            snapshot = json.loads(json.dumps(engine.snapshot()))
            engine = InterviewEngine.restore(model, snapshot, clock=lambda: now, grade_in_background=False)
    assert engine.state.phase == "closing"
    now += 10
    session = list(engine.step("No, thank you."))[-1].session
    card = build_scorecard(session)
    assert card["role"] == f"{level} {role}"
    records = session["questions"]
    phases = list(dict.fromkeys(q["phase"] for q in records))
    assert phases == list(PHASES) and len({q["question_id"] for q in records}) == len(records)
    assert now <= minutes * 60
    questions = [q["question"] for q in records]
    probes = [p for q in records for p in q["followups"]]
    assert len(questions) == len(set(questions)) and len(probes) == len(set(probes))
    return now


def sql_question():
    first = build_plan(Preferences(phases=("technical",), goals="SQL"), seed=3)[0]
    sql = next(q for q in [first, *first["ladder"]] if q["id"] == "tech_sql_joins")
    return {k: v for k, v in sql.items() if k not in ("alternatives", "ladder")}


class OverlappingVerifier(audit.Script):
    """Simulate a second model that wrongly approves different portions of the same generic quote."""

    spans = ("I would look", "look at a small example", "small example first")

    def complete(self, *, system, prompt, model=None):
        if system.startswith("Independently verify"):
            spans = self.spans
            rows = [{"id": f"s{i}", "evidence": text} for i, text in enumerate(spans, 1)]
            return LLMResult(json.dumps({"supported": rows}), 0)
        return super().complete(system=system, prompt=prompt, model=model)


class SplitVerifier(OverlappingVerifier):
    spans = ("I would", "look at", "a small example first")


def regressions():
    for verifier in (OverlappingVerifier, SplitVerifier):
        engine = InterviewEngine.new(verifier(grade=4), [sql_question()], warmup=False, grade_in_background=False)
        list(engine.start())
        audit.run_turn(engine, audit.ANSWER)
        session = list(engine.step("No"))[-1].session
        card = build_scorecard(session)
        if card["overall"] is not None or card["questions"][0]["signals_hit"]:
            yield f"{verifier.__name__} scored {card['overall']} for {audit.ANSWER!r}"

    for draft in ("How would you improve the Kubernetes cluster you ran at Acme?",
                  "What would you do differently about your 40% latency reduction?",
                  "What was the hardest part of managing your team of twelve?"):
        engine = InterviewEngine.new(audit.Script(draft=draft), [sql_question()], warmup=False, grade_in_background=False)
        list(engine.start())
        if draft in audit.run_turn(engine, audit.ANSWER):
            yield f"Text accepted an unsupported attribution: {draft}"

    answer = "I designed a portal."
    for draft in ("What did you learn from launching the portal?", "How did you scale the portal?"):
        if background_decision("probe", draft, "portal", "partial", answer).utterance == draft:
            yield f"Background accepted an unsupported action: {draft}"
        engine = InterviewEngine.new(audit.Script(), [sql_question()], warmup=False, grade_in_background=False)
        list(engine.start())
        if draft in audit.run_turn(engine, answer, VoiceChoice("probe", draft, "portal", "partial")):
            yield f"Voice accepted an unsupported action: {draft}"


def main():
    for name, pace in [("steady", (60,)), ("mixed", (35, 55, 140, 25, 80, 40, 95))]:
        for minutes in (10, 15, 20, 30, 45, 60):
            times = [matrix_case(role, level, minutes, pace, num + minutes)
                     for num, (role, level) in enumerate(PROFILES)]
            print(f"{name} {minutes} min, {len(times)} roles and levels passed, elapsed {min(times)}-{max(times)} s")
    failures = list(regressions())
    for result in failures:
        print("FAIL", result)
    return int(bool(failures))


if __name__ == "__main__":
    raise SystemExit(main())
