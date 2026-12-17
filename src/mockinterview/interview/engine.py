"""Step-based interview engine: the seam for web and voice.

The caller owns input and output. `start()` and `step(reply)` yield actions as they become ready, so a fast acknowledgement
reaches the candidate before any slow model call. Everything needed to continue lives in a JSON-serializable SessionState,
so an interview can be stored between HTTP requests or voice turns and resumed by another process.

Pacing and refusals stay in code (I7); the model only words turns and grades. Consume each iterator fully before the next call.
"""
from __future__ import annotations

import copy
import time
from collections.abc import Callable, Iterator
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import asdict, dataclass, field
from threading import Lock
from uuid import uuid4

from mockinterview.evaluate.evaluator import EVALUATOR_VERSION, RUBRIC_VERSION, Evaluation, EvaluationError, answer_revision, evaluate_exchange
from mockinterview.llm.base import LLM, MeteredLLM, summarize_calls
from mockinterview.privacy import redact_answer

from . import adaptive, background, calibration, candidate_questions, memory, pacing, voice, voice_plan
from .interviewer import INTERVIEWER_VERSION, TurnDecision, background_decision, decide_exploration, decide_turn
from .policy import (MAX_DEPTH_FOLLOWUPS, MAX_FOLLOWUPS, MAX_META_REPLIES, MAX_NON_ANSWERS, META_REPLY, classify_reply, followups_allowed,
                     time_is_up)

STATE_SCHEMA_VERSION = 1
MEMORY_ITEMS = 4
MAX_EXPLORATION_NON_ANSWERS = 2
RECENT_OPENERS = 3
FRAGMENT_WORDS = 3  # live speech this short is more likely a cut-off start than a whole answer
WARMUP_MEMORY_WORDS = 40
CLOSING_RESERVE_S = 60  # kept free for the candidate's questions and the goodbye
MIN_PHASE_S = 45
GRADER_THREADS = 2
_GRADE_WORKERS = ThreadPoolExecutor(max_workers=GRADER_THREADS, thread_name_prefix="grader")
CONTINUATION_KINDS = {"answer", "filler", "thinking"}  # anything else, such as stop or distress, always gets its own turn
SAY_KINDS = frozenset({"intro", "warmup", "ack", "question", "follow_up", "clarify", "meta_guard", "support", "closing", "outro"})

NON_ANSWER_LINES = {
    "meta": (META_REPLY, "meta_guard"),
    "repeat": (voice.REPEAT, "clarify"),
    "clarify": (voice.CLARIFY, "clarify"),
    "thinking": (voice.TAKE_YOUR_TIME, "clarify"),
    "filler": (voice.STILL_HERE, "clarify"),
    "distress": (voice.SUPPORT, "support"),
    "identity": (voice.IDENTITY, "clarify"),
    "unclear": (voice.UNCLEAR, "clarify"),
}


class EngineStateError(RuntimeError):
    """start() or step() was called at the wrong point in the interview."""


@dataclass(frozen=True)
class Say:
    text: str
    kind: str
    question_id: str | None = None


@dataclass(frozen=True)
class Wait:
    """The engine needs the candidate's next reply."""


@dataclass(frozen=True)
class Finished:
    session: dict


@dataclass(frozen=True)
class ReportPending:
    """Conversation is over. The report request will collect outstanding grades."""


Action = Say | Wait | Finished | ReportPending


def evaluation_to_dict(ev: Evaluation) -> dict:
    return {
        "score": ev.score, "model_score": ev.model_score, "confidence": ev.confidence, "injection_attempt": ev.injection_attempt,
        "signals": [{"id": s.id, "text": s.text, "hit": s.hit, "quote": s.quote} for s in ev.signals],
        "red_flags_hit": ev.red_flags_hit, "strengths": ev.strengths, "gaps": ev.gaps,
        "ungrounded_quotes": ev.ungrounded_quotes, "rubric_version": ev.rubric_version,
        "evaluator_version": ev.evaluator_version, "model": ev.llm.model,
        "latency_s": ev.llm.latency_s, "cost_usd": ev.llm.cost_usd,
    }


def _with_integer_rubric_keys(question: dict) -> dict:
    """JSON turns the rubric's integer score levels into strings."""
    return {**question, "rubric": {int(level): text for level, text in question["rubric"].items()}} if "rubric" in question else question


