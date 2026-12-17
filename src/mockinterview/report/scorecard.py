"""Deterministic scorecard from a finished session dict. LLM-written coaching comes later (docs/03 section 5)."""
from __future__ import annotations

import math
import re
from statistics import mean

from mockinterview.evaluate.evaluator import answer_revision, quote_in_answer
from mockinterview.interview.policy import strip_examples

DISCLAIMER = "Practice feedback only. This is not a hiring assessment or a prediction of interview outcomes."
LEVEL_LABEL = {1: "Needs work", 2: "Developing", 3: "Solid", 4: "Strong"}
WEAK_SCORE = 2
INJECTION_NOTE = "This answer contained text aimed at the grader. It was ignored."


def second_person(text: str) -> str:
    """Coaching is addressed to the candidate. Only unambiguous phrases are rewritten: a bare "they" may mean a hash map or a team."""
    text = re.sub(r"\bthe candidate's\b", "your", text, flags=re.IGNORECASE)
    text = re.sub(r"\bthe candidate\b", "you", text, flags=re.IGNORECASE)
    return re.sub(r"\btheir own\b", "your own", text, flags=re.IGNORECASE)


def level_band(value: float) -> str:
    """A level name or a range of two, because a two-decimal average would claim more precision than the grader has."""
    low, high = LEVEL_LABEL[math.floor(value)], LEVEL_LABEL[math.ceil(value)]
    return low if low == high else f"{low} to {high}"


def _practice_next(ev: dict | None) -> str | None:
    """One concrete thing to practise for each weak answer."""
    if ev is None or ev["score"] > WEAK_SCORE:
        return None
    for gap in ev["gaps"]:
        if gap.get("what_a_stronger_answer_adds"):
            return second_person(gap["what_a_stronger_answer_adds"])
    missed = [strip_examples(s["text"]) for s in ev["signals"] if not s["hit"]]
    if missed:
        return f"Answer this again and make sure you cover: {missed[0]}."
    return "Answer this again out loud and include one concrete example."


def _checked_grade(q: dict) -> dict | None:
    ev = q.get("evaluation")
    if ev and ev.get("ungrounded_quotes") and not any(s["hit"] for s in ev["signals"]):
        return None
    if not ev or "phase" not in q:
        return ev
    if ev.get("answer_revision") != answer_revision(q["answers"]) or ev.get("rubric_version") != q["rubric_version"]:
        raise ValueError("Stale assessment")
    credited = [s for s in ev["signals"] if s["hit"]]
    for signal in credited:
        if not any(quote_in_answer(signal["quote"], a) for a in q["answers"]):
            raise ValueError("Missing candidate evidence")
    if not credited or ev["injection_attempt"] or q["skipped"]:
        return None
    if not 1 <= ev["score"] <= min(4, len(credited) + 1):
        raise ValueError("Unsupported rubric level")
    return ev


def _roadmap(items: list[dict]) -> list[dict]:
    drills = []
    for item in sorted(items, key=lambda i: (i["score"] is None, i["score"] or 0)):
        if item["score"] is None and not item["missed"]:
            continue
        if item["score"] == 4:
            continue
        topic = item["topic"].replace("_", " ")
        priority = len(drills) + 1
        gap = item["missed"][0] if item["missed"] else item["rationale"]
        drills.append({"priority": priority, "topic": topic, "question_id": item["question_id"],
                       "days": f"{priority * 2 - 1}–{priority * 2}", "criterion": gap,
                       "exercise": f"Write a worked example for {topic}. Explain it aloud, then answer the original question again without notes.",
                       "project": ("Build a minimal example and test one edge case." if item["type"] == "technical"
                                   else "Write a short decision record with the context, your action and its result."),
                       "resource": "Use the question rubric and compare each criterion with a quote from your revised answer."})
        if len(drills) == 3:
            break
    return drills


def conversation(events: list[dict]) -> list[dict]:
    """The whole exchange in order, for the candidate to read back. Contact details were removed at intake (I4)."""
    turns = []
    for event in events:
        if event["type"] == "interviewer":
            turns.append({"speaker": "interviewer", "text": event["text"], "kind": event.get("kind")})
        elif event["type"] == "candidate" and event.get("reply_kind") != "crisis" and event["text"] != "[not stored]":
            turns.append({"speaker": "candidate", "text": event["text"], "kind": event.get("reply_kind")})
    return turns


