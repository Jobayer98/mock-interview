"""Live speech: an answer given in pieces stays one answer, and a question never closes before it was answered."""
import json

import pytest

from mockinterview.interview import voice
from mockinterview.interview.engine import InterviewEngine, Say
from mockinterview.interview.planning import Preferences, build_plan
from mockinterview.interview.voice_plan import VoiceChoice
from mockinterview.llm.base import LLMError

ADVANCE = VoiceChoice("advance", read="partial")
LONG = "For the front end I chose Next.js and for the back end NestJS with PostgreSQL and for caching"
REST = "I used Redis, and BullMQ handled the background jobs."


class Grader:
    def __init__(self):
        self.prompts = []

    def complete(self, *, system, prompt, model=None):
        self.prompts.append(prompt)
        raise LLMError("no model here")


def opened(*phases, warmup=False, explore=False, llm=None):
    llm = llm or Grader()
    plan = build_plan(Preferences(phases=phases or ("technical", "practical")), seed=3)
    engine = InterviewEngine.new(llm, plan, warmup=warmup or explore, explore=explore, grade_in_background=False, phrasing_seed=1)
    list(engine.start())
    return engine


def say(engine, text, move=ADVANCE):
    return [a.text for a in engine.step(text, voice_move=move) if isinstance(a, Say)]


def test_words_spoken_over_the_next_question_join_the_previous_answer_and_the_question_is_asked_again():
    llm = Grader()
    engine = opened(llm=llm)
    say(engine, LONG)
    question = engine.state.questions[1]["question"]
    assert engine.state.index == 1
    actions = engine.extend_answer(REST)
    assert engine.state.records[0]["answers"] == [f"{LONG} {REST}"] and engine.state.records[1]["answers"] == []
    assert engine.state.index == 1 and actions[0].text == voice.ADDED.format(question=question)
    assert REST in llm.prompts[-1]  # graded again with the whole answer
    assert engine.state.pending_grades == []
    say(engine, "I would look at the logs and then at the cache.")
    assert engine.state.phase == "closing" and "Redis" not in engine.state.records[1]["answers"][0]


def test_a_background_answer_can_be_finished_after_the_career_question_started():
    engine = opened(explore=True)
    for text in ("Good, thanks.", "I'm a student.", "I built a small CRM to learn the architecture."):
        say(engine, text)
    say(engine, LONG)
    assert engine.state.active_question in voice.GOALS
    engine.extend_answer(REST)
    assert engine.state.exploration["answers"][-1].endswith(REST) and engine.state.active_question in voice.GOALS
    assert engine.state.phase == "exploration"


@pytest.mark.parametrize("text", ["stop", "skip", "Can you repeat the question?", "I don't know"])
def test_a_request_is_never_mistaken_for_the_rest_of_an_answer(text):
    engine = opened()
    say(engine, LONG)
    assert engine.extend_answer(text) is None


def test_there_is_nothing_to_extend_after_a_declined_question():
    engine = opened()
    say(engine, "skip")
    assert engine.extend_answer(REST) is None


def test_a_fragment_does_not_close_a_scored_question_and_is_kept():
    engine = opened()
    assert say(engine, "Bull MQ") == [voice.GO_ON] and engine.state.index == 0
    restored = InterviewEngine.restore(Grader(), json.loads(json.dumps(engine.snapshot())), grade_in_background=False)
    say(restored, "handles background jobs such as sending email.")
    assert restored.state.records[0]["answers"] == ["Bull MQ handles background jobs such as sending email."]
    assert restored.state.index == 1


def test_a_short_answer_is_accepted_the_second_time_and_typed_answers_are_never_questioned():
    engine = opened()
    say(engine, "Composition")
    say(engine, "Just composition")
    assert engine.state.index == 1 and engine.state.records[0]["answers"] == ["Composition Just composition"]
    typed = opened(llm=Grader())
    list(typed.step("Composition"))
    assert typed.state.records[0]["answers"] == ["Composition"]


@pytest.mark.parametrize("text,kind", [("I'm here", "filler"), ("Yes, I'm still here.", "filler"), ("Sorry, I'm thinking", "filler"), ("repeat", "repeat"),
                                       ("Yes, repeat please", "repeat"), ("Yes, move on", "skip"), ("Yes", "answer"),
                                       ("I'm here to talk about how I built the cache", "answer")])
def test_replies_to_a_check_in_are_understood(text, kind):
    from mockinterview.interview.policy import classify_reply
    assert classify_reply(text) == kind


def test_check_ins_are_supplied_by_the_server_and_stay_in_character():
    assert len(voice.CHECK_INS) == 2
    assert not [line for line in voice.CHECK_INS if "?" in line or "practice" in line or "AI" in line]


def test_silence_moves_on_and_is_recorded_as_silence_not_as_something_they_said():
    engine = opened()
    engine.no_answer()
    rec = engine.state.records[0]
    assert engine.state.index == 1 and rec["skipped"] and rec["answers"] == []
    heard = [e for e in engine.state.events if e["type"] == "candidate"][-1]
    assert heard["text"] == "[no answer]" and heard["reply_kind"] == "silence"
    assert engine.extend_answer(REST) is None  # there is no earlier answer to add to
    say(engine, "I would look at the logs and then at the cache.")
    assert engine.state.phase == "closing" and engine.state.records[1]["answers"]


def test_silence_on_a_follow_up_keeps_the_answer_already_given():
    engine = opened()
    say(engine, "I would test it with a small example first.", VoiceChoice("example"))
    assert engine.state.records[0]["followups"]
    engine.no_answer()
    assert engine.state.index == 1 and engine.state.records[0]["answers"] and not engine.state.records[0]["skipped"]


def test_silence_works_at_every_stage_and_ends_politely():
    engine = opened("technical", explore=True)
    for _ in range(8):
        if engine.state.phase == "finished":
            break
        engine.no_answer()
    assert engine.state.phase == "finished" and engine.state.ended_reason is None
    assert engine.state.events[-1]["kind"] == "outro"


def test_contact_details_in_a_continuation_are_removed():
    engine = opened()
    say(engine, LONG)
    engine.extend_answer("and you can write to me at someone@example.com about it.")
    assert "example.com" not in json.dumps(engine.snapshot())
