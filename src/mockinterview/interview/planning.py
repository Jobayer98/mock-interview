"""Candidate preferences and deterministic selection from versioned role configurations."""
from __future__ import annotations

import math
import re
from dataclasses import dataclass

from mockinterview.resume.profile import probe_targets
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
        if (self.role.lower().strip(), self.level.lower().strip()) != ("software engineer", "junior"):
            raise ValueError("Only junior software engineer interviews are supported.")
        if not self.phases or len(set(self.phases)) != len(self.phases) or set(self.phases) - set(PHASES):
            raise ValueError("Choose distinct supported phases.")
        if self.interviewer not in INTERVIEWERS:
            raise ValueError("Choose a female or male interviewer.")
        if self.difficulty not in DIFFICULTIES:
            raise ValueError("Choose foundation, standard or stretch difficulty.")
        if not math.isfinite(self.minutes) or not 2 + 3 * len(self.phases) <= self.minutes <= 120:
            raise ValueError("Allow two minutes for opening and closing plus three per phase, up to 120 minutes.")
        if len(self.job_description) > 20000 or len(self.goals) > 1000:
            raise ValueError("Shorten the job description or practice goals.")


def _topics(text: str, bank: list[dict]) -> set[str]:
    words = set(re.findall(r"[\w+#-]+", text.casefold()))
    return {q["topic"] for q in bank if words.intersection(q.get("topic_keywords", []))}


def candidate_context(prefs: Preferences, profile: dict | None, bank: list[dict]) -> dict:
    """Free-text preferences stay local. Only bank topics affect selection. Gaps are hypotheses."""
    trusted = profile if profile and not profile["injection_attempt"] else None
    claims = probe_targets(trusted) if trusted else []
    skills = [s["name"] for s in trusted["skills"]] if trusted else []
    demonstrated = _topics(" ".join(skills + [c["text"] for c in claims]), bank)
    requested = _topics(prefs.job_description, bank)
    return {
        "role": "junior software engineer", "minutes": prefs.minutes, "difficulty": prefs.difficulty,
        "phases": list(prefs.phases), "job_topics": sorted(requested),
        "goal_topics": sorted(_topics(prefs.goals, bank)), "resume_topics": sorted(demonstrated),
        "topics_to_verify": sorted(requested - demonstrated) if trusted else [],
        "claims_to_verify": len(claims),
    }


# Each selected phase gets one scored question plus bounded probes.
WEIGHTS = {"technical": 25, "problem_solving": 20, "communication": 10, "practical": 20, "behavioral": 15, "adaptability": 10}
PLAN_VERSION = "phases/4"
_TOPIC_PHASE = {"problem_solving": "problem_solving", "testing": "practical", "teamwork": "behavioral",
                "accountability": "behavioral", "learning": "adaptability"}


def phase_bank() -> list[dict]:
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

    bank = phase_bank()
    context = candidate_context(prefs, profile, bank)
    rng = random.Random(seed)
    rng.shuffle(bank)
    weights = sum(WEIGHTS[p] for p in prefs.phases)
    selected = []
    for phase in sorted(prefs.phases, key=PHASES.index):
        pool = [q for q in bank if q["phase"] == phase and not (not selected and q.get("avoid_as_opener"))]
        if not pool:
            raise ValueError("Missing questions for the selected phase")

        def priority(q):
            topic = q["topic"]
            fit = sum(topic in context[key] for key in ("job_topics", "goal_topics", "resume_topics"))
            age = previous.index(q["id"]) if q["id"] in previous else len(previous)
            return (age, q["difficulty"] == prefs.difficulty, fit)

        item = max(pool, key=priority)
        settings = dict(phase_weight=WEIGHTS[phase] / weights, competency=phase,
                        phase_budget_s=(prefs.minutes - 2) * 60 / len(prefs.phases),
                        plan_version=PLAN_VERSION, requested_difficulty=prefs.difficulty)
        # Equally suitable items stay available for what we learn from the conversation (same level, same fit).
        alternatives = [dict(q, **settings) for q in pool if q != item and priority(q) == priority(item)
                        and q["difficulty"] == item["difficulty"]]
        # The rest of the phase ladder lets the engine pick the level the candidate is working at. Questions asked in
        # earlier sessions are left out. Once the whole phase has been asked, only the latest one stays out, so two
        # sessions in a row never share a question. goal_fit keeps their goals and resume first.
        latest = min((q["id"] for q in pool if q["id"] in previous), key=previous.index, default=None)
        ladder = [dict(q, **settings, goal_fit=priority(q)[2]) for q in pool if q != item
                  and (q["id"] not in previous or (item["id"] in previous and q["id"] != latest))]
        selected.append(dict(item, **settings, alternatives=alternatives, ladder=ladder, goal_fit=priority(item)[2]))
    plan_opening(selected[0], profile, rng, openers, background)
    return selected
