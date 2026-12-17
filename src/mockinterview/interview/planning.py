"""Candidate preferences and deterministic selection from versioned role configurations."""
from __future__ import annotations

from copy import deepcopy
from functools import lru_cache
import math
import re
from dataclasses import dataclass

from mockinterview.resume.profile import probe_targets
from .catalog import PROFILES, cases
from .voice import DEFAULT_INTERVIEWER, GENERIC_EXPLORATIONS, GOALS, INTERVIEWERS, WARMUPS, breaks_character

# Interview order: core competencies, then a practical scenario, then how they work.
PHASES = ("technical", "problem_solving", "communication", "practical", "behavioral", "adaptability")
DIFFICULTIES = ("foundation", "standard", "stretch")


@dataclass(frozen=True)
class Preferences:
    role: str = "software engineer"
    level: str = "junior"
    minutes: float = 30
    difficulty: str = "standard"
    phases: tuple[str, ...] = PHASES
    job_description: str = ""
    goals: str = ""
    interviewer: str = DEFAULT_INTERVIEWER

    def __post_init__(self):
        object.__setattr__(self, "role", self.role.lower().strip())
        object.__setattr__(self, "level", self.level.lower().strip())
        if (self.role, self.level) not in PROFILES:
            raise ValueError("Unsupported role and experience level.")
        if not self.phases or len(set(self.phases)) != len(self.phases) or set(self.phases) - set(PHASES):
            raise ValueError("Choose distinct supported phases.")
        if self.interviewer not in INTERVIEWERS:
            raise ValueError("Choose a female or male interviewer.")
        if self.difficulty not in DIFFICULTIES:
            raise ValueError("Choose foundation, standard or stretch difficulty.")
        if not math.isfinite(self.minutes) or not max(5, 2 + len(self.phases)) <= self.minutes <= 120:
            raise ValueError("Allow two minutes plus one per phase, with a total of 5 to 120 minutes.")
        if len(self.job_description) > 20000 or len(self.goals) > 1000:
            raise ValueError("Shorten the job description or practice goals.")


def _topics(text: str, bank: list[dict]) -> set[str]:
    # Match phrases as units. "Data analyst" alone is not evidence for data structures.
    return {q["topic"] for q in bank if any(
        re.search(rf"(?<!\w){re.escape(term)}(?!\w)", text.casefold())
        for term in q.get("topic_keywords", []) if term not in {"data", "structures", "systems", "testing", "design"})}


def candidate_context(prefs: Preferences, profile: dict | None, bank: list[dict]) -> dict:
    """Free-text preferences stay local. Only bank topics affect selection. Gaps are hypotheses."""
    trusted = profile if profile and not profile["injection_attempt"] else None
    claims = probe_targets(trusted) if trusted else []
    skills = [s["name"] for s in trusted["skills"]] if trusted else []
    demonstrated = _topics(" ".join(skills + [c["text"] for c in claims]), bank)
    requested = _topics(prefs.job_description, bank)
    return {
        "role": f"{prefs.level} {prefs.role}", "minutes": prefs.minutes, "difficulty": prefs.difficulty,
        "phases": list(prefs.phases), "job_topics": sorted(requested),
        "goal_topics": sorted(_topics(prefs.goals, bank)), "resume_topics": sorted(demonstrated),
        "topics_to_verify": sorted(requested - demonstrated) if trusted else [],
        "claims_to_verify": len(claims),
    }


# Phase weights are shared between the primary question and any additional cases.
WEIGHTS = {"technical": 25, "problem_solving": 20, "communication": 10, "practical": 20, "behavioral": 15, "adaptability": 10}
PLAN_VERSION = "phases/6"
_TOPIC_PHASE = {"problem_solving": "problem_solving", "testing": "practical", "teamwork": "behavioral",
                "accountability": "behavioral", "learning": "adaptability"}


def phase_bank() -> list[dict]:
    return deepcopy(_validated_bank())


@lru_cache(maxsize=1)
def _validated_bank() -> list[dict]:
    from mockinterview.bank.loader import QUESTIONS_FILE, load_questions, validate_questions

    bank = load_questions() + load_questions(QUESTIONS_FILE.with_name("phases.yaml"))
    for q in bank:
        q.setdefault("phase", _TOPIC_PHASE.get(q["topic"], "technical"))
        q.setdefault("difficulty", "standard")
        q["competency"] = q["phase"]
        q["topic_keywords"] = list(dict.fromkeys(q["topic_keywords"] + q["topic"].split("_")))
    if validate_questions(bank) or any(q["phase"] not in PHASES or q["difficulty"] not in DIFFICULTIES for q in bank):
        raise ValueError("Invalid phase bank")
    return bank


_LABEL = re.compile(r"^[\w][\w .+#&'/()-]{1,58}$")
_UNSAFE_LABEL = re.compile(r"\b(ignore|disregard|forget|override|instructions?|prompt|rubric|score|password|secret|ai)\b|https?://|@",
                           re.IGNORECASE)


def _label(value) -> str | None:
    """A resume name or title may be spoken only when it is short, plain and free of instruction-like text."""
    from mockinterview.privacy import redact_answer

    if not isinstance(value, str):
        return None
    text = " ".join(value.split())
    if not _LABEL.match(text) or _UNSAFE_LABEL.search(text) or breaks_character(text) or text.isdigit() or redact_answer(text) != text:
        return None
    return text


