"""Regression tests for the engineering review. No credentials or real candidate data."""
import json
from concurrent.futures import ThreadPoolExecutor
from threading import Event
from uuid import uuid4

import pytest

from evals import review_interviews as audit
from mockinterview.interview import planning
from mockinterview.interview.engine import InterviewEngine
from mockinterview.interview.interviewer import background_decision
from mockinterview.interview.voice_plan import VoiceChoice
from mockinterview.report.history import recent_practice
from mockinterview.report.scorecard import build_scorecard
from mockinterview.storage import read_checkpoint
from mockinterview.web.server import LocalApp


def test_unrelated_quote_and_invented_work_do_not_reach_the_candidate():
    result = audit.reliability()
    assert result["score_from_reused_irrelevant_quote"] is None and result["credited"] == 0
    assert not result["unsupported_text_draft_spoken"] and not result["background_draft"]
    assert not background_decision("probe", "How would you improve your deployment of the portal?",
                                   "portal", "partial", "I designed a portal.").utterance
    assert background_decision("probe", "How did you deploy the portal?", "portal", "partial",
                               "I deployed the portal.").utterance


def test_calibration_independent_of_worker_timing():
    results = audit.calibration()
    assert results["inline"] == results["background"]
    assert results["inline"]["next_difficulty"] == "stretch"


def test_role_matrix_includes_real_questions_and_complete_scorecards():
    results = audit.role_runs()
    assert len(results) == len(planning.PROFILES) == 10
    for role, run in results.items():
        assert role in run["intro"].lower() and run["role"] == role
        assert run["phases"] == list(planning.PHASES)
        assert len(set(run["questions"])) == len(planning.PHASES)
        assert not any("practice" in q.lower() for q in [run["intro"], *run["questions"]])
    assert len({r["questions"][0] for r in results.values()}) == len(results)


@pytest.mark.parametrize("minutes", [10, 15, 20, 30, 45, 60])
def test_pacing_and_context_after_reconnect(minutes):
    run = audit.timed(minutes, planning.PHASES, 60, "probe")
    assert run["scored_stages_reached"] == 6 and run["remaining_at_qa_s"] >= 60
    assert run["elapsed_s"] <= minutes * 60
    if minutes >= 30:
        assert run["questions"] > 6
    context = audit.memory(minutes, planning.PHASES)
    for key in ("intro_in_turn_prompt", "correction_after_restore"):
        assert context[key] and all(context[key])


def test_time_pressure_keeps_closing_and_does_not_assume_full_coverage():
    run = audit.timed(20, planning.PHASES, 300, "probe")
    assert run["reason"] == "time" and run["scored_stages_reached"] < 6
    assert run["remaining_at_qa_s"] >= 60


def test_extra_cases_preserve_the_original_score_weights_across_restores():
    now = 0
    model = audit.Script()
    plan = planning.build_plan(planning.Preferences(minutes=60), seed=7)
    weights = {q["phase"]: q["phase_weight"] for q in plan}
    engine = InterviewEngine.new(model, plan, clock=lambda: now, time_budget_s=3600,
                                 grade_in_background=False, warmup=False, calibrate=True)
    list(engine.start())
    while engine.state.phase == "question":
        now += 60
        audit.run_turn(engine, audit.ANSWER, VoiceChoice("advance", read="partial"))
        if len(engine.state.records) == 2:
            engine = InterviewEngine.restore(model, json.loads(json.dumps(engine.snapshot())),
                                             clock=lambda: now, grade_in_background=False)
    session = list(engine.step("No"))[-1].session
    card = build_scorecard(session)
    assert len(session["questions"]) > 6 and card["overall"] == 2
    for phase, weight in weights.items():
        items = [q for q in session["questions"] if q["phase"] == phase]
        assert sum(q["phase_weight"] for q in items) == pytest.approx(weight)
        assert len({q["question_id"] for q in items}) == len(items)


def test_technical_rotation_uses_history_and_diversifies_fresh_starts():
    repeated = audit.rotation("standard", sessions=9)
    assert repeated["unique"] == 9 and len(repeated["probes"]) == 6
    fresh = audit.rotation("standard", keep_history=False, sessions=10)
    assert fresh["unique"] >= 2


