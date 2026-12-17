"""Answer the candidate's own questions at the close, using only the job description they supplied.

Nothing here calls a model. A fact is spoken as a sentence from that description, with its source named, or not at all,
so the interviewer never invents anything about a role or an employer (I12). The description is untrusted text (I3).
"""
from __future__ import annotations

import re

from mockinterview.privacy import redact_answer

from . import voice

MAX_CANDIDATE_QUESTIONS = 3
MAX_FACTS = 80
_UNSAFE = re.compile(r"\b(ignore|disregard|forget|override|instructions?|prompts?|rubric|score|password|secret|interviewer)\b"
                     r"|https?://|www\.|[<>{}@]", re.IGNORECASE)
_NEXT_STEPS = re.compile(r"\b(next steps?|what happens (next|after)|(when|how) (will|would|do|can) i (hear|know|find out)"
                         r"|hear back|rest of the process|hiring process)\b", re.IGNORECASE)
_RESULTS = re.compile(r"\b(how (did|have) i (do|done)|did i (do (well|okay|ok)|pass)|how was i|my (performance|score|result|answers)"
                      r"|(any|some|your) feedback|what could i (have )?(improve|done))\b", re.IGNORECASE)
_ASKING = re.compile(r"\b(what|what's|how|who|when|where|why|which|is there|are there|is it|do you|does|will i|would i|can you|could you"
                     r"|tell me|like to know|wanted to know|curious|wondering)\b", re.IGNORECASE)
_WANTS_TO_ASK = re.compile(r"\b(a|one|some|few|couple of|two) (quick )?questions?\b|\bask you\b", re.IGNORECASE)
# Words that mean the same topic in a question and in a job description.
_TOPICS = tuple(re.compile(rf"\b({words})\b", re.IGNORECASE) for words in (
    r"stack|technolog\w+|tools?|languages?|frameworks?|python|java|javascript|typescript|react|sql",
    r"teams?|teammates?|colleagues?|squad",
    r"responsib\w+|day to day|day-to-day|typical day|duties|tasks?|you will|you'll",
    r"mentor\w*|training|learning|growth|onboarding|career|progression",
    r"remote|hybrid|on-?site|office|location|located|based in",
    r"salary|compensation|pay|paid|benefits?|bonus|leave",
    r"hours|shifts?|schedule|full-time|part-time|overtime",
    r"products?|customers?|clients?|users|platform|mission",
    r"requirements?|qualifications?|skills?|experience",
))


def role_facts(job_description: str) -> list[str]:
    """Plain sentences that are safe to read out. Anything that looks like an instruction, link or contact is dropped."""
    facts = []
    for part in re.split(r"[\r\n]+|(?<=[.!?])\s+", job_description):
        text = " ".join(part.split()).strip(" -*•·–\t")
        if not 4 <= len(text.split()) <= 30 or "?" in text or _UNSAFE.search(text) or voice.breaks_character(text) or redact_answer(text) != text:
            continue
        facts.append(text if text[-1] in ".!" else text + ".")
    return list(dict.fromkeys(facts))[:MAX_FACTS]


def find_fact(question: str, facts: list[str], used: list[str]) -> str | None:
    """The unused sentence on the same topic as the question, or None. Never a loose match on ordinary words."""
    topics = [t for t in _TOPICS if t.search(question)]
    words = {w for w in re.findall(r"[a-z]{5,}", question.lower())}

    def score(fact: str) -> tuple[int, int]:
        return sum(bool(t.search(fact)) for t in topics), len(words & set(re.findall(r"[a-z]{5,}", fact.lower())))

    best = max((f for f in facts if f not in used), key=score, default=None)
    return best if best is not None and score(best)[0] else None


def is_question(reply: str) -> bool:
    return "?" in reply or (not voice.has_no_questions(reply) and bool(_ASKING.search(reply)))


def wants_to_ask(reply: str) -> bool:
    """They said they have a question but have not asked it yet."""
    return not is_question(reply) and not re.match(r"\s*(no|nope|not|i don't|i do not)\b", reply.replace("’", "'"), re.IGNORECASE) \
        and bool(_WANTS_TO_ASK.search(reply))


def answer(question: str, facts: list[str], used: list[str]) -> tuple[str, str | None]:
    """What to say, and the job description sentence it used if any."""
    if _RESULTS.search(question):
        return voice.NO_RESULTS_YET, None
    if _NEXT_STEPS.search(question):
        return voice.NEXT_STEPS, None
    fact = find_fact(question, facts, used)
    return (voice.FROM_DESCRIPTION.format(fact=fact), fact) if fact else (voice.NOT_KNOWN, None)
