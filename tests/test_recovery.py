import json
from uuid import uuid4
from concurrent.futures import ThreadPoolExecutor

import pytest

from mockinterview.interview.recovery import Checkpoint, SequenceError, replay
from mockinterview.interview.planning import Preferences, build_plan
from mockinterview.llm.base import LLMResult


class Model:
    def __init__(self, target):
        self.target = target
        self.calls = 0

    def complete(self, **kwargs):
        self.calls += 1
        if "grader" in kwargs["system"]:
            body = {"signals": [{"id": f"s{i}", "hit": False, "quote": ""} for i in range(1, 5)], "score": 1}
        else:
            body = {"move": "probe", "target": self.target, "utterance": "How would you verify that?",
                    "quote": "always succeeds"}
        return LLMResult(json.dumps(body), 0)


@pytest.mark.parametrize("target,action", [("depth", "deepen"), ("s2", "clarify"), ("red_flag", "verify")])
def test_reconnect_and_duplicate_turn(tmp_path, target, action):
    llm = Model(target)
    session_id = uuid4().hex
    checkpoint = Checkpoint(tmp_path, session_id, llm)
    checkpoint.start(build_plan(Preferences(phases=("technical",))), 10, explore=False)
    checkpoint.answer(1, "I am a recent graduate.")
    checkpoint = Checkpoint(tmp_path, session_id, llm)
    with pytest.raises(SequenceError):
        checkpoint.answer(3, "missing turn")
    with ThreadPoolExecutor(2) as pool:
        first, second = pool.map(lambda _: checkpoint.answer(2, "My approach always succeeds."), range(2))
    assert first == second and llm.calls == 1
    checkpoint.answer(3, "skip")
    assert checkpoint.answer(4, "no")["finished"]
    assert checkpoint.answer(4, "no")["finished"] and llm.calls == 2
    assert not checkpoint.path.exists()
    from mockinterview.replay import transcript
    replayed = transcript(json.loads((tmp_path / checkpoint.path.name).read_text()))
    assert "candidate | My approach always succeeds." in replayed
    assert "interviewer | How would you verify that?" in replayed
    saved = json.loads((tmp_path / checkpoint.path.name).read_text())["session"]
    assert saved["questions"][0]["adaptations"][0]["action"] == action
    assert len([e for e in replay(saved["events"]) if e["speaker"] == "candidate"]) == 4
    with pytest.raises(SequenceError):
        replay(saved["events"][1:])