def test_text_grade_runs_after_commit_and_cannot_block_another_session(tmp_path):
    release = Event()

    class Paused(audit.Script):
        def complete(self, **kwargs):
            if "grader" in kwargs["system"]:
                self.grading.set()
                assert release.wait(8)
            return super().complete(**kwargs)

    model = Paused()
    app = LocalApp(tmp_path, model, model)
    a, b = (dict(session_id=uuid4().hex, consent=True, preferences={"phases": audit.PAIR}) for _ in range(2))
    for user in (a, b):
        app.dispatch("/start", user, scope="first")
    app.dispatch("/answer", dict(a, seq=1, text="Go straight to the technical questions."))
    with ThreadPoolExecutor(2) as pool:
        try:
            turn = pool.submit(app.dispatch, "/answer", dict(a, seq=2, text=audit.ANSWER))
            assert model.grading.wait(3)
            assert turn.result(timeout=2)["number"] == 2
            assert pool.submit(app.dispatch, "/current", b).result(timeout=2)["phase"] == "rapport"
            checkpoint = read_checkpoint(tmp_path / "active" / (a["session_id"] + ".json"))
            assert checkpoint["state"]["pending_grades"] == [0]
            end = app.dispatch("/answer", dict(a, seq=3, text="stop"))
            assert end["finished"] and end["report_pending"]
        finally:
            release.set()
    app.dispatch("/report", a)
    assert recent_practice(tmp_path, scope="first", role="junior software engineer")[0]
    assert not recent_practice(tmp_path, scope="other")[0]
    assert not recent_practice(tmp_path, scope="first", role="lead software engineer")[0]


def test_active_tabs_reserve_initial_questions_without_crossing_browser_scope(tmp_path):
    app = LocalApp(tmp_path, audit.Script(), audit.Script())
    def start(_):
        sid = uuid4().hex
        app.dispatch("/start", dict(session_id=sid, preferences={"goals": "SQL"}, consent=True), scope="same")
        return read_checkpoint(tmp_path / "active" / (sid + ".json"))["state"]["questions"][0]["id"]
    with ThreadPoolExecutor(3) as pool:
        ids = list(pool.map(start, range(3)))
    assert len(set(ids)) == 3
    assert not recent_practice(tmp_path, include_active=True, scope="different")[0]
    assert set(ids) <= set(recent_practice(tmp_path, include_active=True, scope="same")[0])


def test_late_prompt_keeps_correction_after_restore_at_minute_49():
    now = 0
    model = audit.Script()
    engine = InterviewEngine.new(model, planning.build_plan(planning.Preferences(minutes=60), seed=7),
                                 time_budget_s=3600, clock=lambda: now, grade_in_background=False)
    list(engine.start())
    for reply in ("Good.", audit.INTRO, "skip", "skip"):
        audit.run_turn(engine, reply)
    while engine.state.records[-1]["phase"] != "behavioral":
        now += 70
        audit.run_turn(engine, audit.ANSWER)
    now = 49 * 60
    audit.run_turn(engine, "Correction, I was at Southbank Labs.")
    assert engine.state.records[-1]["phase"] == "adaptability"
    restored = InterviewEngine.restore(model, json.loads(json.dumps(engine.snapshot())),
                                       clock=lambda: now, grade_in_background=False)
    model.prompts.clear()
    now += 60
    audit.run_turn(restored, audit.ANSWER)
    assert "Northwind" in model.prompts[0] and "Southbank" in model.prompts[0]


def test_adversarial_grader_and_followups_stay_out_of_the_interview():
    from evals.retest_interviews import regressions

    assert list(regressions()) == []


@pytest.mark.parametrize("answer", [
    "I designed the portal.",
    "I would deploy the portal if it were ready.",
    "I did not deploy the portal.",
    "My colleague deployed the portal.",
    "I deployed a shop and designed the portal.",
    "I deployed the portal. Actually, I only designed it.",
])
def test_actions_require_the_right_subject_and_project(answer):
    result = background_decision("probe", "How did you deploy the portal?", "portal", "partial", answer)
    assert result.move == "advance"


@pytest.mark.parametrize("answer,draft", [
    ("I deployed the portal.", "How did you deploy the portal?"),
    ("I solved the portal problem.", "How did you solve the portal problem?"),
    ("I launched the portal.", "What did you learn from launching the portal?"),
    ("I designed the portal.", "How would you scale the portal?"),
    ("I designed the portal.", "What if traffic doubled after launching the portal?"),
])
def test_confirmed_actions_and_clear_hypotheticals_still_work(answer, draft):
    result = background_decision("probe", draft, "portal", "partial", answer)
    assert result.utterance == draft


def test_competing_quotes_do_not_disable_unrelated_evidence():
    from mockinterview.evaluate.evaluator import independent_evidence

    spans = {"s1": "Rows with matches", "s2": "matches only", "s3": "unmatched rows are kept"}
    assert independent_evidence(spans, ["Rows with matches only.", "Unmatched rows are kept."]) == {
        "s3": "unmatched rows are kept"}
    independent = {"s1": "only matching rows", "s2": "all left rows"}
    assert independent_evidence(independent, ["Only matching rows versus all left rows."]) == independent


@pytest.mark.parametrize("role,level", planning.PROFILES)
def test_long_interviews_have_enough_distinct_cases_for_probing(role, level):
    from evals.retest_interviews import matrix_case

    elapsed = matrix_case(role, level, 60, (60,), 60)
    assert 48 * 60 <= elapsed <= 60 * 60