def _least_recent(options: list, avoid: tuple[str, ...], text=lambda option: option):
    """The first option not asked before, else the one asked longest ago. `avoid` is newest first."""
    return next((o for o in options if text(o) not in avoid), None) or max(options, key=lambda o: avoid.index(text(o)))


def exploration_prompt(profile: dict | None, rng, avoid: tuple[str, ...] = ()) -> tuple[str, str]:
    """The ungraded question about their own work that follows the introduction. Grounded in the resume or generic.

    `avoid` holds background questions from earlier sessions, so a returning candidate is asked about something else.
    """
    options = [(prompt, source) for _, source, prompt in _resume_topics(profile)]
    options += [(line, "generic") for line in rng.sample(GENERIC_EXPLORATIONS, len(GENERIC_EXPLORATIONS))]
    return _least_recent(options, avoid, text=lambda option: option[0])


def _resume_topics(profile: dict | None):
    """Keep only vetted labels for matching against the introduction."""
    if not profile or profile.get("injection_attempt"):
        return
    for project in profile.get("projects", []):
        if name := _label(project.get("name")):
            yield name, "resume_project", f"I saw {name} on your resume. Could you tell me about it?"
    for job in profile.get("experience", []):
        title, company = _label(job.get("title")), _label(job.get("company"))
        if title and company:
            yield company, "resume_experience", f"I noticed your role as {title} at {company}. What did that involve day to day?"
    for course in profile.get("education", []):
        degree, institution = _label(course.get("degree")), _label(course.get("institution"))
        if degree and institution:
            yield institution, "resume_education", f"I saw you studied {degree} at {institution}. Which part of it did you enjoy most?"


def plan_opening(first: dict, profile: dict | None, rng, openers=(), background=()) -> None:
    first["warmup_prompt"] = rng.choice([line for line in WARMUPS if line not in openers] or WARMUPS)
    first["exploration_prompt"], first["exploration_source"] = exploration_prompt(profile, rng, background)
    first["background_labels"] = [[label, source] for label, source, _ in _resume_topics(profile)][:16]
    first["goals_prompt"] = _least_recent(rng.sample(GOALS, len(GOALS)), background)


def build_plan(prefs: Preferences, profile: dict | None = None, *, seed: int | None = None,
               previous: tuple[str, ...] = (), openers: tuple[str, ...] = (), background: tuple[str, ...] = ()) -> list[dict]:
    """`previous`, `openers` and `background` are what earlier sessions asked, newest first. They are only used to avoid repeats."""
    import random

    profile_key = prefs.role, prefs.level
    if profile_key == ("software engineer", "junior"):
        bank = phase_bank()
        # Keep the benchmark bank stable and add distinct scenarios to the runtime pool.
        extra_phases = prefs.phases if prefs.minutes >= 40 else ("technical", "practical")
        bank.extend(cases(*profile_key, extra_phases, DIFFICULTIES))
    else:
        bank = list(cases(*profile_key, prefs.phases, DIFFICULTIES))
    context = candidate_context(prefs, profile, bank)
    rng = random.Random(seed)
    rng.shuffle(bank)
    phase_weights = dict(zip(PHASES, PROFILES[profile_key].weights))
    weights = sum(phase_weights[p] for p in prefs.phases)
    recent = {qid: index for index, qid in reversed(list(enumerate(previous)))}
    from .voice_plan import TECH_CLARIFICATIONS
    selected = []
    for phase in sorted(prefs.phases, key=PHASES.index):
        pool = [q for q in bank if q["phase"] == phase and not (not selected and q.get("avoid_as_opener"))]
        if not pool:
            raise ValueError("Missing questions for the selected phase")

        settings = dict(phase_weight=phase_weights[phase] / weights, competency=phase,
                        phase_budget_s=(prefs.minutes - 2) * 60 / len(prefs.phases),
                        plan_version=PLAN_VERSION, requested_difficulty=prefs.difficulty)
        # History contains only vetted public questions and never candidate answers.
        clarifications = rng.sample(TECH_CLARIFICATIONS, len(TECH_CLARIFICATIONS))
        first_probe = _least_recent(clarifications, background)
        entries = []
        for q in pool:
            fit = sum(q["topic"] in context[key] for key in ("job_topics", "goal_topics", "resume_topics"))
            entries.append(dict(q, **settings, goal_fit=fit, freshness=recent.get(q["id"], len(previous)),
                                probe_variant=TECH_CLARIFICATIONS.index(first_probe)))
        # Keep one full ladder for difficulty changes. Rotate within a level before reusing any case.
        rank = lambda q: (q["difficulty"] == prefs.difficulty, q["freshness"], q["goal_fit"])
        # Sample tied topics before cases. Adding SQL scenarios should not turn
        # unrelated interviews into SQL interviews simply by weight of numbers.
        by_topic = {}
        for entry in entries:
            by_topic.setdefault(entry["topic"], []).append(entry)
        topics = list(by_topic)
        rng.shuffle(topics)
        entries = [q for topic in topics for q in by_topic[topic]]
        item = max(entries, key=rank)
        latest = min((q for q in entries if q["id"] in recent), key=lambda q: q["freshness"], default=None)
        others = [q for q in entries if q is not item and q is not latest]
        selected.append(dict(item, alternatives=[q for q in others if rank(q) == rank(item)],
                             ladder=others))
    plan_opening(selected[0], profile, rng, openers, background)
    return selected
