"""LiveKit voice agent: a spoken interview driven by the step engine.

    python -m mockinterview.live.agent dev

This is the developer smoke test (P1b-01). It uses `claude -p`, so real candidates must never reach it (I9), and at about 6 s
per turn it proves the wiring, not how natural the interview feels. Needs LIVEKIT_URL, LIVEKIT_API_KEY and LIVEKIT_API_SECRET.
"""
from __future__ import annotations

import asyncio
import logging
import os
from pathlib import Path

from livekit.agents import Agent, AgentServer, AgentSession, JobContext, JobProcess, cli, inference, llm
from livekit.agents.types import FlushSentinel
from livekit.agents.voice.turn import TurnHandlingOptions
from livekit.plugins import silero

from mockinterview.interview.engine import InterviewEngine
from mockinterview.interview.planning import Preferences, build_plan
from mockinterview.live.bridge import LiveInterview, TurnTimer
from mockinterview.llm.base import MeteredLLM
from mockinterview.llm.anthropic import AnthropicLLM
from mockinterview.llm.claude_cli import ClaudeCliLLM
from mockinterview.report.history import recent_practice
from mockinterview.storage import generate_report, save_completion, session_folder
from mockinterview.resume.loaders import load_resume
from mockinterview.resume.profile import extract_profile
from mockinterview.resume.questions import personalize_plan

logger = logging.getLogger(__name__)

GRADE_MODEL = "claude-sonnet-5-5"
TURN_MODEL = "claude-haiku-5-5"
TURN_TIMEOUT_S = 30.0
SESSION_BUDGET_S = 30 * 60
STT_MODEL = os.environ.get("MOCKINTERVIEW_STT", "deepgram/nova-3:en")  # English only (I1)
TTS_MODEL = os.environ.get("MOCKINTERVIEW_TTS", "cartesia/sonic-3")
TTS_SPEED = os.environ.get("MOCKINTERVIEW_TTS_SPEED", "0.9")
END_OF_TURN_PAUSE_S = 2.0
MAX_TURN_WAIT_S = 6.0


class NoBuiltInLLM(llm.LLM):
    """LiveKit will not run a voice pipeline without an LLM object, but InterviewAgent.llm_node replaces it entirely."""

    def chat(self, **kwargs):
        raise RuntimeError("InterviewAgent.llm_node replaces the built-in LLM")


def latest_user_message(chat_ctx: llm.ChatContext) -> tuple[str, str | None]:
    for item in reversed(chat_ctx.items):
        if item.type == "message" and item.role == "user":
            return item.text_content or "", item.id
    return "", None


def latest_user_text(chat_ctx: llm.ChatContext) -> str:
    return latest_user_message(chat_ctx)[0]


class InterviewAgent(Agent):
    """Every word comes from the engine, so the policies and guards tested in text apply unchanged to voice."""

    def __init__(self, live: LiveInterview):
        super().__init__(instructions="The interview engine decides every turn.")
        self._live = live

    async def on_enter(self) -> None:
        for line in self._live.opening():
            self.session.say(line.text)

    async def llm_node(self, chat_ctx, tools, model_settings):
        text, message_id = latest_user_message(chat_ctx)
        async for line in self._live.reply(text, message_id=message_id):
            yield f"{line.text} "
            if line.kind == "ack":
                yield FlushSentinel()  # send the acknowledgement to speech now, while the model is still thinking
        if self._live.result is not None:
            self.session.shutdown(drain=True)


def session_options() -> TurnHandlingOptions:
    """Candidates pause to think, so the turn ends only after a real silence: a half-second default cut sentences in two.

    Speculative generation must stay off: each engine step changes the interview, so a discarded guess would count as an answer.
    """
    return TurnHandlingOptions(turn_detection="vad", endpointing={"min_delay": END_OF_TURN_PAUSE_S, "max_delay": MAX_TURN_WAIT_S},
                               preemptive_generation={"enabled": False})


def interviewer_voice() -> inference.TTS:
    """Set MOCKINTERVIEW_TTS_SPEED to a number from 0.6 to 1.5, where 1.0 is natural, or to normal. The word slow distorts the voice."""
    try:
        speed: str | float = float(TTS_SPEED)
    except ValueError:
        speed = TTS_SPEED
    return inference.TTS(model=TTS_MODEL, language="en", extra_kwargs={"speed": speed})  # English only (I1)


def build_engine() -> InterviewEngine:
    """Blocking, because tailoring questions to a resume calls the model. Set MOCKINTERVIEW_RESUME to use one."""
    provider = os.environ.get("MOCKINTERVIEW_PROVIDER", "cli")
    if provider not in ("api", "cli"):
        raise ValueError("Unsupported voice model provider")
    backend = AnthropicLLM if provider == "api" else ClaudeCliLLM
    grader = MeteredLLM(backend(model=GRADE_MODEL))
    profile = None
    resume = os.environ.get("MOCKINTERVIEW_RESUME")
    if resume:
        text, _ = load_resume(resume)
        resume_llm = grader.for_purpose("resume")
        profile = extract_profile(resume_llm, text, model=GRADE_MODEL)
    previous, openers, background = recent_practice(session_folder(), role="junior software engineer")
    questions = build_plan(Preferences(minutes=SESSION_BUDGET_S / 60), profile, previous=previous, openers=openers, background=background)
    if profile:
        questions, _ = personalize_plan(resume_llm, questions, profile, text, model=GRADE_MODEL)
    return InterviewEngine.new(grader, questions, model=GRADE_MODEL, turn_model=TURN_MODEL, time_budget_s=SESSION_BUDGET_S,
                               explore=True, calibrate=True,
                               turn_llm=backend(model=TURN_MODEL, timeout_s=TURN_TIMEOUT_S))


def watch_turns(session, timer: TurnTimer) -> None:
    def user_changed(event) -> None:
        if event.old_state == "speaking" and event.new_state == "listening":
            timer.speech_ended()

    def agent_changed(event) -> None:
        if event.new_state == "speaking":
            timer.audio_started()

    session.on("user_state_changed", user_changed)
    session.on("agent_state_changed", agent_changed)


def save_session(result: dict, timer: TurnTimer, folder: Path | None = None) -> Path:
    path = save_completion(result, folder or session_folder(), timing=timer.summary())
    try:
        generate_report(path)
    except Exception:
        logger.warning("Report pending. Retry with --report %s", path.stem)
    return path


server = AgentServer()


def prewarm(process: JobProcess) -> None:
    process.userdata["vad"] = silero.VAD.load()


server.setup_fnc = prewarm


@server.rtc_session()
async def entrypoint(ctx: JobContext) -> None:
    logger.warning("Developer voice worker. Require consent before connecting audio.")
    live, timer = LiveInterview(await asyncio.to_thread(build_engine)), TurnTimer()
    session = AgentSession(stt=STT_MODEL, tts=interviewer_voice(), llm=NoBuiltInLLM(), vad=ctx.proc.userdata["vad"], turn_handling=session_options())
    watch_turns(session, timer)

    async def finish() -> None:
        result = await live.close()
        if result is not None:
            await asyncio.to_thread(save_session, result, timer)
            logger.info("Session saved. Turn timing %s", timer.summary())

    ctx.add_shutdown_callback(finish)
    await session.start(agent=InterviewAgent(live), room=ctx.room)


if __name__ == "__main__":
    cli.run_app(server)
