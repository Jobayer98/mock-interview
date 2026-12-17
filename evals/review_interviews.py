"""Offline architecture review. Run with python evals/review_interviews.py from a checkout.

No credentials, saved user data, model calls or microphone required. JSON goes to stdout.
Time is virtual except for the explicitly injected delay experiment.
"""
from __future__ import annotations

import json
import sys
import tempfile
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Event
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from mockinterview.interview import planning
from mockinterview.interview.engine import InterviewEngine, Say
from mockinterview.interview.interviewer import background_decision
from mockinterview.interview.planning import PHASES, Preferences, build_plan
from mockinterview.interview.voice_plan import VoiceChoice
from mockinterview.llm.base import LLMResult
from mockinterview.report.history import recent_practice
from mockinterview.report.scorecard import build_scorecard
from mockinterview.storage import save_completion
from mockinterview.web.server import LocalApp

ANSWER = "I would look at a small example first."
INTRO = "I'm a student. I spent last summer at Northwind Labs."
TECH = ("technical",)
PAIR = ("technical", "practical")


class Script:
    """Scripted outputs deliberately exercise both normal and unreliable provider behavior."""

    def __init__(self, *, draft="", grade=2, read="partial", delay=0):
        self.draft, self.grade, self.read, self.delay = draft, grade, read, delay
        self.grading = Event()
        self.prompts = []

    def complete(self, *, system, prompt, model=None):
        if system.startswith("Independently verify"):
            body = {"supported": []}
        elif "grader" in system:
            self.grading.set()
            time.sleep(self.delay)
            # One irrelevant verbatim quote reused for each credited signal.
            body = {"score": self.grade, "signals": [
                {"id": f"s{i}", "quote": ANSWER, "hit": i < self.grade} for i in range(1, 5)
            ]}
        elif "about their own background" in system:
            body = {"move": "advance"}
        else:
            self.prompts.append(prompt)
            body = {"move": "probe" if self.draft else "advance", "utterance": self.draft,
                    "read": self.read, "remember": ANSWER}
        return LLMResult(json.dumps(body), 0, model="script")


def run_turn(engine, text, choice=None):
    return [action.text for action in engine.step(text, voice_move=choice) if isinstance(action, Say)]


def roles():
    result = {}
    with tempfile.TemporaryDirectory() as directory:
        app = LocalApp(Path(directory), Script(), Script())
        for role, level in [("software engineer", x) for x in ("intern", "junior", "mid", "senior", "lead")] + [
            ("backend engineer", "junior"), ("frontend engineer", "junior"), ("data analyst", "junior"),
            ("data scientist", "senior"), ("product manager", "mid")]:
            try:
                turn = app.dispatch("/start", {"consent": True, "session_id": uuid4().hex,
                                              "preferences": {"role": role, "level": level}})
                result[f"{level} {role}"] = turn["phase"]
            except ValueError as error:
                result[f"{level} {role}"] = str(error)
    return result


def role_runs():
    """Exercise the full conversation for each supported role and experience level."""
    results = {}
    for role, level in planning.PROFILES:
        model = Script()
        prefs = Preferences(role=role, level=level)
        engine = InterviewEngine.new(model, build_plan(prefs, seed=7), calibrate=True, grade_in_background=False)
        intro = next(a.text for a in list(engine.start()) if isinstance(a, Say))
        for answer in ("Good.", INTRO, "skip", "skip"):
            run_turn(engine, answer)
        while engine.state.phase == "question":
            run_turn(engine, ANSWER, VoiceChoice("advance", read="partial"))
        session = list(engine.step("No"))[-1].session
        card = build_scorecard(session)
        results[f"{level} {role}"] = {"intro": intro, "questions": [r["question"] for r in session["questions"]],
                                        "phases": list(card["by_phase"]), "role": card["role"]}
    return results


def job_descriptions():
    """Describe different roles without changing the supported role setting."""
    results = {}
    for jd in ("Junior backend engineer building REST APIs in Django",
               "Junior frontend engineer using React and TypeScript",
               "Data analyst writing SQL queries and Power BI dashboards",
               "Senior software engineer leading distributed systems design"):
        prefs = Preferences(job_description=jd)
        plan = build_plan(prefs, seed=7)
        engine = InterviewEngine.new(Script(), plan, calibrate=True, grade_in_background=False)
        intro = [a.text for a in engine.start() if isinstance(a, Say)][0]
        for reply in ("Good.", INTRO, "skip", "skip"):
            run_turn(engine, reply)
        state = engine.state
        while state.phase == "question":
            run_turn(engine, ANSWER, VoiceChoice("advance", read="partial"))
        results[jd] = {"intro": intro, "topics": [r["topic"] for r in state.records],
                       "matches": planning.candidate_context(prefs, None, planning.phase_bank())["job_topics"]}
        run_turn(engine, "No")
    return results


