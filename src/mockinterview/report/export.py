"""Self-contained, printable report exports for local use."""
import json
from html import escape
from pathlib import Path


def printable(card: dict) -> str:
    out = ['<!doctype html><html lang="en"><meta charset="utf-8"><title>Interview feedback</title>',
           '<style>body{font:16px/1.5 system-ui;color:#183833;max-width:46rem;margin:3rem auto;padding:0 1rem;overflow-wrap:anywhere}'
           'article{border-top:1px solid #889;padding:1rem 0;break-inside:avoid}h1,h2{line-height:1.2}</style><body>']

    def line(tag, text):
        out.append(f"<{tag}>{escape(str(text))}</{tag}>")

    line("h1", "Interview feedback")
    line("p", card["disclaimer"])
    line("h2", f'Practice level {card["overall"]}/4' if card["overall"] else "Incomplete evidence")
    line("p", f'{card["scored"]} of {card["planned"]} planned questions scored')
    line("p", card["summary"]["next"])
    for item in card["questions"]:
        out.append("<article>")
        line("h2", item["question"])
        if item["score"]:
            line("p", f'{item["score"]}/4 · {item["confidence"]} confidence · {item["rubric_version"]}')
            line("p", item["rationale"] or "")
        else:
            line("p", "Skipped" if item["skipped"] else "Insufficient evidence")
        for answer in item["answers"]:
            line("blockquote", answer)
        for evidence in item["evidence"]:
            line("p", f'{evidence["signal"]} — “{evidence["quote"]}”')
        for note in item["strengths"]:
            line("p", note)
        for missed in item["missed"]:
            line("p", "To demonstrate · " + missed)
        out.append("</article>")
    line("h2", "Practice plan")
    for drill in card["roadmap"]:
        line("h3", f'Days {drill["days"]} · {drill["topic"]}')
        for field in ("criterion", "exercise", "project", "resource"):
            line("p", drill[field] or "")
    return "".join(out) + "</body></html>"


def export(card: dict, destination: Path):
    if destination.suffix.lower() not in (".html", ".json") or not card:
        raise ValueError("Select an HTML or JSON destination and a reportable session")
    content = printable(card) if destination.suffix.lower() == ".html" else json.dumps(card, indent=2)
    with destination.open("x", encoding="utf-8") as stream:
        stream.write(content)
