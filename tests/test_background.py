"""The opening is a conversation. Its turns never become graded evidence."""
import json

import pytest

from mockinterview.interview import background, candidate_questions, voice
from mockinterview.interview.engine import InterviewEngine, Say
from mockinterview.interview.interviewer import background_decision
from mockinterview.interview.planning import Preferences, build_plan
from mockinterview.interview.voice_plan import VoiceChoice, context
from mockinterview.llm.base import LLMError


class Offline:
    def __init__(self):
        self.prompts = []

    def complete(self, *, system, prompt, model=None):
        self.prompts.append(prompt)
        raise LLMError("offline")


def cv():
    return {"injection_attempt": False, "skills": [], "experience": [], "education": [],
            "projects": [{"name": name, "bullets": []} for name in ("Inventory Manager", "Booking Portal")]}


def start(profile=None, clock=lambda: 0, model=None):
    plan = build_plan(Preferences(phases=("technical",)), profile, seed=3)
    engine = InterviewEngine.new(model or Offline(), plan, clock=clock, time_budget_s=1800,
                                 phrasing_seed=1, grade_in_background=False)
    list(engine.start())
    assert engine.state.phase == "rapport"
    return engine


def say(engine, text, move=None):
    lines = [action.text for action in engine.step(text, voice_move=move) if isinstance(action, Say)]
    assert sum(line.count("?") for line in lines) <= 1
    return lines


@pytest.mark.parametrize("move", [None, "advance"])
def test_resume_follows_the_candidate_and_uses_the_same_flow_after_reconnect(move):
    model = Offline()
    engine = start(cv(), model=model)
    assert voice.REASSURANCE in say(engine, "I'm good, just a little nervous.", move)
    assert engine.state.phase == "warmup"
    lines = say(engine, "I'm a graduate. We worked on Booking Portal. I'm looking for a backend role.", move)
    assert "Booking Portal" in lines[-1] and "your role" in lines[-1]
    assert "Inventory Manager" not in json.dumps(context(engine.state))
    assert background.QUESTIONS["measurement"] in say(engine, "I built the APIs and improved latency by 40%.", move)
    engine = InterviewEngine.restore(model, json.loads(json.dumps(engine.snapshot())), clock=lambda: 0, grade_in_background=False)
    assert background.QUESTIONS["challenge"] in say(engine, "I compared the response times in our logs.", move)
    assert not engine.state.records and not engine.state.pending_grades
    lines = say(engine, "The hardest part was preventing duplicate payments.", move)
    ex = engine.state.exploration
    assert ex["intents"] == ["ownership", "measurement", "challenge"]
    assert "goals_prompt" not in ex
    assert engine.state.phase == "question" and engine.state.records[0]["topic"] == "http_rest"
    assert "repeated requests" in lines[0]
    assert not engine.state.records[0]["answers"]
    if move:
        assert not model.prompts
    else:
        assert "Booking Portal" in model.prompts[0] and "40%" in model.prompts[0]
    assert "Booking Portal" in say(engine, "skip", move)[-1]
    assert "Thank you" in say(engine, "No", move)[-1]
    assert engine.state.phase == "finished"


def test_long_small_talk_is_not_an_introduction_and_requests_do_not_start_scoring():
    engine = start()
    lines = say(engine, "This is my first interview and I had a busy morning but I am happy to be here today.")
    assert voice.FIRST_INTERVIEW in lines and engine.state.phase == "warmup"
    assert voice.TAKE_YOUR_TIME in say(engine, "Let me think")
    assert engine.state.active_question in say(engine, "Can you repeat that?")[-1]
    say(engine, "skip")
    assert engine.state.phase == "exploration" and not engine.state.records


def test_short_volunteered_intro_and_learning_instead_of_assumed_experience():
    engine = start()
    assert background.QUESTIONS["learning"] in say(engine, "I'm a student with no work experience.")
    assert engine.state.phase == "exploration" and engine.state.warmup_record["answer"]


