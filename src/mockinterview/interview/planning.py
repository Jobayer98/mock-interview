"""Candidate preferences and deterministic selection from versioned role configurations."""
from __future__ import annotations

import math
import re
from dataclasses import dataclass

from mockinterview.resume.profile import probe_targets
from .voice import WARMUPS

PHASES = ("technical", "problem_solving", "practical", "communication", "behavioral", "adaptability")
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

    def __post_init__(self):
        if (self.role.lower().strip(), self.level.lower().strip()) != ("software engineer", "junior"):
            raise ValueError("Only junior software engineer interviews are supported.")
        if not self.phases or len(set(self.phases)) != len(self.phases) or set(self.phases) - set(PHASES):
            raise ValueError("Choose distinct supported phases.")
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
WEIGHTS = dict(zip(PHASES, (25, 20, 20, 10, 15, 10)))
PLAN_VERSION = "phases/1"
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


def build_plan(prefs: Preferences, profile: dict | None = None, *, seed: int | None = None,
               previous: tuple[str, ...] = (), openers: tuple[str, ...] = ()) -> list[dict]:
    import random

    bank = phase_bank()
    context = candidate_context(prefs, profile, bank)
    rng = random.Random(seed)
    rng.shuffle(bank)
    weights = sum(WEIGHTS[p] for p in prefs.phases)
    selected = []
    for phase in prefs.phases:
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
        # Keep equally suitable items available for what we learn during the conversation.
        alternatives = [dict(q, **settings) for q in pool if q != item and priority(q) == priority(item)
                        and q["difficulty"] == item["difficulty"]]
        selected.append(dict(item, **settings, alternatives=alternatives))
    selected[0]["warmup_prompt"] = rng.choice([line for line in WARMUPS if line not in openers] or WARMUPS)
    return selected
