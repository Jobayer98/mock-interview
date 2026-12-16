"""Local single-user storage. A completion survives an interrupted report job."""
from __future__ import annotations

import json
import os
import re
import tempfile
import time
from pathlib import Path

from .report.scorecard import build_scorecard
from .privacy import redact_answer


def _minimize(value):
    """Sanitize nested model feedback as well as candidate turns before storage."""
    if isinstance(value, str):
        return redact_answer(value)
    if isinstance(value, dict):
        return {k: v if k in {"session_id", "answer_revision"} else _minimize(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_minimize(item) for item in value]
    return value


def session_folder() -> Path:
    return Path(os.environ.get("MOCKINTERVIEW_HOME") or Path.home() / ".mockinterview") / "sessions"


def session_path(folder: Path, session_id: str) -> Path:
    if not re.fullmatch(r"[0-9a-f]{32}", session_id):
        raise ValueError("Invalid session ID")
    return folder / f"{session_id}.json"


def atomic_write(path: Path, data: dict, *, create: bool = False) -> None:
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False, mode="w", encoding="utf-8") as stream:
        temp = Path(stream.name)
        try:
            json.dump(data, stream, allow_nan=False, indent=2)
            stream.flush()
            os.fsync(stream.fileno())
            stream.close()
            if create:
                os.link(temp, path)  # publish once, never overwrite a previous completion
            else:
                os.replace(temp, path)
        finally:
            stream.close()
            temp.unlink(missing_ok=True)


def read_session(path: Path) -> dict:
    if path.is_symlink():
        raise ValueError("Invalid session file")
    data = json.loads(path.read_text(encoding="utf-8"))
    if session_path(path.parent, data["session"]["session_id"]) != path:
        raise ValueError("Session ID mismatch")
    return data


def save_completion(result: dict, folder: Path, *, timing: dict | None = None) -> Path:
    if not isinstance(result.get("questions"), list) or type(result.get("ended_early")) is not bool:
        raise ValueError("Invalid completion")
    for sequence, event in enumerate(result.get("events", []), 1):
        if (event.get("seq") != sequence or event.get("type") not in {"candidate", "interviewer", "phase_started"}
                or not isinstance(event.get("t"), (int, float))):
            raise ValueError("Invalid event")
    result = _minimize(result)
    path = session_path(folder, result["session_id"])
    data = {"session": result, "report_status": "suppressed" if result["ended_reason"] == "crisis" else "pending"}
    if timing is not None:
        data["turn_timing"] = timing
    try:
        atomic_write(path, data, create=True)
    except FileExistsError:
        if read_session(path)["session"] != result:
            raise ValueError("Session ID already in use") from None
    return path


def generate_report(path: Path) -> dict | None:
    data = read_session(path)
    if data["session"]["ended_reason"] == "crisis":
        return None
    if data["report_status"] == "ready":
        from .report.scorecard import conversation
        card = data["scorecard"]
        # Reports saved before the conversation was added get it from the saved events.
        return card if "conversation" in card else {**card, "conversation": conversation(data["session"].get("events", []))}
    from .report.review import reviewed
    card = build_scorecard(reviewed(data))
    atomic_write(path, dict(data, report_status="ready", scorecard=card))
    return card


def delete_session(folder: Path, session_id: str) -> None:
    path = session_path(folder, session_id)
    active = folder / "active" / path.name
    if path.exists():
        read_session(path)
    elif not active.exists():
        raise FileNotFoundError("Unknown session")
    if active.exists():
        read_checkpoint(active)
        active.unlink()
    path.unlink(missing_ok=True)


def read_checkpoint(path: Path) -> dict:
    if path.is_symlink() or path.parent.is_symlink():
        raise ValueError("Invalid checkpoint path")
    data = json.loads(path.read_text(encoding="utf-8"))
    if data["state"]["session_id"] != path.stem or data["response"]["session_id"] != path.stem:
        raise ValueError("Checkpoint ID mismatch")
    return data


def purge_expired(folder: Path, days: int, *, now: float | None = None) -> int:
    """Explicit local maintenance. Age is measured from interview start, never report regeneration."""
    if days < 1:
        raise ValueError("Retention must be at least one day")
    cutoff = (time.time() if now is None else now) - days * 86400
    count = 0
    for directory in (folder, folder / "active"):
        if directory.is_symlink():
            continue
        for path in directory.glob("*.json"):
            if not re.fullmatch("[0-9a-f]{32}", path.stem) or path.is_symlink():
                continue
            try:
                state = read_session(path)["session"] if directory == folder else read_checkpoint(path)["state"]
                started = state["started_at"]
            except (KeyError, ValueError, TypeError, FileNotFoundError):
                continue
            if type(started) in (int, float) and 0 < started <= cutoff:
                path.unlink()
                count += 1
    return count