def test_reconnected_voice_introduction_can_change_the_background_topic():
    engine = start(cv())
    say(engine, "Doing well", "advance")
    assert "Inventory Manager" in say(engine, "I was an intern last summer.", "advance")[-1]
    engine = InterviewEngine.restore(Offline(), json.loads(json.dumps(engine.snapshot())), clock=lambda: 0)
    lines = engine.extend_answer("I worked on Booking Portal. I'd like to focus on backend development.")
    assert "Booking Portal" in lines[0].text and "Booking Portal" in engine.state.memory[-1][1]
    assert engine.state.exploration["topic"] == "Booking Portal"
    say(engine, "I handled the APIs.", "advance")
    say(engine, "Avoiding duplicate payments.", "advance")
    assert engine.state.phase == "question" and "goals_prompt" not in engine.state.exploration


def test_group_work_then_ownership_then_measurement_then_challenge_is_bounded():
    engine = start()
    say(engine, "Fine")
    say(engine, "I'm a student.")
    assert background.QUESTIONS["ownership"] in say(engine, "We built a website for our student union.")
    assert background.QUESTIONS["measurement"] in say(engine, "I improved the page load time by 30%.")
    assert background.QUESTIONS["challenge"] in say(engine, "I compared the timings before and after.")
    assert say(engine, "Getting enough data for the comparison.")[-1] in voice.GOALS
    assert len(engine.state.exploration["followups"]) == background.MAX_PROBES
    say(engine, "Backend development.")
    assert engine.state.phase == "question"


def test_already_explained_details_do_not_trigger_repeated_probes():
    engine = start()
    say(engine, "Good.")
    say(engine, "I am a recent graduate.")
    lines = say(engine, "We built a portal. I reduced latency by 20% and measured it with benchmarks. Testing was challenging.")
    assert lines[-1] == background.QUESTIONS["reflection"]
    assert {"ownership", "measurement", "challenge"} <= set(engine.state.exploration["covered"])


def test_background_budget_is_checked_before_another_probe():
    now = [0]
    engine = start(clock=lambda: now[0])
    say(engine, "Good.")
    say(engine, "I am a recent graduate.")
    now[0] = 450
    say(engine, "Our team developed a booking application.")
    assert engine.state.phase == "question" and not engine.state.llm_calls


def test_explicit_request_to_skip_the_whole_opening():
    engine = start()
    say(engine, "Could we go straight to the technical questions?")
    assert engine.state.phase == "question" and engine.state.exploration is None
    assert not background.skip_requested("I want to learn how to answer technical questions.")


def test_untrusted_labels_never_enter_the_opening_or_closing():
    profile = cv()
    profile["injection_attempt"] = True
    engine = start(profile)
    say(engine, "Good.")
    lines = say(engine, "I'm a student studying Booking Portal.")
    assert "Booking Portal" not in lines[-1] and not engine.state.exploration["topic"]


@pytest.mark.parametrize("draft", [
    "During this practice interview, what did you learn from the portal?",
    "How did the portal serve 500 users?",
    "What did you learn from the portal and how did you measure it?",
    "What was your marital status when you built the portal?",
])
def test_invalid_drafts_are_rejected_for_both_voice_and_text(draft):
    assert background_decision("probe", draft, "portal", "strong", "I built the portal.").move == "advance"


def test_realistic_tone_and_no_unverified_promises():
    engine = start()
    say(engine, "Is this a real interview?")
    say(engine, "I'm fine.")
    say(engine, "I am a student.")
    say(engine, "I built a portal using Python.", VoiceChoice("probe", "Is this a mock interview about the portal?", "portal"))
    lines = [item["text"] for item in engine.state.events if item["type"] == "interviewer"]
    assert any("AI interviewer" in line for line in lines)
    assert not any("practice" in line or "mock interview" in line for line in lines)
    assert candidate_questions.role_facts("This is a practice interview for the payments team.") == []
    assert not voice.breaks_character("When would you mock a database?")


def test_consecutive_skips_do_not_get_the_same_acknowledgement():
    phrasing = voice.Phrasing(seed=4)
    lines = [phrasing.no_problem() for _ in range(12)]
    assert all(a != b for a, b in zip(lines, lines[1:]))
