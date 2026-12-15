"""Summarize consented, manually timed voice samples. No network or transcript output."""
import argparse
import json
import math
from pathlib import Path
from statistics import median


def summarize(rows):
    if not rows:
        raise ValueError("No voice observations")
    delays, first, costs = [], [], {}
    hits = total = 0
    for row in rows:
        ack, delay = row["first_audio_s"], row["substantive_audio_s"]
        if not (0 <= ack <= delay and math.isfinite(delay)):
            raise ValueError("Invalid timing")
        delays.append(delay)
        first.append(ack)
        cost = row["session_cost_usd"]
        if not (0 <= cost and math.isfinite(cost)) or costs.setdefault(row["session_id"], cost) != cost:
            raise ValueError("Use one consistent full cost per session")
        terms = row["reference_terms"]
        total += len(terms)
        hits += sum(word.casefold() in row["recognized"].casefold().split() for word in terms)
    p95 = sorted(delays)[math.ceil(.95 * len(delays)) - 1]
    return {"sessions": len(costs), "turns": len(rows), "first_audio_p50_s": median(first),
            "substantive_p50_s": median(delays), "substantive_p95_s": p95,
            "term_recall": hits / total if total else None, "term_count": total,
            "latency_target_met": median(delays) <= 1 and p95 <= 2, "cost_target_met": max(costs.values()) <= 1}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("observations", type=Path)
    print(json.dumps(summarize(json.loads(parser.parse_args().observations.read_text(encoding="utf-8"))), indent=2))
