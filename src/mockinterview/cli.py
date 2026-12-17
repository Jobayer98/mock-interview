"""Text CLI for the mock interview. Dev harness for the brain; the product UI is voice/web (see PRODUCT.md)."""
from __future__ import annotations

import argparse
import json
import random
from pathlib import Path
import sys
import textwrap

from mockinterview.bank.loader import load_questions
from mockinterview.storage import delete_session, generate_report, purge_expired, save_completion, session_folder, session_path
from mockinterview.interview.planning import PHASES, DIFFICULTIES, Preferences, build_plan, plan_opening
from mockinterview.interview.session import InterviewSession, plan_questions
from mockinterview.llm.base import LLMError, MeteredLLM
from mockinterview.llm.anthropic import AnthropicLLM
from mockinterview.llm.claude_cli import ClaudeCliLLM
from mockinterview.report.scorecard import build_scorecard, render_scorecard
from mockinterview.resume.loaders import ResumeError, load_resume
from mockinterview.resume.profile import ProfileError, extract_profile
from mockinterview.resume.questions import personalize_plan


class ConsoleIO:
    def say(self, text: str) -> None:
        print("\nInterviewer: " + textwrap.fill(text, 88, subsequent_indent="             "), flush=True)

    def listen(self) -> str | None:
        """Read lines until a blank line (submit). Returns None on end of input."""
        lines: list[str] = []
        print("You (blank line to submit):", flush=True)
        while True:
            line = sys.stdin.readline()
            if line == "":
                return "\n".join(lines).strip() or None
            if line.strip() == "" and lines:
                return "\n".join(lines).strip()
            if line.strip():
                lines.append(line.rstrip())


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Adaptive interview (text)")
    ap.add_argument("--provider", choices=("cli", "api"), default="cli")
    ap.add_argument("--seed", type=int, default=None)
    ap.add_argument("--model", default="claude-sonnet-5-5", help="strong model used to grade each closed question")
    ap.add_argument("--turn-model", default="claude-haiku-5-5", help="fast model that decides and words each interviewer turn")
    ap.add_argument("--turn-timeout", type=float, default=30.0, help="seconds to wait for an interviewer turn before moving on")
    ap.add_argument("--minutes", type=float, default=30.0, help="session time budget")
    ap.add_argument("--technical", type=int, help="legacy two-category interview")
    ap.add_argument("--behavioral", type=int, help="legacy two-category interview")
    ap.add_argument("--role", default="software engineer")
    ap.add_argument("--level", default="junior")
    ap.add_argument("--difficulty", choices=DIFFICULTIES, default="standard")
    ap.add_argument("--phases", nargs="+", choices=PHASES)
    ap.add_argument("--job-description", default="")
    ap.add_argument("--goals", default="")
    ap.add_argument("--resume", default=None, help="resume to tailor questions to (PDF, .docx or .txt)")
    ap.add_argument("--no-save", action="store_true")
    local = ap.add_mutually_exclusive_group()
    ap.add_argument("--interviewer", choices=("female", "male"), default="female", help="sets the interviewer's name")
    local.add_argument("--report", metavar="SESSION_ID", help="recover or read a saved report offline")
    local.add_argument("--delete-session", metavar="SESSION_ID", help="delete a local session and its report")
    local.add_argument("--purge-older-than", type=int, metavar="DAYS", help="delete local sessions at least this old")
    local.add_argument("--review", nargs=2, metavar=("SESSION_ID", "CORRECTION_JSON"))
    local.add_argument("--export", nargs=2, metavar=("SESSION_ID", "NEW_HTML_OR_JSON"))
    local.add_argument("--history", action="store_true", help="summarize compatible local practice sessions")
    args = ap.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    if args.delete_session or args.purge_older_than is not None:
        try:
            if args.delete_session:
                delete_session(session_folder(), args.delete_session)
                print("Deleted local session.")
            else:
                print(f"Deleted {purge_expired(session_folder(), args.purge_older_than)} expired sessions.")
            return 0
        except (ValueError, OSError, KeyError, TypeError):
            print("Could not complete local session cleanup.", file=sys.stderr)
            return 2
    if args.history:
        from mockinterview.report.history import history
        print(json.dumps(history(session_folder()), indent=2))
        return 0
    if args.export:
        from mockinterview.report.export import export
        try:
            sid, file = args.export
            export(generate_report(session_path(session_folder(), sid)), Path(file))
            return 0
        except (KeyError, OSError, TypeError, ValueError):
            print("Export failed. Choose a reportable session and a new HTML or JSON file.", file=sys.stderr)
            return 2
    if args.review:
        from mockinterview.report.review import correct
        try:
            sid, file = args.review
            card = correct(session_path(session_folder(), sid), json.loads(Path(file).read_text(encoding="utf-8")))
            print(render_scorecard(card))
            return 0
        except (KeyError, OSError, TypeError, ValueError):
            print("Review rejected. Verify the revision, rubric and quoted evidence.", file=sys.stderr)
            return 2
    if args.report:
        try:
            card = generate_report(session_path(session_folder(), args.report))
            if card is not None:
                print(render_scorecard(card))
            return 0
        except (OSError, ValueError, KeyError, TypeError):
            print("Cannot read or generate this report.", file=sys.stderr)
            return 2

    backend = AnthropicLLM if args.provider == "api" else ClaudeCliLLM
    try:
        llm = MeteredLLM(backend(model=args.model))
        turns = backend(model=args.turn_model, timeout_s=args.turn_timeout)
    except LLMError as error:
        ap.error(str(error))
    legacy = args.technical is not None or args.behavioral is not None
    if legacy and (args.role != "software engineer" or args.level != "junior" or args.phases or args.job_description or args.goals or args.difficulty != "standard"):
        ap.error("Choose either category counts or phase preferences.")
    try:
        prefs = Preferences(args.role, args.level, args.minutes, args.difficulty,
                            ("technical",) if legacy else tuple(args.phases or PHASES), args.job_description, args.goals,
                            args.interviewer)
    except ValueError as error:
        ap.error(str(error))
    profile = None
    if args.resume:
        try:
            resume_text, resume_warnings = load_resume(args.resume)
        except ResumeError as error:
            print(f"Could not use that resume: {error}", file=sys.stderr)
            return 2
        for warning in resume_warnings:
            print(f"Note: {warning}")
        resume_llm = llm.for_purpose("resume")
        try:
            profile = extract_profile(resume_llm, resume_text, model=args.model)
        except ProfileError:
            print("Could not analyze the resume. Check the model provider and retry, or run without --resume.", file=sys.stderr)
            return 2
    if legacy:
        tech = 3 if args.technical is None else args.technical
        beh = 2 if args.behavioral is None else args.behavioral
        questions = plan_questions(load_questions(), seed=args.seed, n_behavioral=beh, n_technical=tech)
        if min(tech, beh) < 0 or not questions or len(questions) != tech + beh:
            ap.error("Requested counts exceed the available bank or are invalid.")
        plan_opening(questions[0], profile, random.Random(args.seed))
    else:
        from mockinterview.report.history import recent_practice
        previous, openers, background = recent_practice(session_folder(), role=f"{prefs.level} {prefs.role}")
        questions = build_plan(prefs, profile, seed=args.seed, previous=previous, openers=openers, background=background)
        print("Draft practice plan (intro and closing ungraded):", ", ".join(q["phase"] for q in questions))
    if profile is not None:
        questions, _ = personalize_plan(resume_llm, questions, profile, resume_text, model=args.model)
        print(f"Resume read: {len(profile['skills'])} skills, {len(profile['experience'])} roles, {len(profile['projects'])} projects "
              f"({len(profile['dropped_ungrounded_bullets'])} unverifiable lines ignored; email/phone removed before analysis).")
        if profile["injection_attempt"]:
            print("Note: the resume contained text aimed at the AI. It was ignored, and standard questions will be used.")
    print("\nYou'll speak with an AI interviewer. Press Enter on a blank line to send each answer. Type 'skip' to pass on a question, or 'stop' to end the interview.")
    session = InterviewSession(llm, ConsoleIO(), questions, model=args.model, turn_model=args.turn_model,
                               turn_llm=turns, time_budget_s=args.minutes * 60,
                               explore=True, calibrate=not legacy, job_description=prefs.job_description,
                               interviewer=prefs.interviewer)
    result = session.run()
    path = None
    if not args.no_save:
        try:
            path = save_completion(result, session_folder())
            print(f"Saved session {path.stem}")
        except (OSError, ValueError):
            print("Could not save this session. Check local storage.", file=sys.stderr)
    if result["ended_reason"] != "crisis":
        try:
            card = generate_report(path) if path else build_scorecard(result)
            print(render_scorecard(card))
        except Exception:
            recovery = f" Retry with --report {path.stem}" if path else ""
            print("Report generation failed." + recovery, file=sys.stderr)
            return 1
    if not args.no_save and path is None:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
