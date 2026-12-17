"""Choose ungraded conversation topics from the introduction and the candidate's own examples."""
from __future__ import annotations

import re

from . import voice

MAX_PROBES = 3
OPENING_FRACTION = 0.25
_INTRO = re.compile(
    r"\b(?:i (?:work(?:ed)? (?:as|at|on|with|for)|studied|graduated|built|developed|manage|design)|"
    r"i(?:'m| am) (?:currently )?(?:studying|working (?:at|on|as|for|with))|i(?:'ve| have) (?:been working|worked|built)|"
    r"my background is)\b", re.I)
_ROLE = re.compile(r"\b(student|graduate|intern|developer|engineer|programmer|designer|analyst|researcher)\b", re.I)
_WORK = re.compile(r"\b(project|app|application|platform|website|service|system|portal|site|api|apis|tool|dashboard|coursework)\b", re.I)
_TEAM = re.compile(r"\b(we|our team|my team|team of|teammates|together|group project|as a team)\b", re.I)
_OWN = re.compile(
    r"\b(?:i (?:personally |mainly |also |was the one who )?(?:built|wrote|created|designed|implemented|developed|handled|"
    r"integrated|owned|led|maintained|managed|tested|fixed|optimized|improved|reduced|was responsible for)|"
    r"my (?:role|responsibility|contribution|part) was|by myself|on my own)\b", re.I)
_CHALLENGE = re.compile(r"\b(challenges?|challenging|hardest|difficult|struggled|tricky|problem was|issue was)\b", re.I)
_METRIC = re.compile(r"\d+(?:\.\d+)?\s*(?:%|percent\b|times faster\b|x faster\b)", re.I)
_MEASURED = re.compile(r"\b(measured|benchmark\w*|compared|tracked|monitor\w*|profiling|profiled|metrics)\b", re.I)
_NEW = re.compile(r"\b(no (?:work |professional )?experience|no projects|haven't (?:built|worked)|first job|just started learning)\b", re.I)
_SKIP_OPENING = re.compile(
    r"^(?:please |(?:can|could) we |let's |i(?:'d| would) like to )?(?:skip|go|jump|move)(?: (?:straight|directly|ahead))? "
    r"(?:to (?:the )?(?:technical|interview) (?:questions?|round|part)|(?:the )?(?:background|introductions?|intro|warm[- ]?up))"
    r"(?: please)?[.?!]*$", re.I)

QUESTIONS = {
    "ownership": "Which part of that work were you personally responsible for?",
    "challenge": voice.EXPLORE_FOLLOWUPS[0],
    "measurement": "How did you measure that change?",
    "learning": "What's something you've enjoyed learning or trying recently?",
    "reflection": "What did you take away from that experience?",
}


def introduced(reply: str) -> bool:
    """A long greeting may just be small talk. Look for actual background information."""
    text = reply.replace("\u2019", "'")
    return bool(_INTRO.search(text) or (_ROLE.search(text) and re.search(r"\b(i|my)\b", text, re.I)))


def skip_requested(reply: str) -> bool:
    """An explicit request to leave the opening differs from declining a single question."""
    return bool(_SKIP_OPENING.fullmatch(reply.strip().replace("\u2019", "'")))


def coverage(text: str) -> set[str]:
    cues = {"team": _TEAM, "ownership": _OWN, "challenge": _CHALLENGE, "metric": _METRIC, "measurement": _MEASURED}
    return {key for key, pattern in cues.items() if pattern.search(text)}


def start(plan: dict, introduction: str) -> dict:
    """Follow a named CV topic even if it wasn't the planner's first choice."""
    prompt, source = plan.get("exploration_prompt", voice.GENERIC_EXPLORATIONS[0]), plan.get("exploration_source", "generic")
    intent, topic = "background", None
    matches = [(label, kind) for label, kind in plan.get("background_labels", [])
               if re.search(rf"(?<!\w){re.escape(label)}(?!\w)", introduction, re.I)]
    known = coverage(introduction)
    if matches:
        topic, source = max(matches, key=lambda pair: (pair[1] == "resume_project", len(pair[0])))
        if source == "resume_education":
            prompt = f"Which experience at {topic} most influenced the kind of work you want to do?"
        elif "metric" in known and "measurement" not in known and "ownership" in known:
            intent = "measurement"
            prompt = f"You mentioned {topic}. {QUESTIONS[intent]}"
        elif "ownership" in known:
            intent = "reflection" if "challenge" in known else "challenge"
            prompt = f"You mentioned {topic}. {QUESTIONS[intent]}"
        elif source == "resume_experience":
            prompt = f"What did a typical day at {topic} look like for you?"
        else:
            intent = "ownership"
            prompt = f"You mentioned {topic}. What was your role in that project?"
    elif source == "generic":
        if _NEW.search(introduction) and "ownership" not in known:
            intent = "learning"
        elif "metric" in known and "ownership" in known and "measurement" not in known:
            intent = "measurement"
        elif _WORK.search(introduction) and ("team" in known or "ownership" in known or "worked on" in introduction.lower()):
            if "ownership" not in known:
                intent = "ownership"
            else:
                intent = "reflection" if "challenge" in known else "challenge"
        if intent != "background":
            source, prompt = "introduction", QUESTIONS[intent]
    return {"prompt": prompt, "source": source, "topic": topic, "intents": [intent], "answers": [],
            "followups": [], "reads": [], "non_answers": 0}


def next_intent(ex: dict, introduction: str) -> str | None:
    """Use only evidence for the current example. A new CV topic shouldn't inherit an unrelated claim."""
    texts = list(ex["answers"])
    if ex.get("topic") or ex["source"] == "introduction":
        texts.insert(0, introduction)
    known = coverage(" ".join(texts))
    ex["covered"] = sorted(known)
    asked = set(ex.get("intents", []))
    if len(ex["followups"]) >= MAX_PROBES:
        return None
    addressed = known | asked
    if "team" in known and "ownership" not in addressed:
        return "ownership"
    if "metric" in known and "measurement" not in addressed:
        return "measurement"
    if ("ownership" in addressed and "challenge" not in addressed and "reflection" not in asked
            and ("ownership" in known or len(texts[-1].split()) >= 3)):
        return "challenge"
    if not ex["followups"] and len(texts[-1].split()) >= 5 and "reflection" not in asked:
        if "challenge" in known or "challenge" in asked:
            return "reflection"
        return "example"
    return None


def bridge(topic: str, answers: list[str]) -> str:
    """Speak only a fixed topic name, never arbitrary text from a transcript."""
    text = " ".join(answers)
    for key, pattern, line in (
        ("sql", r"sql|postgresql|mysql|sqlite|databases?", "You mentioned databases. Let's explore how you work with data."),
        ("http_rest", r"duplicate (?:orders?|payments?|requests?)|retr(?:y|ies)", "Let's build on what you said about repeated requests."),
        ("http_rest", r"apis?|restful|http|endpoints?", "You mentioned APIs. Let's stay with that topic."),
        ("git", r"git|github|pull requests?", "Let's stay with version control for a moment."),
        ("database_indexes", r"slow quer(?:y|ies)|indexes|query performance", "Let's explore database performance a little further."),
        ("testing_cache", r"redis|cach(?:e|ing)", "You mentioned caching. Let's explore that a little further."),
        ("retries", r"retr(?:y|ies)|duplicate (?:orders?|payments?|requests?)", "Let's build on what you said about repeated requests."),
    ):
        if topic == key and re.search(rf"\b(?:{pattern})\b", text, re.I):
            return line
    return "That gives me some context. I'd like to hear how you approach a problem."
