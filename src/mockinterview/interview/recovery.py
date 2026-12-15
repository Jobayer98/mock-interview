"""Single-writer checkpoints for ordered request/response adapters."""
from __future__ import annotations

from pathlib import Path
from threading import Lock

from mockinterview.llm.base import LLM
from mockinterview.storage import atomic_write, read_checkpoint, save_completion, session_path
from .engine import Finished, InterviewEngine, Say


class SequenceError(ValueError):
    pass


def replay(events: list[dict]) -> list[dict]:
    """Reconstruct the recorded conversation without executing the model."""
    lines = []
    for seq, event in enumerate(events, 1):
        if event.get("seq") != seq or event["type"] not in {"candidate", "interviewer", "phase_started"}:
            raise SequenceError("Invalid conversation sequence")
        if event["type"] != "phase_started":
            lines.append({"seq": seq, "speaker": event["type"], "text": event["text"]})
    return lines


class Checkpoint:
    """One owner per session. Keep only committed state between requests."""

    def __init__(self, folder: Path, session_id: str, grader: LLM, turns: LLM | None = None):
        self.folder = folder
        self.path = session_path(folder / "active", session_id)
        self.grader = grader
        self.turns = turns
        self.lock = Lock()

    def start(self, questions: list[dict], minutes: float, **options) -> dict:
        with self.lock:
            if (self.folder / self.path.name).exists():
                raise SequenceError("Session already complete")
            engine = InterviewEngine.new(self.grader, questions, turn_llm=self.turns, time_budget_s=minutes * 60,
                                         grade_in_background=False, **options)
            engine.state.session_id = self.path.stem
            return self._commit(engine, 0, list(engine.start()))

    def _commit(self, engine, seq, actions):
        lines = [a.text for a in actions if isinstance(a, Say)]
        finished = isinstance(actions[-1], Finished)
        response = {"seq": seq, "lines": lines, "finished": finished, "session_id": self.path.stem,
                    "phase": engine.state.phase, "reason": engine.state.ended_reason}
        if finished:
            save_completion(actions[-1].session, self.folder)
            self.path.unlink(missing_ok=True)
        else:
            atomic_write(self.path, {"state": engine.snapshot(), "response": response}, create=seq == 0)
        return response

    def current(self) -> dict:
        from mockinterview.storage import read_session
        completed = self.folder / self.path.name
        if completed.exists():
            result = read_session(completed)["session"]
            closing = [e["text"] for e in result["events"] if e["type"] == "interviewer"]
            return {"finished": True, "phase": "finished", "lines": closing[-1:], "reason": result["ended_reason"],
                    "session_id": self.path.stem}
        return read_checkpoint(self.path)["response"]

    def answer(self, seq: int, text: str) -> dict:
        if type(seq) is not int or not isinstance(text, str) or not text.strip() or len(text) > 12000:
            raise SequenceError("Invalid turn")
        with self.lock:
            last = self.current()
            if last["finished"] or seq == last["seq"]:
                return last
            if seq != last["seq"] + 1:
                raise SequenceError("Refresh the session before replying")
            state = read_checkpoint(self.path)["state"]
            engine = InterviewEngine.restore(self.grader, state, turn_llm=self.turns, grade_in_background=False)
            return self._commit(engine, seq, list(engine.step(text.strip())))
