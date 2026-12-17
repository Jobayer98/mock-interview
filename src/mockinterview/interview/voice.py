"""The interviewer's fixed spoken lines.

Everything here comes from code and never depends on a score (I17), so wording cannot reveal how the candidate is doing.
Instructions about the interface belong to the client, not in the interviewer's mouth.
"""
from __future__ import annotations

import random
import re
from collections.abc import Sequence
from dataclasses import dataclass, field

VOICE_VERSION = "voice/0.13"
# The interviewer the candidate picked. The name they hear and the voice that says it always come from the same choice.
# Voices per provider are in web/realtime.py. Change a name here and in frontend/src/shared.tsx (a test compares them).
INTERVIEWERS = {"female": "Sarah", "male": "Daniel"}
DEFAULT_INTERVIEWER = "female"
PERSONA_NAME = INTERVIEWERS[DEFAULT_INTERVIEWER]
DEFAULT_ROLE_LABEL = "junior software engineer"

OPENING = "Hi, thanks for joining today. I'm {name}, and I'll be interviewing you for the {role} role."
# What the interviewer says the interview covers, in spoken order. Short on purpose: nobody remembers a list of six.
_STRUCTURE = (("some technical topics", {"technical", "problem_solving"}), ("a practical scenario", {"practical"}),
              ("how you work with others", {"communication", "behavioral", "adaptability"}))
WARMUP = "To start, could you tell me a little about yourself?"
# A human interview opens one step at a time: a greeting, then the introduction, then their work. One ask per turn.
GREETINGS = ("How are you doing today?", "How's your day going so far?")
RAPPORT_GOOD = ("Glad to hear it.", "Good to hear.")
RAPPORT_NEUTRAL = ("Thanks for letting me know.", "Thanks for sharing that.")
REASSURANCE = "It's understandable to feel that way. Take your time, and feel free to ask me to clarify anything."
FIRST_INTERVIEW = "Thanks for letting me know. We'll take it one question at a time, and you can pause to think."
_NERVOUS = re.compile(r"\b(nervous|anxious|a bit stressed|worried)\b", re.I)
_FIRST = re.compile(r"\b(?:my|the) first (?:ever |job |technical )*interview\b", re.I)
_POSITIVE = re.compile(r"\b(good|great|fine|well|okay|ok|alright|nice|excellent|fantastic|wonderful|not bad)\b", re.IGNORECASE)
_NEGATED = re.compile(r"\bnot (?:so |that |very |too |really |feeling )?(?:good|great|well|fine|okay|ok)\b", re.IGNORECASE)
WARMUPS = (
    WARMUP,
    "Let's start with you. Could you briefly introduce yourself?",
    "Could you tell me a little about yourself and your interests?",
    "I'd love to start by hearing about you. Could you introduce yourself?",
    "Could you start by telling me a little about yourself?",
)
# After the introduction and before any scored question: talk about their own work, as a person would.
EXPLORE_LEADS = ("I'd like to hear a bit more about your background.", "Let's talk a little about what you've worked on.")
# Neutral options when no grounded follow-up is available.
EXPLORE_FOLLOWUPS = (
    "What was the most challenging part of that for you?",
    "What did you decide or build yourself there?",
    "What would you do differently if you did it again?",
)
GENERIC_EXPLORATIONS = (
    "Tell me about a project or piece of coursework you're proud of.",
    "What's something you've built or worked on recently that you enjoyed?",
    "Tell me about something you built as part of a team.",
    "What's a problem you worked on that taught you something new?",
)
# The last background question: where they want to go. Ungraded, and left out when they have already said it.
GOALS = (
    "What kind of work would you like to do next?",
    "What interests you most about this kind of role?",
    "Where would you like your career to go over the next few years?",
)
_GOALS_COVERED = re.compile(
    r"\b(career goals?|my goal|i(?:'m| am) looking for|i(?:'d| would)? (?:hope|want|like|love) to (?:become|work|be|speciali[sz]e|move into|get into|focus on|pursue)"
    r"|i(?:'m| am) (?:really |most |very )?(?:interested in|passionate about)|long[- ]term)\b", re.IGNORECASE)