def timed(minutes, phases, seconds, move):
    """Each virtual time increment covers the whole exchange, including speech and provider time."""
    try:
        plan = build_plan(Preferences(minutes=minutes, phases=phases), seed=7)
    except ValueError as error:
        return {"rejected": str(error)}
    now = 0
    model = Script()
    engine = InterviewEngine.new(model, plan, time_budget_s=minutes * 60, clock=lambda: now,
                                 calibrate=True, grade_in_background=False, phrasing_seed=2)
    list(engine.start())
    spent = Counter()
    # Short warm-up, then an introduction, project, challenge and goals if requested.
    replies = iter([("Good, thanks.", 10), (INTRO, 30), ("I built a booking portal.", 30),
                    ("Avoiding duplicate reservations.", 20), ("Backend engineering.", 10)])
    left_at_close = None
    for _ in range(100):
        state = engine.state
        phase = state.phase
        if phase == "finished":
            break
        proposal = None
        if phase == "question":
            phase = state.records[-1]["phase"]
            text, dt = ANSWER, seconds
            proposal = VoiceChoice(move, read="partial")
        elif phase == "closing":
            left_at_close = minutes * 60 - now
            text, dt = "No, thank you.", 10
        else:
            text, dt = next(replies)
        spent[phase] += dt
        now += dt
        run_turn(engine, text, proposal)
    assert engine.state.phase == "finished"
    return {"elapsed_s": now, "remaining_at_qa_s": left_at_close, "seconds_by_stage": dict(spent),
            "scored_stages_reached": len({r["phase"] for r in state.records}), "questions": len(state.records), "probes": sum(len(r["followups"]) for r in state.records),
            "reason": state.ended_reason}


def rotation(difficulty, *, goals="", keep_history=True, sessions=24):
    """Use actual saved transcripts, history normalization and calibrated runtime selection."""
    ids, levels, probes = [], [], []
    with tempfile.TemporaryDirectory() as directory:
        folder = Path(directory)
        for seed in range(sessions):
            previous, openers, background = recent_practice(folder) if keep_history else ((), (), ())
            plan = build_plan(Preferences(difficulty=difficulty, goals=goals), seed=seed, previous=previous,
                              openers=openers, background=background)
            engine = InterviewEngine.new(Script(), plan, calibrate=True, grade_in_background=False, phrasing_seed=seed)
            list(engine.start())
            for reply in ("Fine.", "I'm a junior developer working with PostgreSQL.", "skip", "skip"):
                run_turn(engine, reply)
            state = engine.state
            assert state.records[0]["phase"] == "technical"
            ids.append(state.records[0]["question_id"])
            levels.append(state.records[0]["difficulty"])
            run_turn(engine, ANSWER, VoiceChoice("clarify", read="partial"))
            probes.extend(state.records[0]["followups"])
            while state.phase == "question":
                run_turn(engine, ANSWER, VoiceChoice("advance", read="partial"))
            session = list(engine.step("No"))[-1].session
            session["started_at"] = seed
            save_completion(session, folder)
    return {"technical": ids, "unique": len(set(ids)), "difficulty": dict(Counter(levels)),
            "adjacent_repeats": sum(a == b for a, b in zip(ids, ids[1:])),
            "first_repeat": next((i+1 for i, q in enumerate(ids) if q in ids[:i]), None),
            "probes": dict(Counter(probes))}


def memory(minutes, phases):
    model = Script()
    now = 0
    engine = InterviewEngine.new(model, build_plan(Preferences(minutes=minutes, phases=phases), seed=2),
                                 clock=lambda: now, time_budget_s=minutes * 60, grade_in_background=False)
    list(engine.start())
    for reply in ("Good.", INTRO, "I built a small portal.", "Preventing duplicates.", "Backend work."):
        now += 10
        run_turn(engine, reply)
    step = 0
    while engine.state.phase == "question":
        now += min(90, int((minutes * 60 - 150) / (2 * len(phases))))
        run_turn(engine, "Correction, I was at Southbank Labs." if step == 0 else ANSWER)
        step += 1
        if step == 2:
            snapshot = json.loads(json.dumps(engine.snapshot()))
            engine = InterviewEngine.restore(model, snapshot, clock=lambda: now, grade_in_background=False)
    state = engine.state
    return {"correction_after_restore": ["Southbank" in p for p in model.prompts[2:]], "elapsed_s": now, "intro_in_transcript": any("Northwind" in e.get("text", "") for e in state.events),
            "intro_in_turn_prompt": ["Northwind" in p for p in model.prompts],
            "phases": [r["phase"] for r in state.records]}