@dataclass
class SessionState:
    """Everything an interview needs to continue. Plain data only, so it survives a JSON round trip."""

    questions: list[dict]
    model: str | None = None
    turn_model: str | None = None
    max_followups: int = MAX_FOLLOWUPS
    warmup: bool = True
    ask_candidate_questions: bool = True
    time_budget_s: float | None = None
    phrasing: voice.Phrasing = field(default_factory=voice.Phrasing)
    explore: bool = False  # after the introduction, talk about their own work before any scored question
    calibrate: bool = False  # pitch each phase's question at the level the candidate has shown
    calibration: dict | None = None
    exploration: dict | None = None
    interviewer: str = voice.DEFAULT_INTERVIEWER
    role_facts: list[str] = field(default_factory=list)  # safe sentences from the candidate's job description, for their questions
    role_facts_used: list[str] = field(default_factory=list)
    questions_answered: int = 0
    phase: str = "new"  # new, rapport, warmup, exploration, question, closing, finished
    index: int = -1
    previous_type: str = "start"
    active_question: str = ""
    meta_replies: int = 0
    non_answers: int = 0
    records: list[dict] = field(default_factory=list)
    warmup_record: dict | None = None
    memory: list[list[str]] = field(default_factory=list)  # [question id, verified phrase the candidate said]
    recent_openers: list[str] = field(default_factory=list)
    ended_early: bool = False
    ended_reason: str | None = None
    pending_grades: list[int] = field(default_factory=list)  # indexes into records: closed questions still to be graded
    events: list[dict] = field(default_factory=list)
    llm_calls: list[dict] = field(default_factory=list)
    started_at: float = 0.0
    started_clock: float = 0.0
    phase_started_s: float = 0.0
    group_started_s: float = 0.0
    group_budget_s: float = 0.0
    group_options: list[dict] = field(default_factory=list)
    exchange_times: list[float] = field(default_factory=list)
    last_exchange_s: float | None = None
    history_scope: str = ""
    schema_version: int = STATE_SCHEMA_VERSION
    session_id: str = field(default_factory=lambda: uuid4().hex)

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "SessionState":
        if data.get("schema_version") != STATE_SCHEMA_VERSION:
            raise ValueError(f"unsupported session state version: {data.get('schema_version')!r}")
        fields = copy.deepcopy(data)
        fields["phrasing"] = voice.Phrasing(**fields["phrasing"])
        fields["questions"] = [_with_integer_rubric_keys(q) for q in fields["questions"]]
        return cls(**fields)