CANDIDATE_QUESTIONS = "That's all my questions. Before we wrap up, do you have any questions for me?"
HAVE_QUESTIONS = "Do you have any questions for me?"
MORE_QUESTIONS = "What else would you like to ask?"
GO_AHEAD = "Of course, go ahead."
# True in every mode: the answers are assessed and the candidate gets a report. It promises no contact from an employer.
NEXT_STEPS = "After we finish, you'll receive a summary of the interview."
GOODBYE = f"{NEXT_STEPS} Thank you for your time today. It was a pleasure speaking with you."
FROM_DESCRIPTION = "The job description says: {fact} That's as much as I can tell you about it."
NOT_KNOWN = "I don't have that information, and I'd rather not guess. The hiring team would be the right people to ask."
NO_RESULTS_YET = "I'll leave the assessment until after we've finished our conversation."
OUTRO_NO_QUESTIONS = GOODBYE
OUTRO_WITH_QUESTION = f"Thanks for asking. The hiring team can give you a better answer on that. {GOODBYE}"

# Replies to turns that are not answers. No LLM call, and nothing here defines or hints at rubric content.
REPEAT = "Sure. {question}"
CLARIFY = (
    "Sure. Just tell me what you know about it, in your own words. It's fine if parts of it are new to you. "
    "{question} Give it a try, or we can move on."
)
UNCLEAR = "Sorry, I didn't quite catch that. Could you say it again, in English?"
# Live speech only: a fragment is kept and the candidate goes on, instead of it closing the question.
# Live voice, after a few seconds of silence. The second is for when several questions in a row got no answer.
CHECK_INS = ("I'm listening. Go ahead when you're ready.", "I can't hear you, so I'll wait here. Just start speaking when you're ready.")
GO_ON = "I only caught a little of that. Please go on, I'm listening."
ADDED = "Thanks for adding that. {question}"
TAKE_YOUR_TIME = "Of course, take your time."
STILL_HERE = "I'm here, take your time. Go ahead whenever you're ready."
SUPPORT = (
    "That's completely okay, there's no rush at all. Take a moment, and when you're ready "
    "you can carry on, we can move on to another question, or we can stop here."
)
# The candidate knows from the app that this is AI practice. The interviewer stays in character but never lies when asked (I18).
IDENTITY = "I'm an AI interviewer. This conversation doesn't affect a hiring decision. {question}"
_BREAKS_CHARACTER = re.compile(
    r"\b(?:mock|practice|pretend|simulated|training|sample)\s+(?:job |technical )?(?:interview|session|round)\b"
    r"|\b(?:role[- ]?play|as an ai|ai interviewer|interview (?:practice|simulation)|this is (?:just |only )?(?:a )?(?:practice|simulation|mock))\b", re.I)


def breaks_character(text: str) -> bool:
    """Filter generated or quoted speech without blocking technical terms such as mock objects."""
    return bool(_BREAKS_CHARACTER.search(" ".join(text.split())))


CRISIS = (
    "I'm really sorry you're feeling this way, and I'm glad you said something. I'm an AI interviewer, so I can't give you "
    "the support you deserve. Please reach out right now to someone you trust, or to a local emergency or crisis service. "
    "I'll end our session here."
)
OUT_OF_TIME = "We're just about out of time, so I'll stop my questions there."
STOPPING = "Of course, we can stop here. Thanks for your time today."
MOVE_ON = "Let's leave that one there."
NO_PROBLEM = ("No problem.", "That's fine.", "Of course.")

ACKNOWLEDGEMENTS = (
    "Okay, thanks.",
    "Got it.",
    "Alright, thank you.",
    "Okay.",
    "Thanks for explaining that.",
    "I see, thanks.",
    "Understood.",
    "Thanks for that.",
)

