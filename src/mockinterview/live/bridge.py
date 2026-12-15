"""Connect the blocking step engine to asynchronous voice turns. Nothing here depends on LiveKit.

A candidate can interrupt at any moment, which cancels the voice framework's task. The engine must never be left halfway through
a step, so each step runs to completion on a worker thread. The voice side may queue more speech during a decision.
"""
from __future__ import annotations

import asyncio
import hashlib
import time
from collections.abc import AsyncIterator, Callable
from statistics import median

from mockinterview.interview.engine import Finished, InterviewEngine, Say


REPLAY_KINDS = {"warmup", "question", "follow_up", "closing", "outro"}


class LiveInterview:
    def __init__(self, engine: InterviewEngine):
        self._engine = engine
        self._running: asyncio.Future | None = None
        self._steps = asyncio.Lock()
        self._last_message_id: str | None = None
        self._last_length = 0
        self._last_digest = b""
        self._replay: Say | None = None
        self.result: dict | None = None

    def opening(self) -> list[Say]:
        """The lines before the candidate's first reply. These come from code and need no model call."""
        return [action for action in self._engine.start() if isinstance(action, Say)]

    def _pump(self, reply: str | None, emit: Callable[[object], None]) -> None:
        try:
            for action in self._engine.step(reply):
                if isinstance(action, Finished):
                    self.result = action.session
                elif isinstance(action, Say) and action.kind in REPLAY_KINDS:
                    self._replay = action
                emit(action)
        finally:
            emit(None)

    def _new_part(self, transcript: str, message_id: str | None) -> str:
        """Only the same identified message can be a cumulative transcript."""
        text = transcript.strip()
        if not text:
            return ""
        offset = 0
        if message_id and message_id == self._last_message_id:
            if hashlib.sha256(text[:self._last_length].encode()).digest() == self._last_digest:
                offset = self._last_length
        self._last_message_id = message_id
        self._last_length = len(text)
        self._last_digest = hashlib.sha256(text.encode()).digest()
        return text[offset:].strip()

    async def _finish_running_step(self) -> None:
        if self._running is not None:
            await asyncio.shield(self._running)

    def _start_step(self, reply: str | None) -> asyncio.Queue:
        loop = asyncio.get_running_loop()
        queue: asyncio.Queue = asyncio.Queue()

        def emit(action: object) -> None:
            try:
                loop.call_soon_threadsafe(queue.put_nowait, action)
            except RuntimeError:  # the event loop has closed; the engine still finishes its step
                pass

        self._replay = None
        self._running = loop.run_in_executor(None, self._pump, reply, emit)
        return queue

    async def reply(self, transcript: str, *, message_id: str | None = None) -> AsyncIterator[Say]:
        """Yield what the interviewer says, as each line becomes ready.

        Words that arrive while the interviewer is still thinking finish the previous answer. Being a new turn, they also cut off
        the line that was being prepared, so it is said again.
        """
        text = self._new_part(transcript, message_id)
        if self.result is not None or not text:
            return
        # Register before awaiting the worker. It may close and grade the question.
        if self._running is not None and not self._running.done() and self._engine.continue_answer(text):
            await self._finish_running_step()
            if self._replay is not None:
                yield self._replay
            return
        async with self._steps:
            await self._finish_running_step()
            if self.result is not None:
                return
            queue = self._start_step(text)
        while (action := await queue.get()) is not None:
            if isinstance(action, Say):
                yield action
        await self._finish_running_step()  # so the very next reply is not mistaken for one spoken during this step

    async def close(self) -> dict | None:
        """The candidate has gone: finish grading what they answered. Safe to call more than once."""
        async with self._steps:
            await self._finish_running_step()
            if self.result is None and self._engine.state.phase != "new":
                self._start_step(None)
                await self._finish_running_step()
            self._last_length = 0
            self._last_digest = b""
        return self.result


class TurnTimer:
    """Seconds from the end of the candidate's speech to the interviewer's first audio."""

    def __init__(self, clock: Callable[[], float] = time.monotonic):
        self._clock = clock
        self._speech_ended_at: float | None = None
        self.turns: list[float] = []

    def speech_ended(self) -> None:
        self._speech_ended_at = self._clock()

    def audio_started(self) -> None:
        if self._speech_ended_at is not None:
            self.turns.append(round(self._clock() - self._speech_ended_at, 3))
            self._speech_ended_at = None

    def summary(self) -> dict:
        return {"turns": len(self.turns), "median_s": median(self.turns) if self.turns else None, "max_s": max(self.turns, default=None), "all_s": self.turns}