class InterviewEngine:
    """Runs one interview. Holds only what cannot be stored (model clients and running threads); the rest is in `state`."""

    def __init__(self, llm: LLM, state: SessionState, *, turn_llm: LLM | None = None, clock: Callable[[], float] = time.time,
                 grade_in_background: bool = True):
        self.state = state
        metered = MeteredLLM(llm.inner if isinstance(llm, MeteredLLM) else llm, state.llm_calls)
        self._grade_llm = metered.for_purpose("grade")
        self._turn_llm = MeteredLLM(turn_llm, state.llm_calls, "turn") if turn_llm is not None else metered.for_purpose("turn")
        self._clock = clock
        self._grade_in_background = grade_in_background
        self._defer_report = False
        self._silent = False
        self.commit_before_grade = False
        self._futures: dict[int, Future] = {}
        self._answer_lock = Lock()
        self._continuations: list[str] | None = None

    @classmethod
    def new(cls, llm: LLM, questions: list[dict], *, model: str | None = None, turn_model: str | None = None, max_followups: int = MAX_FOLLOWUPS,
            warmup: bool = True, ask_candidate_questions: bool = True, time_budget_s: float | None = None, phrasing_seed: int | None = None,
            explore: bool | None = None, calibrate: bool = False, job_description: str = "", interviewer: str = voice.DEFAULT_INTERVIEWER,
            turn_llm: LLM | None = None, clock: Callable[[], float] = time.time, grade_in_background: bool = True) -> "InterviewEngine":
        if explore is None:
            explore = bool(questions and "exploration_prompt" in questions[0])
        state = SessionState(questions=questions, model=model, turn_model=turn_model, max_followups=max_followups, warmup=warmup,
                             explore=explore and warmup, calibrate=calibrate, interviewer=interviewer, role_facts=candidate_questions.role_facts(job_description),
                             ask_candidate_questions=ask_candidate_questions, time_budget_s=time_budget_s, phrasing=voice.Phrasing(phrasing_seed),
                             llm_calls=llm.log if isinstance(llm, MeteredLLM) else [], started_at=time.time(), started_clock=clock())
        return cls(llm, state, turn_llm=turn_llm, clock=clock, grade_in_background=grade_in_background)

    @classmethod
    def restore(cls, llm: LLM, data: dict, *, turn_llm: LLM | None = None, clock: Callable[[], float] = time.time,
                grade_in_background: bool = True) -> "InterviewEngine":
        return cls(llm, SessionState.from_dict(data), turn_llm=turn_llm, clock=clock, grade_in_background=grade_in_background)

    def snapshot(self) -> dict:
        """A JSON-serializable copy of the interview. Finished grades are folded in; any still running are redone by whoever resumes."""
        for index, future in list(self._futures.items()):
            if future.done():
                self._store_grade(index, future.result)
        return self.state.to_dict()

    def start(self) -> Iterator[Action]:
        if self.state.phase != "new":
            raise EngineStateError(f"cannot start an interview in phase {self.state.phase!r}")
        return self._start()

    def step(self, reply: str | None, *, voice_move: voice_plan.VoiceChoice | str | None = None) -> Iterator[Action]:
        """Process the candidate's reply. None means they have gone. Contact details are removed here, before anything is stored (I4)."""
        self._defer_report = self.commit_before_grade or voice_move is not None
        handlers = {"rapport": self._on_rapport, "warmup": self._on_warmup, "exploration": self._on_exploration,
                    "question": self._on_question, "closing": self._on_closing}
        if self.state.phase not in handlers:
            raise EngineStateError(f"cannot take a reply in phase {self.state.phase!r}")
        cleaned = None if reply is None else redact_answer(reply)
        if self.state.phase in ("question", "exploration"):
            return handlers[self.state.phase](cleaned, voice_move)
        return handlers[self.state.phase](cleaned)

    def no_answer(self) -> list[Action]:
        """Nobody spoke, so go on as if the question was declined. Recorded as silence: the candidate never said "skip"."""
        self._silent = True
        try:
            return list(self.step("", voice_move="advance"))
        finally:
            self._silent = False

    def continue_answer(self, reply: str) -> bool:
        """Queue speech only during an active answer. The step worker alone writes session state."""
        text = redact_answer(reply)
        if classify_reply(text) not in CONTINUATION_KINDS:
            return False
        with self._answer_lock:
            if self._continuations is None:
                return False
            self._continuations.append(text)
            return True

    def extend_answer(self, reply: str) -> list[Action] | None:
        """The candidate was still finishing their last answer when the next question began. Add the words there and ask again.

        Returns None when this is not a continuation, so the caller takes it as an ordinary reply.
        """
        s = self.state
        text = redact_answer(reply)
        last = next((e for e in reversed(s.events) if e["type"] == "candidate"), None)
        if (s.phase not in ("warmup", "exploration", "question", "closing") or classify_reply(text) != "answer"
                or (s.phase in ("warmup", "exploration") and background.skip_requested(text))
                or last is None or last["reply_kind"] not in ("answer", "continuation")):
            return None
        where = last["question_id"]
        index = next((i for i, rec in enumerate(s.records) if rec["question_id"] == where and rec["answers"]), None)
        if index is not None:
            answers = s.records[index]["answers"]
            answers[-1] = f"{answers[-1]} {text}"
            if index < s.index:
                self._regrade(index)
        elif where == "exploration" and s.exploration["answers"]:
            s.exploration["answers"][-1] += f" {text}"
            if s.memory and s.memory[-1][0] == "exploration":
                s.memory[-1][1] = " ".join(s.exploration["answers"][-1].split()[:WARMUP_MEMORY_WORDS])
        elif where in ("warmup", "rapport") and s.warmup_record and s.warmup_record["answer"]:
            s.warmup_record["answer"] += f" {text}"
            introduction = s.warmup_record["answer"]
            if s.memory and s.memory[-1][0] == "warmup":
                s.memory[-1][1] = " ".join(introduction.split()[:WARMUP_MEMORY_WORDS])
            # An interrupted introduction may name the project only after the first pause.
            if s.phase == "exploration" and not s.exploration["answers"] and not s.exploration.get("goals_prompt"):
                s.exploration = background.start(s.questions[0], introduction)
                s.active_question = s.exploration["prompt"]
        else:
            return None
        self._log("candidate", text=text, question_id=where, reply_kind="continuation")
        located = s.records[-1]["question_id"] if s.phase == "question" else s.phase
        return [self._say(voice.ADDED.format(question=s.active_question), "clarify", question_id=located), Wait()]

    def _regrade(self, index: int) -> None:
        """The answer grew after its question closed, so any grade for the shorter version is dropped."""
        if future := self._futures.pop(index, None):
            future.cancel()
        if index in self.state.pending_grades:
            self.state.pending_grades.remove(index)
        self.state.records[index].update(evaluation=None, error=None)
        self._schedule_grade(index)

    def settle_grades(self) -> float:
        """Finish every recorded grading job, running any that no thread owns. Returns the seconds spent waiting."""
        started = time.time()
        for index in list(self.state.pending_grades):
            future = self._futures.get(index)
            self._store_grade(index, future.result if future else (lambda job=index: self._grade(job)))
        return round(time.time() - started, 1)

    # --- speaking and logging ---

    def _log(self, type_: str, **data) -> None:
        self.state.events.append({"seq": len(self.state.events) + 1, "t": round(time.time(), 3), "type": type_, **data})

    def _say(self, text: str, kind: str, question_id: str | None = None, **extra) -> Say:
        located = {} if question_id is None else {"question_id": question_id}
        self._log("interviewer", text=text, kind=kind, **located, **extra)
        return Say(text, kind, question_id)

    def _acknowledge(self, question_id: str) -> Say:
        """Spoken before any slow work, so the candidate is never left in silence (I17: independent of any score)."""
        return self._say(self.state.phrasing.acknowledgement(), "ack", question_id=question_id)

    def _classify_and_log(self, reply: str, question_id: str) -> str:
        if self._silent:
            self._log("candidate", text="[no answer]", question_id=question_id, reply_kind="silence")
            return "skip"
        kind = classify_reply(reply)
        if question_id in ("rapport", "warmup", "exploration") and kind == "answer" and background.skip_requested(reply):
            kind = "skip_opening"
        self._log("candidate", text="[not stored]" if kind == "crisis" else reply, question_id=question_id, reply_kind=kind)
        return kind

    def _end_for(self, kind: str, question_id: str) -> Say:
        """The candidate asked to stop, or said something a practice interview must not carry on past."""
        self.state.ended_reason = kind
        return self._say(voice.CRISIS if kind == "crisis" else voice.STOPPING, "support" if kind == "crisis" else "outro", question_id=question_id)

    @property
    def interviewer_name(self) -> str:
        return voice.INTERVIEWERS[self.state.interviewer]

    def _elapsed(self) -> float:
        return self._clock() - self.state.started_clock

    # --- phases ---

    def _start(self) -> Iterator[Action]:
        s = self.state
        first = s.questions[0] if s.questions else {}
        if s.calibrate:
            s.calibration = calibration.begin(first.get("requested_difficulty"))
        yield self._say(voice.opening(first.get("role_label", voice.DEFAULT_ROLE_LABEL), self.interviewer_name), "intro")
        if s.warmup and s.explore:
            # Human opening: say hello and ask one thing. The introduction is the next turn.
            s.phase, s.active_question = "rapport", s.phrasing.greeting()
            yield self._say(s.active_question, "warmup", question_id="rapport")
            yield Wait()
        elif s.warmup:
            s.phase = "warmup"
            s.active_question = first.get("warmup_prompt", voice.WARMUP)
            yield self._say(s.active_question, "warmup", question_id="warmup")
            yield Wait()
        else:
            yield from self._next_question()

    def _on_rapport(self, reply: str | None) -> Iterator[Action]:
        """The greeting. Answered from code, so it costs nothing and the next question follows at once."""
        s = self.state
        if reply is None:
            s.ended_reason, s.ended_early = "disconnect", True
            yield from self._finish()
            return
        kind = self._classify_and_log(reply, "rapport")
        if kind == "skip_opening":
            yield from self._skip_opening()
            return
        if kind in ("crisis", "stop"):
            s.ended_early = True
            yield self._end_for(kind, "rapport")
            yield from self._finish()
            return
        if kind in NON_ANSWER_LINES:
            s.non_answers += 1
            if s.non_answers <= MAX_EXPLORATION_NON_ANSWERS:
                line, say_kind = NON_ANSWER_LINES[kind]
                yield self._say(line.format(question=s.active_question), say_kind, question_id="rapport")
                yield Wait()
                return
        yield self._say(s.phrasing.rapport_reply(reply) if kind == "answer" else s.phrasing.no_problem(), "ack", question_id="rapport")
        structure = voice.agenda([q.get("phase", q["type"]) for q in s.questions], s.ask_candidate_questions)
        if structure:
            yield self._say(structure, "intro")
        if kind == "answer" and background.introduced(reply):
            # Record the actual greeting as the prompt. No second acknowledgement or introduction.
            yield from self._on_warmup(reply, kind)
            return
        prompt = s.questions[0].get("warmup_prompt", voice.WARMUP) if s.questions else voice.WARMUP
        s.phase, s.active_question, s.non_answers = "warmup", prompt, 0
        yield self._say(prompt, "warmup", question_id="warmup")
        yield Wait()

    def _on_warmup(self, reply: str | None, kind: str | None = None) -> Iterator[Action]:
        """Ungraded opener: never sent to the grader, and it costs no LLM call."""
        s = self.state
        if reply is None:
            s.ended_reason, s.ended_early = "disconnect", True
            yield from self._finish()
            return
        kind = kind or self._classify_and_log(reply, "warmup")
        if kind == "skip_opening":
            yield from self._skip_opening()
            return
        if kind in ("crisis", "stop"):
            s.ended_early = True
            yield self._end_for(kind, "warmup")
            yield from self._finish()
            return
        if kind in NON_ANSWER_LINES and s.non_answers < MAX_EXPLORATION_NON_ANSWERS:
            s.non_answers += 1
            line, say_kind = NON_ANSWER_LINES[kind]
            yield self._say(line.format(question=s.active_question or voice.WARMUP), say_kind, question_id="warmup")
            yield Wait()
            return
        if kind == "answer":
            s.memory.append(["warmup", " ".join(reply.split()[:WARMUP_MEMORY_WORDS])])
            if s.phase != "rapport":
                yield self._acknowledge("warmup")
            s.warmup_record = {"question": s.active_question or voice.WARMUP, "answer": reply}
        else:
            distressed = kind == "distress"
            yield self._say(voice.SUPPORT if distressed else s.phrasing.no_problem(), "support" if distressed else "ack", question_id="warmup")
            s.warmup_record = {"question": s.active_question or voice.WARMUP, "answer": None}
        if s.explore and s.questions and self._opening_time_left():
            yield from self._begin_exploration()
        else:
            yield from self._next_question()

    def _skip_opening(self) -> Iterator[Action]:
        yield self._say("Of course. Let's get started.", "ack", question_id=self.state.phase)
        yield from self._next_question()

    def _opening_time_left(self) -> bool:
        s = self.state
        if s.time_budget_s is None:
            return True
        reserve = MIN_PHASE_S * len(s.questions) + (CLOSING_RESERVE_S if s.ask_candidate_questions else 0)
        return self._elapsed() < min(s.time_budget_s * background.OPENING_FRACTION, s.time_budget_s - reserve)

    def _begin_exploration(self) -> Iterator[Action]:
        """A short, ungraded conversation about their own work. It uses no rubric and never reaches the grader."""
        s = self.state
        s.exploration = background.start(s.questions[0], s.warmup_record["answer"] or "")
        prompt = s.exploration["prompt"]
        s.phase, s.active_question = "exploration", prompt
        lead = s.phrasing.exploration_lead() if s.exploration["source"] == "generic" else ""
        yield self._say(f"{lead} {prompt}".strip(), "warmup", question_id="exploration")
        yield Wait()

    def _on_exploration(self, reply: str | None, voice_move: voice_plan.VoiceChoice | str | None = None) -> Iterator[Action]:
        s = self.state
        ex = s.exploration
        if reply is None:
            s.ended_reason, s.ended_early = "disconnect", True
            yield from self._finish()
            return
        kind = self._classify_and_log(reply, "exploration")
        if kind == "skip_opening":
            yield from self._skip_opening()
            return
        if kind in ("crisis", "stop"):
            s.ended_early = True
            yield self._end_for(kind, "exploration")
            yield from self._finish()
            return
        if kind in ("skip", "dont_know"):
            yield self._say(s.phrasing.no_problem(), "ack", question_id="exploration")
            yield from self._end_exploration()
            return
        if kind != "answer":
            ex["non_answers"] += 1
            if ex["non_answers"] > MAX_EXPLORATION_NON_ANSWERS:
                yield self._say(voice.MOVE_ON, "ack", question_id="exploration")
                yield from self._end_exploration()
                return
            line, say_kind = NON_ANSWER_LINES[kind]
            yield self._say(line.format(question=s.active_question), say_kind, question_id="exploration")
            yield Wait()
            return
        ex["non_answers"] = 0
        ex["answers"].append(reply)
        s.memory = [*s.memory, ["exploration", " ".join(reply.split()[:WARMUP_MEMORY_WORDS])]][-MEMORY_ITEMS:]
        if ex.get("goals_prompt"):
            yield from self._next_question()
            return
        intent = background.next_intent(ex, (s.warmup_record or {}).get("answer") or "")
        if not intent or not self._opening_time_left():
            yield from self._end_exploration()
            return
        yield self._acknowledge("exploration")
        if intent in ("ownership", "measurement"):
            decision = TurnDecision("probe", background.QUESTIONS[intent])
        else:
            decision = self._explore_followup(reply, voice_move)
        if decision.read:
            ex["reads"].append(decision.read)
        history = [{"question": ex["prompt"], "followups": ex["followups"]}]
        line = decision.utterance
        if not line or adaptive.repeated(line, history):
            line = background.QUESTIONS.get(intent) or s.phrasing.exploration_followup()
        if adaptive.repeated(line, history) or not self._opening_time_left():
            yield from self._end_exploration()
            return
        ex.setdefault("intents", []).append(intent)
        ex["followups"].append(line)
        s.active_question = line
        yield self._say(line, "follow_up", question_id="exploration", move="probe", target=intent,
                        fallback=line != decision.utterance, rejected=None)
        yield Wait()

    def _explore_followup(self, reply: str, voice_move) -> TurnDecision:
        s = self.state
        if voice_move is not None:
            # The provider words its own follow-up. Code checks it against what the candidate actually said.
            choice = voice_move if isinstance(voice_move, voice_plan.VoiceChoice) else voice_plan.VoiceChoice(voice_move)
            return background_decision(choice.move, choice.question, choice.anchor, choice.read, reply)
        return decide_exploration(self._turn_llm, s.active_question, reply, model=s.turn_model, avoid=list(s.recent_openers),
                                  earlier=[quote for _, quote in s.memory[:-1]],
                                  name=self.interviewer_name)

    def _end_exploration(self) -> Iterator[Action]:
        """Ask what they want to do next, unless they have already said it or the time is needed for the scored questions."""
        s = self.state
        prompt = s.questions[0].get("goals_prompt")
        said = [e["text"] for e in s.events if e["type"] == "candidate" and e["reply_kind"] in ("answer", "continuation")]
        if not prompt or s.exploration.get("goals_prompt") or not self._opening_time_left() or voice.goals_covered(said):
            yield from self._next_question()
            return
        s.exploration.update(goals_prompt=prompt, non_answers=0)
        s.active_question = prompt
        yield self._say(prompt, "warmup", question_id="exploration")
        yield Wait()

    def _next_question(self) -> Iterator[Action]:
        s = self.state
        s.index += 1
        elapsed = self._elapsed()
        exhausted = time_is_up(elapsed, s.time_budget_s)
        if s.index < len(s.questions) and s.time_budget_s and "phase" in s.questions[s.index]:
            exhausted |= elapsed + pacing.reserve(s) + pacing.estimate(s) > s.time_budget_s
        if exhausted or s.index >= len(s.questions):
            if exhausted:
                s.ended_reason = "time"
                yield self._say(voice.OUT_OF_TIME, "ack")
            yield from self._begin_closing()
            return
        planned = s.questions[s.index]
        if not planned.get("extension"):
            s.group_options = [{k: v for k, v in planned.items() if k not in ("alternatives", "ladder")},
                               *planned.get("ladder", [])]
            s.group_started_s = elapsed
        q = adaptive.select_question(s)
        s.questions[s.index] = q
        if "phase_budget_s" in q and s.time_budget_s is not None:
            # Time already spent is shared by the phases still to come, so one long answer cannot crowd out the rest.
            share = (s.time_budget_s - pacing.reserve(s) - self._elapsed()) / (len(s.questions) - s.index)
            q = s.questions[s.index] = {**q, "phase_budget_s": max(MIN_PHASE_S, min(q["phase_budget_s"], share))}
        if s.index == 0 and s.exploration and s.exploration["answers"] and q.get("phase") in ("technical", "practical"):
            answers = [(s.warmup_record or {}).get("answer") or "", *s.exploration["answers"]]
            yield self._say(background.bridge(q["topic"], answers), "ack", question_id=q["id"])
        lead_in = "" if "phase" in q or s.explore else s.phrasing.transition(s.previous_type, q["type"])
        s.records.append({"question_id": q["id"], "type": q["type"], "topic": q["topic"], "question": q["question"],
                          "answers": [], "followups": [], "fallback_followups": 0, "depth_followups": 0, "turn_errors": 0, "skipped": False,
                          "evaluation": None, "error": None})
        if "phase" in q:
            s.phase_started_s = self._elapsed()
            s.last_exchange_s = s.phase_started_s
            if not planned.get("extension"):
                s.group_budget_s = q["phase_budget_s"]
            s.records[-1].update({k: q[k] for k in ("phase", "phase_weight", "difficulty", "competency",
                                                      "requested_difficulty", "phase_budget_s", "plan_version")})
            if s.calibration is not None:
                s.records[-1]["target_level"] = calibration.target(s.calibration)
            s.records[-1]["rubric"] = {str(k): v for k, v in q["rubric"].items()}
            s.records[-1]["rubric_version"] = q["rubric_version"]
            self._log("phase_started", phase=q["phase"], question_id=q["id"])
        s.phase, s.active_question, s.meta_replies, s.non_answers = "question", q["question"], 0, 0
        yield self._say(f"{lead_in} {q['question']}".strip(), "question", question_id=q["id"], transition=lead_in)
        yield Wait()

    def _on_question(self, reply: str | None, voice_move: voice_plan.VoiceChoice | str | None = None) -> Iterator[Action]:
        s = self.state
        q, rec = s.questions[s.index], s.records[s.index]
        if reply is None:
            s.ended_reason = "disconnect"
            yield from self._close_question(ended=True)
            return
        kind = self._classify_and_log(reply, q["id"])
        if kind in ("crisis", "stop"):
            yield self._end_for(kind, q["id"])
            yield from self._close_question(ended=True)
            return
        if kind in ("skip", "dont_know"):
            rec["skipped"] = not rec["answers"]  # declining a follow-up does not undo the answer already given
            yield self._say(s.phrasing.no_problem(), "ack", question_id=q["id"])
            yield from self._close_question(extend=False)
            return
        if kind != "answer":
            yield from self._on_non_answer(kind, q, rec)
            return
        if voice_move is not None and not rec["answers"]:
            if len(reply.split()) <= FRAGMENT_WORDS and "fragment" not in rec:
                rec["fragment"] = reply
                yield self._say(voice.GO_ON, "clarify", question_id=q["id"])
                yield Wait()
                return
            reply = " ".join(filter(None, [rec.get("fragment"), reply]))
        pacing.record(s, self._elapsed())
        rec["answers"].append(reply)
        parts: list[str] = []
        with self._answer_lock:
            self._continuations = parts
        try:
            yield self._acknowledge(q["id"])
            decision = self._decide_turn(q, rec, voice_move)
            read = decision.read if decision else calibration.clean_read(getattr(voice_move, "read", None))
            if read:
                rec.setdefault("reads", []).append(read)
        finally:
            # Seal before any path can schedule a grade, including the last question.
            with self._answer_lock:
                self._continuations = None
            for text in parts:
                self._log("candidate", text=text, question_id=q["id"], reply_kind="continuation")
            if parts:
                rec["answers"][-1] = " ".join([reply, *parts])
        if decision is None or ("phase_budget_s" in q and self._elapsed() - s.phase_started_s >= q["phase_budget_s"]):
            self._record_step(rec, "change_direction", "limit")
            yield from self._close_question()
        else:
            yield from self._apply_turn(q, rec, decision)

    @staticmethod
    def _record_step(rec: dict, step: str, reason: str | None) -> None:
        """What the interviewer did after each answer and why. Kept for review, never spoken and never sent to the grader."""
        rec.setdefault("steps", []).append({"answer": len(rec["answers"]), "step": step, "reason": reason})

    def _on_non_answer(self, kind: str, q: dict, rec: dict) -> Iterator[Action]:
        s = self.state
        s.non_answers += 1
        s.meta_replies += kind == "meta"
        if s.non_answers > MAX_NON_ANSWERS or s.meta_replies > MAX_META_REPLIES:
            rec["skipped"] = not rec["answers"]
            yield self._say(voice.MOVE_ON, "ack", question_id=q["id"])
            yield from self._close_question(extend=False)
            return
        line, say_kind = NON_ANSWER_LINES[kind]
        yield self._say(line.format(question=s.active_question), say_kind, question_id=q["id"])
        yield Wait()

    def _decide_turn(self, q: dict, rec: dict, voice_move: voice_plan.VoiceChoice | str | None = None) -> TurnDecision | None:
        """Both adapters pass the same timing and pacing checks."""
        s = self.state
        followups_left = s.max_followups - len(rec["followups"])
        if "phase_budget_s" in q and self._elapsed() - s.phase_started_s >= q["phase_budget_s"]:
            return None
        if "phase" in q and s.time_budget_s:
            if not pacing.room_for_probe(s, self._elapsed()):
                return None
            if self._elapsed() - s.phase_started_s + pacing.estimate(s) > q["phase_budget_s"]:
                return None
        if followups_left <= 0 or not followups_allowed(self._elapsed(), s.time_budget_s):
            return None
        if voice_move is not None:
            return voice_plan.decide(q, rec, voice_move, s.records)
        return decide_turn(self._turn_llm, q, rec["answers"], rec["followups"], followups_left=followups_left,
                           depth_allowed=q.get("difficulty") != "foundation" and rec["depth_followups"] < MAX_DEPTH_FOLLOWUPS, model=s.turn_model,
                           earlier=memory.retrieve(s, q), retries=0 if self.commit_before_grade else 1,
                           resume_claim=(q.get("personalized_from") or {}).get("quote"), avoid_openers=list(s.recent_openers),
                           name=self.interviewer_name)

    def _apply_turn(self, q: dict, rec: dict, decision: TurnDecision) -> Iterator[Action]:
        s = self.state
        if decision.utterance and "phase" in q and (decision.fallback or adaptive.repeated(decision.utterance, s.records)):
            # Preserve the read even when we have to replace unsafe wording.
            fallback = decision.fallback
            rejected = decision.rejected
            choice = voice_plan.VoiceChoice(adaptive.focus(rec) or "clarify", read=decision.read)
            decision = voice_plan.decide(q, rec, choice, s.records)
            decision.fallback, decision.rejected = fallback, rejected
        self._record_step(rec, decision.step, "error" if decision.move == "advance" and decision.fallback else decision.target or decision.intent)
        if decision.remember:
            s.memory = [*s.memory, [q["id"], decision.remember]][-MEMORY_ITEMS:]
        if decision.move == "advance":
            rec["turn_errors"] += int(decision.fallback)
            yield from self._close_question()
            return
        if "phase" in q:
            rec.setdefault("adaptations", []).append({
                "answer": len(rec["answers"]),
                "action": "deepen" if decision.target == "depth" else "verify" if decision.target == "red_flag" else "clarify",
                "target": decision.target,
                "intent": decision.intent,
            })
        rec["followups"].append(decision.utterance)
        rec["fallback_followups"] += int(decision.fallback)
        rec["depth_followups"] += int(decision.target == "depth")
        s.active_question = decision.utterance
        s.recent_openers = [*s.recent_openers, " ".join(decision.utterance.split()[:2])][-RECENT_OPENERS:]
        yield self._say(decision.utterance, "follow_up", question_id=q["id"], move=decision.move, target=decision.target,
                        fallback=decision.fallback, rejected=decision.rejected)
        yield Wait()

    def _close_question(self, *, ended: bool = False, extend: bool = True) -> Iterator[Action]:
        s = self.state
        s.previous_type = s.questions[s.index]["type"]
        # Decide from the same provisional evidence on every adapter, before any grading.
        if s.calibration is not None and not ended:
            calibration.update(s.calibration, s.records[s.index])
        self._schedule_grade(s.index)
        if not ended and extend:
            pacing.add_case(s, self._elapsed())
        if ended:
            s.ended_early = True
            yield from self._finish()
        else:
            yield from self._next_question()

    def _begin_closing(self) -> Iterator[Action]:
        s = self.state
        if not s.ask_candidate_questions:
            yield self._say(voice.OUTRO_NO_QUESTIONS, "outro")
            yield from self._finish()
            return
        s.phase, s.active_question, s.non_answers = "closing", voice.HAVE_QUESTIONS, 0
        topic = (s.exploration or {}).get("topic")
        thanks = f"Thank you for telling me about {topic}. " if topic and s.exploration.get("covered") is not None else ""
        yield self._say(thanks + voice.CANDIDATE_QUESTIONS, "closing")
        yield Wait()

    def _on_closing(self, reply: str | None) -> Iterator[Action]:
        s = self.state
        kind = None if reply is None else self._classify_and_log(reply, "closing")
        if kind == "crisis":
            yield self._end_for("crisis", "closing")
            yield from self._finish()
            return
        if kind == "identity" and not s.explore:
            yield self._say(voice.IDENTITY.format(question=voice.GOODBYE), "outro")
            yield from self._finish()
            return
        if s.explore:
            yield from self._answer_candidate(reply, kind)
            return
        asked = reply is not None and not voice.has_no_questions(reply)
        yield self._say(voice.OUTRO_WITH_QUESTION if asked else voice.OUTRO_NO_QUESTIONS, "outro")
        yield from self._finish()

    def _answer_candidate(self, reply: str | None, kind: str | None) -> Iterator[Action]:
        """The candidate's turn to ask. A few questions, each answered from their job description or with an honest "I don't know"."""
        s = self.state
        question = reply is not None and kind not in ("stop", "skip", "dont_know") and candidate_questions.is_question(reply)
        if kind in ("repeat", "thinking", "filler", "unclear", "distress") or (kind == "clarify" and len(reply.split()) <= 6):
            line = NON_ANSWER_LINES["repeat" if kind == "clarify" else kind][0].format(question=s.active_question)
        elif kind == "identity":
            line = voice.IDENTITY.format(question=voice.MORE_QUESTIONS)
        elif kind == "answer" and candidate_questions.wants_to_ask(reply):
            line = voice.GO_AHEAD
        elif question:
            line = None
        else:
            yield self._say(voice.OUTRO_NO_QUESTIONS, "outro")
            yield from self._finish()
            return
        if line is not None:
            s.non_answers += 1
            if s.non_answers > MAX_EXPLORATION_NON_ANSWERS:
                yield self._say(voice.GOODBYE, "outro")
                yield from self._finish()
                return
            yield self._say(line, "support" if kind == "distress" else "clarify", question_id="closing")
            yield Wait()
            return
        text, fact = candidate_questions.answer(reply, s.role_facts, s.role_facts_used)
        if fact:
            s.role_facts_used.append(fact)
        s.questions_answered += 1
        if s.questions_answered >= candidate_questions.MAX_CANDIDATE_QUESTIONS or time_is_up(self._elapsed(), s.time_budget_s):
            # Do not say the next steps twice when that was their question.
            goodbye = "Thank you for your time today." if text == voice.NEXT_STEPS else voice.GOODBYE
            yield self._say(f"{text} {goodbye}", "outro")
            yield from self._finish()
            return
        s.active_question = voice.MORE_QUESTIONS
        yield self._say(f"{text} {voice.MORE_QUESTIONS}", "closing", question_id="closing")
        yield Wait()

    def _finish(self) -> Iterator[Action]:
        s = self.state
        s.phase = "finished"
        if self._defer_report and s.pending_grades and s.ended_reason != "crisis":
            yield ReportPending()
            return
        yield self.complete_report()

    def complete_report(self) -> Finished:
        s = self.state
        if s.phase != "finished":
            raise EngineStateError("The interview is still active")
        feedback_wait_s = self.settle_grades()
        first = s.questions[0] if s.questions else {}
        return Finished({
            "session_id": s.session_id, "history_scope": s.history_scope, "role": first.get("role_label", voice.DEFAULT_ROLE_LABEL),
            "plan": [{"phase": q["phase"], "weight": q["phase_weight"], "question_id": q["id"],
                      "difficulty": q["difficulty"], "rubric_version": q["rubric_version"]} for q in s.questions if "phase" in q],
            "versions": {"rubric": first.get("rubric_version", RUBRIC_VERSION), "evaluator": EVALUATOR_VERSION, "interviewer": INTERVIEWER_VERSION,
                         "voice": voice.VOICE_VERSION, "model": s.model, "turn_model": s.turn_model},
            "started_at": s.started_at, "duration_s": round(time.time() - s.started_at, 1), "feedback_wait_s": feedback_wait_s,
            "ended_early": s.ended_early, "ended_reason": s.ended_reason, "warmup": s.warmup_record, "exploration": s.exploration,
            "calibration": s.calibration, "questions": s.records, "events": s.events,
            "llm_calls": s.llm_calls, "cost": summarize_calls(s.llm_calls),
        })

    # --- grading: one job per closed question, recorded in the state ---

    def _grade(self, index: int) -> Evaluation:
        rec = self.state.records[index]
        return evaluate_exchange(self._grade_llm, self.state.questions[index], list(rec["answers"]), list(rec["followups"]), model=self.state.model)

    def _schedule_grade(self, index: int) -> None:
        """Grade once per question, off the conversation path, so the next question is never delayed."""
        if not self.state.records[index]["answers"]:
            return
        self.state.pending_grades.append(index)
        if not self._grade_in_background:
            self._store_grade(index, lambda: self._grade(index))
        elif not self.commit_before_grade:
            self.submit_pending()

    def submit_pending(self) -> None:
        """Submit committed revisions once. A restored checkpoint can recreate interrupted jobs."""
        for index in self.state.pending_grades:
            if index in self._futures:
                continue
            rec = self.state.records[index]
            self._futures[index] = _GRADE_WORKERS.submit(
                evaluate_exchange, self._grade_llm, self.state.questions[index], list(rec["answers"]),
                list(rec["followups"]), model=self.state.model)

    def _store_grade(self, index: int, fetch_evaluation: Callable[[], Evaluation]) -> None:
        rec = self.state.records[index]
        try:
            rec["evaluation"] = evaluation_to_dict(fetch_evaluation())
            rec["evaluation"]["answer_revision"] = answer_revision(rec["answers"])
        except EvaluationError:
            rec["error"] = "Evaluation failed after retry."
        self.state.pending_grades.remove(index)
        self._futures.pop(index, None)
