"""Aggregate local reports without indexing candidate text or comparing incompatible levels."""
from __future__ import annotations

from collections import Counter, defaultdict
from pathlib import Path

from mockinterview.storage import read_session


def recent_practice(folder: Path, limit: int = 3) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """Use only item IDs and interviewer openers. Never reuse another session's answers."""
    recent = []
    for path in folder.glob("*.json"):
        try:
            session = read_session(path)["session"]
            if session.get("ended_reason") != "crisis":
                ids = [q["question_id"].removesuffix("+p") for q in session["questions"]]
                opener = (session.get("warmup") or {}).get("question", "")
                if not opener:
                    opener = next((e["text"] for e in session.get("events", []) if e.get("kind") == "warmup"), "")
                recent.append((session["started_at"], ids, opener))
        except (KeyError, ValueError, TypeError, OSError, AttributeError):
            continue
    latest = sorted(recent, key=lambda row: row[0], reverse=True)[:limit]
    return tuple(qid for _, seen, _ in latest for qid in seen), tuple(opener for _, _, opener in latest)


def previous_items(folder: Path, limit: int = 3) -> tuple[str, ...]:
    return recent_practice(folder, limit)[0]


def history(folder: Path) -> dict:
    groups = defaultdict(list)
    difficulties = Counter()
    gaps = Counter()
    sessions = []
    unavailable = 0
    failures = unpriced = pending = 0
    for path in folder.glob("*.json"):
        try:
            data = read_session(path)
            session = data["session"]
            if session["ended_reason"] == "crisis":
                continue
            card = data.get("scorecard") or {}
            pending += data.get("report_status") == "pending"
            failures += sum(bool(c.get("error")) for c in session.get("llm_calls", []))
            unpriced += sum(c.get("cost_usd") is None for c in session.get("llm_calls", []))
            start = session["started_at"]
            complete = not session["ended_reason"] and not session["ended_early"]
            sessions.append(dict(id=path.stem, started_at=start, completed=complete,
                                 overall=card.get("overall"), status=data["report_status"]))
            for q in card.get("questions", []):
                if not q.get("phase"):
                    continue
                difficulties[q["difficulty"]] += 1
                if q["score"] is None:
                    continue
                key = (session["role"], q["phase"], q["difficulty"], q["rubric_version"],
                       session["versions"]["evaluator"], q["question_id"].removesuffix("+p"))
                groups[key].append((start, q["score"]))
                if q["score"] <= 2:
                    gaps[q["topic"]] += 1
        except (KeyError, ValueError, TypeError, OSError, AttributeError):
            unavailable += 1
    trends = []
    for key, observations in sorted(groups.items()):
        scores = [s for _, s in sorted(observations)]
        trends.append(dict(zip(("role", "phase", "difficulty", "rubric", "evaluator", "item"), key),
                           scores=scores, change=scores[-1] - scores[0] if len(scores) > 1 else None))
    return {"operations": {"provider_failures": failures, "unpriced_calls": unpriced, "reports_pending": pending},
            "sessions": sorted(sessions, key=lambda s: s["started_at"]), "completed": sum(s["completed"] for s in sessions),
            "total": len(sessions), "trends": trends, "difficulty": dict(difficulties),
            "weak_topics": dict(gaps.most_common()), "unavailable": unavailable}
