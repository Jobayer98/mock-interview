"""Offline transcript reconstruction. Print only on a private terminal."""
import argparse
import json
from pathlib import Path

from .interview.recovery import replay
from .privacy import redact_answer
from .report.review import reviewed
from .report.scorecard import build_scorecard
from .storage import read_session


def transcript(data: dict) -> str:
    session = reviewed(data)
    lines = ["Models and versions " + json.dumps(session["versions"], sort_keys=True)]
    for event in replay(session["events"]):
        lines.append(f'{event["speaker"]} | {redact_answer(event["text"])}')
    if session["ended_reason"] != "crisis":
        for item in build_scorecard(session)["questions"]:
            level = f'{item["score"]}/4' if item["score"] else "unscored"
            lines.append(f'{item["question_id"]} | {level}')
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", type=Path)
    args = parser.parse_args()
    try:
        print(transcript(read_session(args.file)))
    except (KeyError, OSError, TypeError, ValueError):
        parser.error("Cannot replay this session. Verify its ID, format and event sequence.")


if __name__ == "__main__":
    main()
