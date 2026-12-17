"""Evidence checks for candidate attributions shared by spoken and written probes."""
from __future__ import annotations

import re

# Reverse lookup keeps action checks independent of the wording of a probe.
_ACTIONS = {
    "deploy": ("deployed", "deploying", "deployment"),
    "launch": ("launched", "launching", "launch"),
    "scale": ("scaled", "scaling", "scaling"),
    "lead": ("led", "leading", "leadership"),
    "manage": ("managed", "managing", "management"),
    "build": ("built", "building", "build"),
    "ship": ("shipped", "shipping", "release"),
    "own": ("owned", "owning", "ownership"),
    "implement": ("implemented", "implementing", "implementation"),
    "migrate": ("migrated", "migrating", "migration"),
    "choose": ("chose", "choosing", "choice"),
    "design": ("designed", "designing", "design"),
    "use": ("used", "using", "use"),
    "work": ("worked", "working", "work"),
    "reduce": ("reduced", "reducing", "reduction"),
    "improve": ("improved", "improving", "improvement"),
    "run": ("ran", "running", "operation"),
    "optimize": ("optimized", "optimizing", "optimization"),
    "maintain": ("maintained", "maintaining", "maintenance"),
    "release": ("released", "releasing", "rollout"),
    "hire": ("hired", "hiring", "hiring"),
}
_PAST = {past: verb for verb, (past, _, _) in _ACTIONS.items()}
_GERUNDS = {form: verb for verb, (_, form, _) in _ACTIONS.items()}
_NOUNS = {noun: verb for verb, (_, _, noun) in _ACTIONS.items()}
_NEUTRAL = set("learn find think decide approach feel know mean notice do handle consider respond say take get".split())
_PAST_QUESTION = re.compile(r"\bdid you (?:personally |actually )?(\w+)\b")
_ATTRIBUTION = re.compile(r"\byou (?:personally |also |have )?(\w+)\b")
_ACTIVITY = re.compile(r"\b(?:from|after|before|during|when|while|by|of|about|on|with|in) (\w+ing)\b")
_HYPOTHETICAL = re.compile(r"\b(?:what if|suppose|imagine|if you had|would|could you design)\b", re.I)
_NUMBER = re.compile(r"\b\d+(?:[.,]\d+)*%?|\b(?:two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|hundred|thousand|million)\b", re.I)


def _first_person(action: str, answer: str, subject: str) -> bool:
    stem = action.removesuffix("e")
    past, gerund, _ = _ACTIONS.get(action, (stem + "ed", stem + "ing", ""))
    pattern = rf"\bi (?:personally |also |have )?(?:{action}|{past}|was {gerund}|am {gerund})\b"
    # A later correction supersedes a previous attribution. Split coordinated
    # actions so a verb for one project cannot inherit another project's noun.
    answer = re.split(r"\b(?:actually|correction|i meant|i misspoke|let me correct)\b", answer)[-1]
    for sentence in re.split(r"[.!?;\n]|\b(?:but|instead|however)\b", answer):
        if re.search(r"\b(?:if|never|not|didn't|would|could|might|wish)\b", sentence):
            continue
        for n, clause in enumerate(re.split(r"\band\b", sentence)):
            if n and re.match(r"^\s*i\b", sentence):
                clause = "i " + clause.strip()
            match = re.search(pattern, clause)
            if match and (not subject or re.search(rf"\b{re.escape(subject)}\b", clause[match.end():])):
                return True
    return False


def unsupported_claim(text: str, answer: str) -> bool:
    """Keep new constraints hypothetical and require evidence for asserted experience."""
    text, answer = text.casefold(), answer.casefold().replace("’", "'")
    # A clearly new scenario can name a prospective action.
    scenario = text.startswith(("what if ", "suppose ", "imagine "))
    actions = []
    for match in _PAST_QUESTION.finditer(text):
        verb = match[1]
        if verb not in _NEUTRAL:
            actions.append((verb, match.end()))
    actions.extend((_PAST[m[1]], m.end()) for m in _ATTRIBUTION.finditer(text) if m[1] in _PAST)
    if not scenario:
        actions.extend((_GERUNDS[m[1]], m.end()) for m in _ACTIVITY.finditer(text) if m[1] in _GERUNDS)
    for verb, end in actions:
        obj = re.match(r" (?:the|a|an|your) ([\w-]+)\b", text[end:])
        subject = obj[1] if obj and obj[1] not in {"same", "first", "new", "original"} else ""
        if not _first_person(verb, answer, subject):
            return True
    for phrase in re.findall(r"\byour ((?:[\w%-]+ ){0,3}[\w%-]+)", text):
        for word in phrase.split():
            if word in {"employer", "company", "promotion", "team", "customers", "staff"}:
                if not re.search(rf"\b{word}\b", answer):
                    return True
            if word in _NOUNS and word not in {"work", "choice", "use"}:
                if not _first_person(_NOUNS[word], answer, "") and f"my {word}" not in answer:
                    return True
    if not _HYPOTHETICAL.search(text) and re.search(r"\b(?:in|to|into) production\b", text) and "production" not in answer:
        return True
    return False


def unsupported_details(text: str, answer: str, known: str) -> bool:
    from mockinterview.resume.questions import unknown_proper_nouns

    # "How would you ..." can still contain a claim about the candidate's past.
    attributed = re.search(r"\b(?:your|you (?:said|mentioned|previously|had|have|were|are))\b", text, re.I)
    past = any(m[1] in _PAST for m in _ATTRIBUTION.finditer(text.casefold()))
    if _HYPOTHETICAL.search(text) and not (attributed or past):
        return False
    source = answer if attributed or past else known
    return bool(unknown_proper_nouns(text, source) or
                set(_NUMBER.findall(text.casefold())) - set(_NUMBER.findall(source.casefold())))
