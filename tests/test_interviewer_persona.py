"""The interviewer's name and voice come from one choice, so a male voice never says a female name."""
import json
import re
from pathlib import Path
from uuid import uuid4

import pytest

from mockinterview.interview import voice
from mockinterview.interview.engine import InterviewEngine
from mockinterview.interview.planning import Preferences, build_plan
from mockinterview.llm.base import LLMResult
from mockinterview.web import realtime
from mockinterview.web.server import LocalApp


class Model:
    def __init__(self):
        self.systems = []

    def complete(self, *, system, prompt, model=None):
        self.systems.append(system)
        return LLMResult(json.dumps({"move": "advance"}), 0)


@pytest.mark.parametrize("provider,who,expected", [("openai", "female", "marin"), ("openai", "male", "cedar"),
                                                   ("gemini", "female", "Kore"), ("gemini", "male", "Charon")])
def test_the_voice_and_the_spoken_name_match(tmp_path, monkeypatch, provider, who, expected):
    sent = []
    monkeypatch.setattr(realtime, "_post", lambda url, body, headers: sent.append(body.decode()) or '{"name":"token"}')
    monkeypatch.setenv(realtime.KEYS[provider], "key")
    app = LocalApp(tmp_path, Model(), Model())
    # A different choice in the voice request is ignored: the saved interview decides.
    data = dict(session_id=uuid4().hex, preferences={"interviewer": who}, consent=True, seq=0, provider=provider, sdp="v=0 offer",
                interviewer="female" if who == "male" else "male")
    start = app.dispatch("/start", data)
    name = voice.INTERVIEWERS[who]
    assert f"I'm {name}," in start["lines"][0] and start["interviewer"] == name
    app.dispatch("/voice", data)
    assert f'"{expected}"' in sent[0] and f"Your name is {name}." in sent[0]
    app.live_checkpoint._planning[0].result(timeout=2)


def test_the_turn_model_is_told_the_same_name():
    model = Model()
    engine = InterviewEngine.new(model, build_plan(Preferences(phases=("technical",)), seed=1), explore=True, interviewer="male",
                                 grade_in_background=False)
    list(engine.start())
    for text in ("Good, thanks.", "I'm a student.", "I built a booking site with a friend.", "Avoiding clashes.", "Backend.", "I would test it first."):
        list(engine.step(text))
    turns = [s for s in model.systems if "interviewer" in s and "grader" not in s]
    assert len(turns) >= 2 and all(s.startswith("You are Daniel,") and "<name>" not in s for s in turns)


def test_an_unknown_interviewer_is_rejected_and_old_sessions_still_open():
    with pytest.raises(ValueError):
        Preferences(interviewer="robot")
    engine = InterviewEngine.new(Model(), build_plan(Preferences(phases=("technical",)), seed=1))
    saved = engine.snapshot()
    saved.pop("interviewer")
    assert InterviewEngine.restore(Model(), saved).interviewer_name == voice.PERSONA_NAME


def test_every_choice_has_a_name_a_voice_and_a_label_in_the_app():
    source = (Path(__file__).parents[1] / "frontend/src/shared.tsx").read_text(encoding="utf-8")
    shown = dict(re.findall(r'(\w+): "(\w+)"', re.search(r"interviewers = \{(.+?)\}", source).group(1)))
    assert shown == voice.INTERVIEWERS
    assert all(set(voices) == set(voice.INTERVIEWERS) for voices in realtime.VOICES.values())
