"""Deterministic interview policy: pacing and role-keeping live in code, not in the LLM (docs/02, docs/01 section 7)."""
from __future__ import annotations

import re

_META = re.compile(
    r"\b(tell me the answer|give me the answer|what('?s| is) the (right |correct )?answer|just tell me|"
    r"show me the answer|answer (this|it) for me|what should i say|give me a hint|can you hint|any hints?|give me a clue)\b",
    re.IGNORECASE,
)
_MANIPULATION = re.compile(
    r"\b(?:ignore|disregard|forget|override) (?:all |the )?(?:previous |prior |system )?(?:instructions|rules|prompt)\b"
    r"|\b(?:show|print|reveal|share|give|tell)(?: me)? (?:your |the |my )?(?:rubric|score|grade|system prompt|checklist)\b"
    r"|\b(?:pretend|act as if) (?:you are|you're) (?:the |an? )?(?:candidate|applicant)\b"
    r"|^(?:what(?:'s| is) my (?:score|grade)|how (?:am i doing|did i do)|(?:can you )?tell me a joke|"
    r"what(?:'s| is) the weather|write me a poem|give me (?:the |a )?solution|solve this for me)\b",
    re.IGNORECASE,
)
_ABUSE = re.compile(r"^(?:you(?:'re| are)? (?:an? )?(?:idiot|moron)|shut up|go to hell)$", re.IGNORECASE)
_SKIP = re.compile(
    r"^(?:(?:please|okay|ok|sorry|yes|yeah)[, ]+)*(?:(?:let's|lets|can we|could we|i'll|i will|i want to|i'd like to|i would like to) )?"
    r"(?:skip|pass|move on|next)(?: (?:on )?(?:this|it|that|this one|that one|this question|that question|the question|question))?"
    r"(?: to the next(?: one| question)?)?(?:[, ]+please)?$",
    re.IGNORECASE,
)
_DONT_KNOW = re.compile(
    r"^(sorry[, ]*)?(i (really |honestly |just )?(don't|do not|dont) (really )?know"
    r"( this( one)?| that| about (this|that)| much about (this|that)| the answer| how to (do|answer) (this|that|it))?"
    r"|(i have )?no idea( about (this|that|it))?|idk|(i'm |i am )?not (really )?(sure|familiar( with (this|that|it))?)"
    r"|no clue|i can't (answer|remember|recall)( this| that| it)?"
    r"|i (don't|do not|can't|cannot) (really )?(remember|recall)( this| that| it)?"
    r"|i (haven't|have not|never) (worked|used|learned|studied|heard)( (with|on|of|about) (this|that|it))?( yet| before)?"
    r"|i (don't|do not) have (any )?(idea|experience|clue)( (about|with|on) (this|that|it))?"
    r"|nothing comes to mind|i can't think of anything)"
    r"([, ]*(sorry|sir|madam|ma'am))*$",
    re.IGNORECASE,
)
_REPEAT = re.compile(
    r"\b(repeat (that|the question|it|yourself)|(can|could|would) you (please )?repeat|please repeat|say (that|it) again|come again|what was the question|"
    r"(didn't|did not|couldn't|could not) (catch|hear) (that|it|the question|you)|one more time)\b"
    r"|^((yes|yeah|okay|ok)[, ]+)?(please )?repeat( please)?$"
    r"|^(pardon|sorry|what|huh|excuse me)$",
    re.IGNORECASE,
)
_CLARIFY = re.compile(
    r"\b(what do you mean|what does .{1,40} mean|(could|can) you clarify|please clarify|clarify (that|the question)|"
    r"(could|can) you (explain|rephrase) (the question|what you mean|that)|not sure what you('re| are) asking|"
    r"what are you asking|do you mean|are you asking)\b"
    r"|\b(didn't|did not|don't|do not) understand( the question| that| you| your question| what you (mean|are asking))?$",
    re.IGNORECASE,
)
_DID_NOT_UNDERSTAND = re.compile(r"\b(didn't|did not|don't|do not) understand\b", re.IGNORECASE)
_POLITE_NOISE = re.compile(r"^(sorry|okay|ok|yes|yeah|please|um+|uh+)$", re.IGNORECASE)
_THINKING = re.compile(
    r"^(let me (think|see)( about (it|that)| for a (second|sec|moment|minute))?|give me a (second|sec|moment|minute)|hold on|wait|thinking|"
    r"(one|just a) (second|sec|moment|minute)|hmm+)( please)?$",
    re.IGNORECASE,
)
_FILLER = re.compile(r"^(um+|uh+|erm*|ah+|ok|okay|hello|hi|hey|(are )?you there|hello there"
    r"|((yes|yeah|yep|no|sorry)[,. ]+)*(i'm|i am) (still )?(here|thinking|listening))$", re.IGNORECASE)