TRANSITIONS: dict[tuple[str, str], tuple[str, ...]] = {
    ("start", "behavioral"): ("Let's begin with a question about your experience.",),
    ("start", "technical"): ("Let's begin with something technical.",),
    ("behavioral", "technical"): ("Let's switch to something more technical.", "I'd like to move on to a technical topic now."),
    ("technical", "technical"): ("Let's look at a different topic.", "Let me ask about something else.", "Here's another one."),
    ("technical", "behavioral"): ("Let's step away from the technical side for a moment.", "I'd like to hear about your experience now."),
    ("behavioral", "behavioral"): ("Let me ask about a different situation.",),
}

_NO_QUESTIONS = re.compile(r"^(no|nope|none|nothing|not really|i don't|i do not|that's all|that's it)\b", re.IGNORECASE)


def agenda(phases: Sequence[str], questions_at_end: bool = True) -> str:
    """A short overview after the candidate has had a chance to speak."""
    topics = [name for name, covered in _STRUCTURE if covered & set(phases)]
    if not topics:
        return ""
    listed = topics[0] if len(topics) == 1 else f"{', '.join(topics[:-1])} and {topics[-1]}"
    end = " We'll leave time for your questions, too." if questions_at_end else ""
    return f"We'll start with your background, then cover {listed}.{end}"


def opening(role: str = DEFAULT_ROLE_LABEL, name: str = PERSONA_NAME, phases: Sequence[str] = (), questions_at_end: bool = True) -> str:
    return f"{OPENING.format(name=name, role=role)} {agenda(phases, questions_at_end)}".strip()


def goals_covered(texts: Sequence[str]) -> bool:
    return any(_GOALS_COVERED.search(text.replace("’", "'")) for text in texts)


def has_no_questions(reply: str) -> bool:
    cleaned = reply.replace("’", "'").strip()
    return "?" not in cleaned and len(cleaned.split()) <= 8 and bool(_NO_QUESTIONS.match(cleaned))


@dataclass
class Phrasing:
    """Picks acknowledgements and transitions with no immediate repeat.

    Every field is plain data and each pick comes from the seed and a draw counter, so a saved interview resumes with the same wording.
    """

    seed: int | None = None
    draws: int = 0
    last_ack: str | None = None
    used_transitions: list[str] = field(default_factory=list)

    def __post_init__(self) -> None:
        if self.seed is None:
            self.seed = random.randrange(2**32)

    def _rng(self) -> random.Random:
        self.draws += 1
        return random.Random(f"{self.seed}:{self.draws}")

    def acknowledgement(self) -> str:
        choice = self._rng().choice([a for a in ACKNOWLEDGEMENTS if a != self.last_ack])
        self.last_ack = choice
        return choice

    def no_problem(self) -> str:
        self.last_ack = self._rng().choice([line for line in NO_PROBLEM if line != self.last_ack])
        return self.last_ack

    def greeting(self) -> str:
        return self._rng().choice(GREETINGS)

    def rapport_reply(self, text: str) -> str:
        """Neutral and warm, from what they wrote. Never a judgement of how they are doing in the interview (I17)."""
        if _NERVOUS.search(text) and not re.search(r"\bnot (?:at all |very )?(?:nervous|anxious|worried)\b", text, re.I):
            return REASSURANCE
        if _FIRST.search(text):
            return FIRST_INTERVIEW
        good = _POSITIVE.search(text) and not _NEGATED.search(text)
        return self._rng().choice(RAPPORT_GOOD if good else RAPPORT_NEUTRAL)

    def exploration_followup(self) -> str:
        return self._rng().choice(EXPLORE_FOLLOWUPS)

    def exploration_lead(self) -> str:
        return self._rng().choice(EXPLORE_LEADS)

    def transition(self, previous_type: str, next_type: str) -> str:
        options = TRANSITIONS.get((previous_type, next_type), ("Let's move on.",))
        fresh = [t for t in options if t not in self.used_transitions] or list(options)
        choice = self._rng().choice(fresh)
        self.used_transitions.append(choice)
        return choice
