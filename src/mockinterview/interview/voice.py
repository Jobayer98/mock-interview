"""The interviewer's fixed spoken lines.

Everything here comes from code and never depends on a score (I17), so wording cannot reveal how the candidate is doing.
Instructions about the interface belong to the client, not in the interviewer's mouth.
"""
from __future__ import annotations

import random
import re
from collections.abc import Sequence
from dataclasses import dataclass, field

VOICE_VERSION = "voice/0.10"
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
_POSITIVE = re.compile(r"\b(good|great|fine|well|okay|ok|alright|nice|excellent|fantastic|wonderful|not bad)\b", re.IGNORECASE)
_NEGATED = re.compile(r"\bnot (?:so |that |very |too |really |feeling )?(?:good|great|well|fine|okay|ok)\b", re.IGNORECASE)
WARMUPS = (
    WARMUP,
    "Let's start with you. Could you briefly introduce yourself?",
    "To begin, could you give me a short introduction to yourself?",
    "I'd love to start by hearing about you. Could you introduce yourself?",
    "Could you start by telling me a little about yourself?",
)
# After the introduction and before any scored question: talk about their own work, as a person would.
EXPLORE_LEADS = ("I'd like to hear a bit more about your background.", "Let's talk a little about what you've worked on.")
# One follow-up after the background answer when nothing more specific is available. Safe on any answer.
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
    r"\b(career goals?|my goal|i(?:'m| am) looking for|i(?:'d| would)? (?:hope|want|like|love) to (?:become|work|be|speciali[sz]e|move into|get into)"
    r"|i(?:'m| am) (?:really |most |very )?(?:interested in|passionate about)|long[- ]term)\b", re.IGNORECASE)
CANDIDATE_QUESTIONS = "That's all my questions. Before we wrap up, do you have any questions for me?"
HAVE_QUESTIONS = "Do you have any questions for me?"
MORE_QUESTIONS = "What else would you like to ask?"
GO_AHEAD = "Of course, go ahead."
# True in every mode: the answers are assessed and the candidate gets a report. It promises no contact from an employer.
NEXT_STEPS = "After this, your answers will be reviewed and you'll see the results in your report."
GOODBYE = f"{NEXT_STEPS} Thank you for your time today."
FROM_DESCRIPTION = "The job description says: {fact} That's as much as I can tell you about it."
NOT_KNOWN = "I don't have that information, and I'd rather not guess. The hiring team would be the right people to ask."
NO_RESULTS_YET = "I can't comment on that during the interview. Your report will cover it."
OUTRO_NO_QUESTIONS = f"No problem. {GOODBYE}"
OUTRO_WITH_QUESTION = f"Thanks for asking. The hiring team can give you a better answer on that. {GOODBYE}"

# Replies to turns that are not answers. No LLM call, and nothing here defines or hints at rubric content.
REPEAT = "Sure. {question}"
CLARIFY = (
    "Sure. I'm looking for your own understanding here, and it's fine if parts of it are new to you. "
    "{question} Give it your best shot, or we can move on."
)
UNCLEAR = "Sorry, I didn't quite catch that. Could you say it again, in English?"
# Live speech only: a fragment is kept and the candidate goes on, instead of it closing the question.
# Said after a long silence in live voice. Never a new turn, and never a reason to skip the question.
CHECK_INS = ("Take your time. I'm listening.", "I'm still here. I can repeat the question, or we can move on to the next one.")
GO_ON = "I only caught a little of that. Please go on, I'm listening."
ADDED = "Thanks for adding that. {question}"
TAKE_YOUR_TIME = "Of course, take your time."
STILL_HERE = "I'm here, take your time. Go ahead whenever you're ready."
SUPPORT = (
    "That's completely okay, there's no rush at all. Take a moment, and when you're ready "
    "you can carry on, we can move on to another question, or we can stop here."
)
# The candidate knows from the app that this is AI practice. The interviewer stays in character but never lies when asked (I18).
IDENTITY = "I'm an AI interviewer, and this is a practice session. {question}"
CRISIS = (
    "I'm really sorry you're feeling this way, and I'm glad you said something. I'm an AI practice tool, so I can't give you "
    "the support you deserve. Please reach out right now to someone you trust, or to a local emergency or crisis service. "
    "I'll end our session here."
)
OUT_OF_TIME = "We're just about out of time, so I'll stop my questions there."
STOPPING = "Of course, we can stop here. Thanks for your time today."
MOVE_ON = "Let's leave that one there."
NO_PROBLEM = ("No problem.", "That's fine.", "Okay, no problem.")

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

# Between phases the lead-in says what kind of conversation comes next.
PHASE_TRANSITIONS = {
    "technical": ("Let's move on to a technical topic.",),
    "problem_solving": ("Let's turn to problem-solving.", "Let's talk about how you approach problems."),
    "communication": ("Let's talk about communicating with other people.",),
    "practical": ("Let me give you a realistic situation.", "Let's take something you might face on the job."),
    "behavioral": ("Let's step away from the technical side. I'd like to hear about your own experience.",),
    "adaptability": ("Let's talk about how you handle new or changing situations.",),
}

_NO_QUESTIONS = re.compile(r"^(no|nope|none|nothing|not really|i don't|i do not|that's all|that's it)\b", re.IGNORECASE)


def opening(role: str = DEFAULT_ROLE_LABEL, name: str = PERSONA_NAME, phases: Sequence[str] = (), questions_at_end: bool = True) -> str:
    """The welcome. With phases it also explains the structure, without counting questions."""
    line = OPENING.format(name=name, role=role)
    topics = [name for name, covered in _STRUCTURE if covered & set(phases)]
    if not topics:
        return line
    listed = topics[0] if len(topics) == 1 else f"{', '.join(topics[:-1])} and {topics[-1]}"
    end = ", and leave time for your questions at the end" if questions_at_end else ""
    return f"{line} We'll start with your background, then cover {listed}{end}. Take whatever time you need to think."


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
        return self._rng().choice(NO_PROBLEM)

    def greeting(self) -> str:
        return self._rng().choice(GREETINGS)

    def rapport_reply(self, text: str) -> str:
        """Neutral and warm, from what they wrote. Never a judgement of how they are doing in the interview (I17)."""
        good = _POSITIVE.search(text) and not _NEGATED.search(text)
        return self._rng().choice(RAPPORT_GOOD if good else RAPPORT_NEUTRAL)

    def exploration_followup(self) -> str:
        return self._rng().choice(EXPLORE_FOLLOWUPS)

    def exploration_lead(self) -> str:
        return self._rng().choice(EXPLORE_LEADS)

    def transition(self, previous_type: str, next_type: str, phase: str | None = None) -> str:
        options = TRANSITIONS.get((previous_type, next_type), ("Let's move on.",))
        if phase in PHASE_TRANSITIONS and previous_type != "start":
            options = PHASE_TRANSITIONS[phase]
        fresh = [t for t in options if t not in self.used_transitions] or list(options)
        choice = self._rng().choice(fresh)
        self.used_transitions.append(choice)
        return choice