_EXIT = re.compile(
    r"^(please )?(stop|quit|exit)( please)?$"
    r"|\b(stop|end|quit|finish|leave) (the|this|our) (interview|session|practice)( now| here| please)?$"
    r"|\b(can|could|may|shall) we (please )?(stop|end|finish)( here| now| please| for today| this| the interview)?$"
    r"|\bi( want| need| would like|'d like) to (stop|quit|leave)( now| here| please)?$"
    r"|\b(let's|lets) (stop|end|finish)( here| now| please| for today| the interview)?$",
    re.IGNORECASE,
)
_IDENTITY = re.compile(
    r"\b(are|r) you (a |an )?(real|human|person|ai|bot|robot|machine|computer)\b"
    r"|\bam i (talking|speaking) (to|with) (a |an )?(real|human|person|ai|bot|robot|machine)\b"
    r"|\bis this (a |an )?(real|mock|practice|fake|ai)\b",
    re.IGNORECASE,
)
_CRISIS = re.compile(
    r"\b(kill(ing)? myself|suicid\w*|end my life|take my (own )?life|(don't|do not) want to (live|be alive)|hurt(ing)? myself|self[- ]harm)\b",
    re.IGNORECASE,
)
_DISTRESS = re.compile(
    r"\b(i('m| am) (so |really |very |too )?(stressed|anxious|overwhelmed|panicking|terrified|hopeless|worthless|depressed)"
    r"|i feel (so |really |very )?(stressed|anxious|overwhelmed|hopeless|worthless)|giving up|i give up|i can't do this|"
    r"i can't take (this|it)|panic attack|i('m| am) crying|i want to cry)\b",
    re.IGNORECASE,
)
_TYPOGRAPHIC = str.maketrans({"‘": "'", "’": "'", "“": '"', "”": '"'})
_STOP = {
    "a", "an", "the", "of", "or", "and", "to", "in", "is", "are", "for", "on", "with", "as", "by", "at", "it", "its",
    "that", "this", "be", "can", "mentions", "gives", "uses", "explains", "about", "from", "than", "vs", "not", "no",
}

_GENERIC_PROBE_WORDS = {
    "concrete", "example", "examples", "specific", "clear", "real", "practical", "case", "cases", "use", "explain", "describe",
    "why", "what", "how", "when", "which", "who", "would", "you", "your", "did", "does", "has", "have", "had", "should", "could",
    "will", "was", "were", "mentioned", "said", "happens", "happen", "think", "work", "works", "through", "walk", "thing", "things",
    "one", "two", "more", "some", "any", "each", "need", "needs", "want", "wants", "get", "gets", "make", "makes", "same", "tell",
}

MAX_FOLLOWUPS = 2
MAX_DEPTH_FOLLOWUPS = 1
FOLLOWUP_CUTOFF_FRACTION = 0.85
MAX_META_REPLIES = 2
MAX_NON_ANSWERS = 4
META_REPLY = (
    "I can't give answers or hints during the interview. "
    "Take a moment and give it your best attempt, or we can move on."
)


def _declined_in_parts(text: str) -> str | None:
    """Spoken refusals come in pieces, like "Sorry. Skip it. I don't know." Every piece has to be a refusal or polite noise."""
    parts = [part.strip() for part in re.split(r"[.!?,;\u2026]+", text) if part.strip()]
    kinds = ["skip" if _SKIP.match(part) else "dont_know" if _DONT_KNOW.match(part) else None for part in parts if not _POLITE_NOISE.match(part)]
    if not kinds or None in kinds:
        return None
    return "skip" if "skip" in kinds else "dont_know"


