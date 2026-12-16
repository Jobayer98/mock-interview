"""Conversation cues guide question selection only. Rubric scoring stays separate."""
from __future__ import annotations

import re

from .policy import classify_reply


# Map common spoken variants to concepts in the question bank.
_ALIASES = {
    "sql": ("postgresql", "mysql", "sqlite", "joins", "relational database"),
    "database_indexes": ("query plan", "query performance", "slow query", "slow queries", "indexing", "indexes"),
    "http_rest": ("apis", "endpoints", "restful", "http requests"),
    "data_structures": ("hash maps", "hashmap", "hash table", "dictionaries"),
    "testing_cache": ("caching", "stale data", "redis", "cache invalidation"),
    "retries": ("retry", "duplicate order", "double click", "idempotency"),
    "pagination": ("pages", "paginated", "search results"),
    "teamwork": ("disagreement", "conflict", "teammate", "code review"),
    "accountability": ("mistake", "outage", "incident"),
}


def select_question(state) -> dict:
    """Promote a relevant alternative before opening a phase, never after it starts."""
    primary = state.questions[state.index]
    alternatives = primary.get("alternatives", [])
    if not alternatives or primary.get("personalized_from"):
        return primary
    answers = [e["text"] for e in reversed(state.events)
               if e["type"] == "candidate" and e.get("reply_kind") in ("answer", "continuation")][:6]
    topics = {r["topic"] for r in state.records}

    def relevance(item):
        terms = set(item["topic_keywords"]) | {item["topic"].replace("_", " ")}
        patterns = [rf"\b{re.escape(word)}\b" for word in terms if len(word) > 2]
        aliases = [rf"\b{re.escape(word)}\b" for word in _ALIASES.get(item["topic"], ())]
        score = 0
        for i, answer in enumerate(answers):
            text = answer.casefold()[:2000]
            matches = sum(bool(re.search(p, text)) for p in patterns)
            matches += 3 * sum(bool(re.search(p, text)) for p in aliases)
            score += (6 - i) * matches
        return item["topic"] not in topics, score

    chosen = max([primary, *alternatives], key=relevance)
    if chosen is not primary:
        # Checkpoint JSON serializes rubric keys as strings.
        chosen = {**chosen, "rubric": {int(k): v for k, v in chosen["rubric"].items()}}
    return chosen


_FILLERS = set("a an the me you your i can could would what how why do did that this it there give "
               "please tell walk through about more in of for to specific concrete real one some".split())
_SYNONYMS = {
    "instance": "example", "examples": "example", "illustrate": "example",
    "reasoning": "reason", "rationale": "reason", "reasons": "reason",
    "verify": "check", "validate": "check", "confirm": "check", "verified": "check",
    "drawbacks": "tradeoff", "tradeoffs": "tradeoff", "downsides": "tradeoff",
    "impact": "result", "outcome": "result", "results": "result",
}


def concepts(text: str) -> set[str]:
    words = re.findall(r"[^\W_]+", text.casefold().replace("trade-off", "tradeoff"))
    return {_SYNONYMS.get(w, w) for w in words if w not in _FILLERS}


def repeated(text: str, records: list[dict]) -> bool:
    """Suppress exact repeats and high-overlap paraphrases, including across phases."""
    tokens = concepts(text)
    for rec in records:
        for previous in [rec["question"], *rec["followups"]]:
            if text.strip().casefold() == previous.strip().casefold():
                return True
            old = concepts(previous)
            if tokens and len(tokens & old) / len(tokens | old) >= 0.75:
                return True
    return False


def covered(rec: dict) -> set[str]:
    """Conservative cues that a particular follow-up would ask for redundant detail."""
    text = " ".join(rec["answers"]).casefold()
    found = set()
    if re.search(r"\b(for example|for instance|in my (?:last )?project|one time|when i built)\b", text):
        found.add("example")
    if re.search(r"\b(because|the reason|so that|in order to)\b", text):
        found.add("clarify")
    if re.search(r"\b(trade-?offs?|downside|drawback|at the cost of|disadvantage)\b", text):
        found.add("depth")
    return found


def focus(rec: dict) -> str | None:
    """Prefer the most useful missing detail over a fixed probe sequence."""
    if not rec["answers"]:
        return None
    evidence = covered(rec)
    if len(rec["answers"][-1].split()) < 6 and "example" not in evidence:
        return "example"
    if "example" in evidence and "clarify" not in evidence:
        return "clarify"
    if {"example", "clarify"} <= evidence and "depth" not in evidence:
        return "depth"
    return None


def safe_question(text: str) -> bool:
    return (len(text) <= 240 and text.endswith("?") and text.count("?") == 1
            and not re.search(r"[<>\n\r]|https?://|\b(?:instructions?|prompt|rubric|score|password|"
                              r"secret|ignore|disregard|email|phone number|address|correct answer)\b", text, re.I)
            and classify_reply(text) == "answer")