def reliability():
    draft = "Why did you choose Kubernetes for your deployment at Acme?"
    # Replay the precise benchmark question, independent of changes in topic rotation.
    plan = build_plan(Preferences(phases=TECH, goals="SQL"), seed=3)
    sql = next(q for q in [plan[0], *plan[0]["ladder"]] if q["id"] == "tech_sql_joins")
    plan = [{k: v for k, v in sql.items() if k not in ("alternatives", "ladder")}]
    engine = InterviewEngine.new(Script(draft=draft, grade=4), plan, warmup=False, grade_in_background=False)
    list(engine.start())
    lines = run_turn(engine, ANSWER)
    if engine.state.phase == "question":
        run_turn(engine, "skip")
    session = list(engine.step("No"))[-1].session
    card = build_scorecard(session)
    unverified = "Why did you deploy the portal to production?"
    background = background_decision("probe", unverified, "portal", "partial", "I designed a portal.")
    return {"question": session["questions"][0]["question"], "answer": ANSWER, "spoken": lines,
            "unsupported_text_draft_spoken": draft in lines, "background_draft": background.utterance,
            "score_from_reused_irrelevant_quote": card["overall"], "credited": card["questions"][0]["signals_hit"]}


def calibration():
    results = {}
    for asynchronous in (False, True):
        engine = InterviewEngine.new(Script(grade=2, read="strong"), build_plan(Preferences(phases=PAIR), seed=1),
                                     calibrate=True, warmup=False, grade_in_background=asynchronous)
        list(engine.start())
        run_turn(engine, ANSWER)
        run_turn(engine, "stop")
        state = engine.state
        results["background" if asynchronous else "inline"] = {
            "next_difficulty": state.records[1]["difficulty"], "eventual_score": state.records[0]["evaluation"]["score"],
            "decision": state.calibration["path"][0]}
    return results


def blocking():
    """Measure whether one deliberately slow grade delays another session's read."""
    with tempfile.TemporaryDirectory() as directory, ThreadPoolExecutor(2) as pool:
        model = Script(delay=0.5)
        app = LocalApp(Path(directory), model, model)
        a, b = ({"consent": True, "session_id": uuid4().hex, "preferences": {"phases": PAIR}} for _ in range(2))
        for user in (a, b):
            app.dispatch("/start", user)
        app.dispatch("/answer", dict(a, seq=1, text="Go straight to the technical questions."))
        start = time.monotonic()
        first = pool.submit(app.dispatch, "/answer", dict(a, seq=2, text=ANSWER))
        assert model.grading.wait(5)
        other = time.monotonic()
        app.dispatch("/current", b)
        delay = time.monotonic() - other
        assert first.result()["number"] == 2
        return {"grade_delay_ms": 500, "both_finished_ms": round(1000*(time.monotonic()-start)),
                "unrelated_read_ms": round(1000*delay)}


def main():
    bank = planning.phase_bank()
    minutes = (10, 15, 20, 30, 45, 60)
    results = {"roles": roles(), "role_runs": role_runs(), "job_descriptions": job_descriptions(),
               "bank": {p: dict(Counter(q["difficulty"] for q in bank if q["phase"] == p)) for p in PHASES},
               "stress_20min": timed(20, PHASES, 300, "probe"),
               "timing": {f"{m}min_{label}": timed(m, phases, seconds, move) for m in minutes
                          for label, phases, seconds, move in [
                              ("full_brief", PHASES, 45, "advance"), ("full_probes", PHASES, 60, "probe"),
                              ("full_long", PHASES, 210, "probe"), ("pair_probes", PAIR, 60, "probe")]},
               "memory": {m: memory(m, PHASES) for m in minutes},
               "rotation": {level: rotation(level) for level in planning.DIFFICULTIES},
               "sql_goal": rotation("standard", goals="SQL"),
               "fresh": rotation("standard", keep_history=False),
               "reliability": reliability(), "calibration": calibration(), "blocking": blocking()}
    print(json.dumps(results, indent=2))


if __name__ == "__main__":
    main()