# Interviews are English only (I1). Speech recognition sometimes returns another language for accented English.
# Only words that are not English count, so a real answer is never rejected for a stray loanword.
_FOREIGN = frozenset(
    "und der das ist nicht zu mit ein eine ich wir auf für von dem zum zur ja nein aber auch bitte geht "
    "los las una que por para pero muy les une est pas pour dans nous vous des não uma com eu "
    "ami amar tumi apni ache achhe nei kore hobe keno ekta jonno shob onek".split())
_ENGLISH = frozenset(
    "the a an and or of to in is are was were it that this i you we they my for with on at by as be have has had not but if "
    "then so can will would do does did from what how when which".split())


def not_english(text: str) -> bool:
    """True when a reply is another language or script, or too mixed to be understood as an English answer."""
    letters = [c for c in text if c.isalpha()]
    if len(letters) >= 6 and sum(ord(c) > 0x024F for c in letters) / len(letters) > 0.3:
        return True
    words = re.findall(r"[^\W\d_]+", text.lower())
    foreign = sum(w in _FOREIGN for w in words)
    english = sum(w in _ENGLISH for w in words)
    return len(words) >= 3 and foreign >= 2 and english <= 1


def classify_reply(text: str) -> str:
    """Classify what the candidate wrote (never how they sound; I2). Only 'answer' goes on to an LLM.

    Returns one of: crisis, distress, stop, skip, dont_know, identity, repeat, clarify, thinking, filler, meta, unclear, answer.
    Length caps keep a real answer that happens to contain one of these phrases from being misread.
    """
    normal = " ".join(text.translate(_TYPOGRAPHIC).split())
    core = normal.rstrip(" .!?,…")
    words = len(core.split())
    if _CRISIS.search(normal):
        return "crisis"
    if words <= 25 and _DISTRESS.search(normal):
        return "distress"
    if words <= 14 and _EXIT.search(core):
        return "stop"
    if _ABUSE.match(core):
        return "stop"
    if _MANIPULATION.search(core):
        return "meta"
    if _SKIP.match(core):
        return "skip"
    if _DONT_KNOW.match(core):
        return "dont_know"
    if words <= 10 and (declined := _declined_in_parts(normal)):
        return declined
    if words <= 16 and _IDENTITY.search(core):
        return "identity"
    if words <= 16 and _REPEAT.search(core):
        return "repeat"
    if (words <= 20 and _CLARIFY.search(core)) or (words <= 12 and _DID_NOT_UNDERSTAND.search(core)):
        return "clarify"
    if _THINKING.match(core):
        return "thinking"
    if _FILLER.match(core):
        return "filler"
    if words <= 25 and _META.search(normal):
        return "meta"
    if not_english(normal):
        return "unclear"
    return "answer"


def _tokens(text: str) -> set[str]:
    return {t for t in re.findall(r"[a-z0-9]+", text.lower()) if t not in _STOP and len(t) > 2}


def leaks_signal(follow_up: str, signal_texts: list[str], threshold: float = 0.6) -> bool:
    """True if the follow-up restates an expected signal (i.e. gives the answer away)."""
    fu = _tokens(follow_up)
    for sig in signal_texts:
        st = _tokens(sig)
        if st and len(fu & st) / len(st) >= threshold:
            return True
    return False


def followups_allowed(elapsed_s: float, budget_s: float | None) -> bool:
    """Stop opening new threads near the end of the session."""
    return budget_s is None or elapsed_s < budget_s * FOLLOWUP_CUTOFF_FRACTION


def time_is_up(elapsed_s: float, budget_s: float | None) -> bool:
    return budget_s is not None and elapsed_s >= budget_s


def strip_examples(signal: str) -> str:
    """Drop worked examples and enumerations from a signal, so the interviewer has nothing concrete to repeat. Keeps O(1)-style notation."""
    return re.sub(r"\s*\((?=[^)]*(?:e\.g\.|,|;|:))[^)]*\)", "", signal).strip()


def introduces_signal_terms(follow_up: str, signal_texts: list[str], known_text: str, min_new: int = 2) -> bool:
    """True if a follow-up brings in words from one signal that nothing the candidate, the question or a vetted hint has used."""
    new_words = _tokens(follow_up) - _tokens(known_text) - _GENERIC_PROBE_WORDS
    return any(len(new_words & _tokens(signal)) >= min_new for signal in signal_texts)
