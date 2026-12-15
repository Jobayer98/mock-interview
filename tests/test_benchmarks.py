import importlib.util
import json
from pathlib import Path

import pytest

from mockinterview.llm.base import LLMError, LLMResult


def script(name):
    path = Path(__file__).parents[1] / "evals" / f"{name}.py"
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_benchmark_isolates_failed_calls_and_never_overwrites_results(monkeypatch, tmp_path):
    run = script("run_eval")
    calls = []
    class Model:
        def __init__(self, model, max_budget_usd):
            calls.append(max_budget_usd)

        def complete(self, **kwargs):
            if len(calls) == 1:
                calls.append("failed")
                raise LLMError("test failure")
            signals = [{"id": f"s{i}", "hit": False, "quote": ""} for i in range(1, 5)]
            return LLMResult(json.dumps({"signals":signals, "score":1}), 0, model="fake")
    monkeypatch.setattr(run, "ClaudeCliLLM", Model)
    path = tmp_path / "baseline.json"
    retry = tmp_path / "retry.json"
    args = ["run_eval.py", "--workers", "1", "--model", "fake", "--budget", "1"]
    monkeypatch.setattr("sys.argv", [*args, "--limit", "1", "--runs", "3", "--out", str(path)])
    assert run.main() == 1
    baseline = json.loads(path.read_text())
    assert calls[0] == 1/3 and baseline["errors"] == 1 and baseline["complete_items"] == 0
    assert baseline["consistency"] is None
    with pytest.raises(SystemExit):
        run.main()
    monkeypatch.setattr("sys.argv", [*args, "--retry-errors", str(path), "--out", str(retry)])
    assert run.main() == 0
    assert calls[-1] == 1 and len(json.loads(retry.read_text())["results"]) == 1


def test_substantive_latency_and_technical_term_counts():
    summarize = script("voice_metrics").summarize
    row = {"session_id":"a", "first_audio_s":0.2, "substantive_audio_s":3.2, "reference_terms":["SQL","idempotent"],
           "recognized":"SQL independent", "session_cost_usd":0.6}
    summary = summarize([row, row])
    assert summary["sessions"] == 1 and summary["term_recall"] == 0.5
    assert summary["cost_target_met"] and not summary["latency_target_met"]
    assert "recognized" not in summary
