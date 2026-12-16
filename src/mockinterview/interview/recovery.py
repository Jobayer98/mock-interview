"""Single-writer checkpoints for ordered request/response adapters."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Lock

from mockinterview.llm.base import LLM, MeteredLLM
from mockinterview.storage import atomic_write, read_checkpoint, save_completion, session_path
from . import voice_plan
from .engine import Finished, InterviewEngine, ReportPending, Say
from .voice import DEFAULT_INTERVIEWER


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
        self._live_engine = None
        self._planning = None
        self._plan_started = False

    def connect_voice(self):
        """Preload public prompts and prepare optional probes without holding up audio."""
        saved = read_checkpoint(self.path)
        state = saved["state"]
        if not self._live_engine or self._live_engine[0] != saved["response"]["seq"]:
            engine = InterviewEngine.restore(self.grader, state, turn_llm=self.turns)
            self._live_engine = (saved["response"]["seq"], engine)
        engine = self._live_engine[1]
        if not self._plan_started and not any(q.get("prepared_probe") for q in state["questions"]):
            planner = MeteredLLM(self.turns or self.grader, purpose="voice_plan")
            pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="voice-plan")
            self._planning = (pool.submit(voice_plan.prepare, planner, state["questions"]), planner)
            self._plan_started = True
            pool.shutdown(wait=False)
        return {"plan": [{"phase": q.get("phase", q["topic"])}
                         for q in state["questions"]], **voice_plan.context(engine.state)}

    def interviewer(self) -> str:
        """Which voice to ask the provider for. Read from the saved interview, so it always matches the spoken name."""
        return read_checkpoint(self.path)["state"].get("interviewer", DEFAULT_INTERVIEWER)

    def _collect_plan(self, engine):
        if self._planning is None:
            return
        future, planner = self._planning
        if not future.done():
            return
        self._planning = None
        engine.state.llm_calls.extend(planner.log)
        if future.exception() is not None:
            return  # The approved question bank is always available.
        probes = future.result()
        for question in engine.state.questions:
            if question["id"] in probes:
                question["prepared_probe"] = probes[question["id"]]

    def start(self, questions: list[dict], minutes: float, **options) -> dict:
        with self.lock:
            if (self.folder / self.path.name).exists():
                raise SequenceError("Session already complete")
            engine = InterviewEngine.new(self.grader, questions, turn_llm=self.turns, time_budget_s=minutes * 60,
                                         grade_in_background=False, **options)
            engine.state.session_id = self.path.stem
            return self._commit(engine, 0, list(engine.start()))

    def _commit(self, engine, seq, actions, *, live=False):
        lines = [a.text for a in actions if isinstance(a, Say)]
        pending = isinstance(actions[-1], ReportPending)
        finished = isinstance(actions[-1], (Finished, ReportPending))
        response = {"seq": seq, "lines": lines, "finished": finished, "session_id": self.path.stem,
                    "phase": engine.state.phase, "reason": engine.state.ended_reason, "interviewer": engine.interviewer_name}
        if engine.state.phase == "question":
            state = engine.state
            response.update(number=state.index + 1, total=len(state.questions),
                            followup=len(state.records[-1]["followups"]),
                            topic=state.questions[state.index].get("phase", "question"))
        if pending:
            response["report_pending"] = True
        if finished and not pending:
            save_completion(actions[-1].session, self.folder)
            self.path.unlink(missing_ok=True)
        else:
            state = engine.snapshot()
            if live:
                response["context"] = voice_plan.context(engine.state)
            atomic_write(self.path, {"state": state, "response": response}, create=seq == 0)
        return response

    def finalize(self):
        """Collect grades once, including after a process restart between answer and report."""
        with self.lock:
            saved = read_checkpoint(self.path)
            if not saved["response"].get("report_pending"):
                raise SequenceError("Interview is still active")
            if self._live_engine and self._live_engine[0] == saved["response"]["seq"]:
                engine = self._live_engine[1]
            else:
                engine = InterviewEngine.restore(self.grader, saved["state"], turn_llm=self.turns)
            self._collect_plan(engine)
            save_completion(engine.complete_report().session, self.folder)
            self.path.unlink(missing_ok=True)
            self._live_engine = None

    def current(self) -> dict:
        from mockinterview.storage import read_session
        completed = self.folder / self.path.name
        if completed.exists():
            result = read_session(completed)["session"]
            closing = [e["text"] for e in result["events"] if e["type"] == "interviewer"]
            return {"finished": True, "phase": "finished", "lines": closing[-1:], "reason": result["ended_reason"],
                    "session_id": self.path.stem}
        return read_checkpoint(self.path)["response"]

    def answer(self, seq: int, text: str, *, live=False, voice_move="advance", probe=None, anchor=None, read=None, continued=False, silent=False) -> dict:
        if type(seq) is not int or not isinstance(text, str) or not text.strip() or len(text) > 12000:
            raise SequenceError("Invalid turn")
        with self.lock:
            last = self.current()
            if last["finished"] or seq == last["seq"]:
                return last
            if seq != last["seq"] + 1:
                raise SequenceError("Refresh the session before replying")
            # Keep pending grading futures across live turns. Drop the cache before
            # stepping so a failed commit can only retry from the disk checkpoint.
            cached, self._live_engine = self._live_engine, None
            if live and cached and cached[0] == last["seq"]:
                engine = cached[1]
            else:
                state = read_checkpoint(self.path)["state"]
                engine = InterviewEngine.restore(self.grader, state, turn_llm=self.turns, grade_in_background=live)
            if live:
                self._collect_plan(engine)
            move = voice_move if isinstance(voice_move, str) and voice_move in voice_plan.MOVES else "advance"
            choice = None
            if live and voice_move is not None:
                choice = voice_plan.VoiceChoice(move, probe or "", anchor or "", read)
            actions = None
            if live and silent is True:
                actions = engine.no_answer()
            elif live and continued is True:
                actions = engine.extend_answer(text.strip())
            if actions is None:
                actions = list(engine.step(text.strip(), voice_move=choice))
            response = self._commit(engine, seq, actions, live=live)
            if live and (not response["finished"] or response.get("report_pending")):
                self._live_engine = (seq, engine)
            return response