def build_scorecard(session: dict) -> dict:
    items = []
    for q in session["questions"]:
        ev = _checked_grade(q)
        words = sum(len(a.split()) for a in q["answers"])
        item = {
            "answers": list(q["answers"]), "phase": q.get("phase"), "difficulty": q.get("difficulty"),
            "followup_questions": list(q["followups"]),
            "rubric_version": q.get("rubric_version"), "weight": q.get("phase_weight"),
            "criteria": [s["text"] for s in ev["signals"]] if ev else [],
            "rationale": (ev.get("review_reason") or q.get("rubric", {}).get(str(ev["score"]))) if ev else None,
            "question_id": q["question_id"], "type": q["type"], "topic": q["topic"], "question": q["question"],
            "skipped": q["skipped"], "error": q["error"], "answer_words": words, "followups": len(q["followups"]),
            "score": ev["score"] if ev else None, "confidence": ev["confidence"] if ev else None,
            "signals_hit": sum(s["hit"] for s in ev["signals"]) if ev else 0,
            "signals_total": len(ev["signals"]) if ev else 0,
            "strengths": [second_person(s) for s in ev["strengths"]] if ev else [],
            "missed": [s["text"] for s in ev["signals"] if not s["hit"]] if ev else [],
            "gaps": ev["gaps"] if ev else [],
            "evidence": [{"signal": s["text"], "quote": s["quote"]} for s in ev["signals"] if s["hit"]] if ev else [],
            "practice_next": _practice_next(ev), "injection_attempt": bool((q.get("evaluation") or {}).get("injection_attempt")),
        }
        if ev is None and q.get("evaluation") and not item["injection_attempt"] and not q["skipped"]:
            # A failed evidence check cannot earn points. The bank criteria still support practice.
            criteria = [s["text"] for s in q["evaluation"]["signals"]]
            item.update(criteria=criteria, missed=criteria, signals_total=len(criteria),
                        rationale="No verified positive evidence. Review the criteria and try another example.")
            if criteria:
                item["practice_next"] = "Answer again with a concrete example covering " + strip_examples(criteria[0])
        items.append(item)
    scored = [i for i in items if i["score"] is not None]
    by_type = {t: round(mean(i["score"] for i in scored if i["type"] == t), 2)
               for t in {i["type"] for i in scored}}
    ordered = sorted(scored, key=lambda i: i["score"])
    plan = session.get("plan", [])
    overall = round(mean(i["score"] for i in scored), 2) if scored else None
    if plan:
        planned = {p["question_id"]: p for p in plan}
        if len(planned) != len(plan) or not math.isclose(sum(p["weight"] for p in plan), 1):
            raise ValueError("Invalid assessment weights")
        if len({i["question_id"] for i in items}) != len(items):
            raise ValueError("Duplicate assessment")
        for item in items:
            p = planned[item["question_id"]]
            if p["weight"] <= 0 or p["weight"] != item["weight"] or p["phase"] != item["phase"]:
                raise ValueError("Assessment plan mismatch")
        overall = round(sum(i["score"] * i["weight"] for i in scored), 2) if len(scored) == len(plan) else None
    roadmap = _roadmap(items)
    highlights = [i["topic"] for i in reversed(ordered) if i["score"] >= 3][:3]
    return {
        "summary": {"strongest": highlights, "priorities": [d["topic"] for d in roadmap],
                    "next": "Practise the first drill and repeat the same difficulty." if roadmap else
                            "Collect more evidence on the missing topics." if overall is None else
                            "Try a new example with a tighter constraint."},
        "roadmap": roadmap,
        "overall": overall, "planned": len(plan) or len(items),
        "role": session.get("role"),
        "by_phase": {phase: (round(mean(group), 2) if None not in group else None)
                     for phase in dict.fromkeys(i["phase"] for i in items if i["phase"])
                     for group in [[i["score"] for i in items if i["phase"] == phase]]},
        "by_type": by_type, "questions": items, "focus_next": [i["topic"] for i in ordered[:2] if i["score"] <= WEAK_SCORE],
        "conversation": conversation(session.get("events", [])),
        "skipped": sum(i["skipped"] for i in items), "ended_early": session["ended_early"],
        "unscored": (len(plan) or len(items)) - len(scored), "scored": len(scored), "disclaimer": DISCLAIMER,
    }


def render_scorecard(sc: dict) -> str:
    out = ["", "=" * 64, " INTERVIEW FEEDBACK", "=" * 64]
    if sc["overall"] is None:
        out.append("Partial assessment. More evidence is needed for an overall level." if sc["scored"] else "No answers were scored this session.")
    else:
        plural = "answer" if sc["scored"] == 1 else "answers"
        out.append(f"Overall level: {level_band(sc['overall'])} ({sc['scored']} {plural} scored)   "
                   + "   ".join(f"{t}: {level_band(v)}" for t, v in sorted(sc["by_type"].items())))
    if sc["ended_early"]:
        out.append("(Session ended early; only answered questions are scored.)")
    for n, i in enumerate(sc["questions"], 1):
        label = "skipped" if i["skipped"] else ("not scored" if i["score"] is None else f"{i['score']}/4 {LEVEL_LABEL[i['score']]}")
        out += ["", f"{n}. {i['question']}", f"   Result: {label}" + (f"  (confidence: {i['confidence']})" if i["confidence"] else "")]
        for s in i["strengths"]:
            out.append(f"   + {s}")
        for e in i["evidence"][:2]:
            out.append(f'     evidence: "{e["quote"]}"')
        for g in i["gaps"][:3]:
            out.append(f"   - To strengthen: {second_person(g.get('what_a_stronger_answer_adds', ''))}")
        if i["practice_next"]:
            out.append(f"   > Practice this next: {i['practice_next']}")
        if i["injection_attempt"]:
            out.append(f"   ! {INJECTION_NOTE}")
        if i["error"]:
            out.append("   ! Could not score this answer (technical error).")
    if sc["focus_next"]:
        out += ["", "Focus next session: " + ", ".join(sc["focus_next"])]
    for drill in sc.get("roadmap", []):
        out.append(f"Days {drill['days']} · {drill['topic']} — {drill['exercise']}")
    out += ["", sc["disclaimer"], ""]
    return "\n".join(out)
