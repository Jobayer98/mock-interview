"""Exercise the CLI boundary without starting any processes."""
import json
import subprocess
import tempfile
import traceback
from pathlib import Path

import pytest

from mockinterview import cli
from mockinterview.bank.loader import load_questions
from mockinterview.interview.engine import Finished, InterviewEngine
from mockinterview.llm.base import LLMError, MeteredLLM
from mockinterview.llm.claude_cli import ClaudeCliLLM

PRIVATE = "private-provider-diagnostic"


@pytest.fixture
def provider(monkeypatch, tmp_path):
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    calls = []

    def install(response, returncode=0):
        def run(args, **kwargs):
            cwd = Path(kwargs["cwd"])
            assert cwd.parent == tmp_path and not list(cwd.iterdir())
            calls.append((args, kwargs))
            (cwd / "scratch.txt").write_text(PRIVATE)
            if isinstance(response, Exception):
                raise response
            output = response if isinstance(response, str) else json.dumps(response)
            return subprocess.CompletedProcess(args, returncode, stdout=output, stderr=PRIVATE)

        monkeypatch.setattr(subprocess, "run", run)
        return MeteredLLM(ClaudeCliLLM(model="default", timeout_s=3)), calls

    return install


def test_isolated_calls_preserve_cli_options_and_metering(provider, tmp_path):
    llm, calls = provider({"result": "ok", "modelUsage": {"actual": {}}, "total_cost_usd": 0.02})
    for _ in range(2):
        result = llm.complete(system="instructions", prompt="answer", model="override")
        assert (result.text, result.model, result.cost_usd) == ("ok", "actual", 0.02)
    assert calls[0][1]["cwd"] != calls[1][1]["cwd"]
    args, kwargs = calls[0]
    assert args[-2:] == ["--model", "override"]
    assert args[args.index("--tools") + 1] == args[args.index("--setting-sources") + 1] == ""
    assert {"--no-session-persistence", "--strict-mcp-config", "--disable-slash-commands"} <= set(args)
    assert kwargs["input"] == "answer" and kwargs["timeout"] == 3
    assert not list(tmp_path.iterdir())


def test_missing_executable_during_resume_analysis_exits_cleanly(provider, tmp_path, capsys):
    _, calls = provider(FileNotFoundError(PRIVATE))
    resume = tmp_path / "resume.txt"
    resume.write_text("I built a Python application and tested the service with a range of sample inputs. " * 4)
    assert cli.main(["--resume", str(resume), "--no-save"]) == 2
    output = capsys.readouterr()
    assert len(calls) == 2 and "retry" in output.err
    assert PRIVATE not in output.out + output.err


@pytest.mark.parametrize("response,code", [
    (FileNotFoundError(PRIVATE), 0),
    (PermissionError(PRIVATE), 0),
    (subprocess.TimeoutExpired(PRIVATE, 3, output=PRIVATE), 0),
    (UnicodeDecodeError("utf8", b"\xff", 0, 1, PRIVATE), 0),
    (PRIVATE, 2),
    (PRIVATE, 0),
    ({"is_error": True, "result": PRIVATE}, 0),
    ({"is_error": "false", "result": PRIVATE}, 0),
    ([], 0),
    ({}, 0),
    ({"result": " "}, 0),
    ({"result": [PRIVATE]}, 0),
    ({"result": "ok", "modelUsage": [PRIVATE]}, 0),
    ({"result": "ok", "total_cost_usd": PRIVATE}, 0),
    ({"result": "ok", "total_cost_usd": True}, 0),
    ({"result": "ok", "total_cost_usd": -1}, 0),
    ({"result": "ok", "total_cost_usd": float("nan")}, 0),
])
def test_failed_call_is_safe_metered_and_cleaned(provider, tmp_path, response, code):
    llm, _ = provider(response, code)
    with pytest.raises(LLMError) as caught:
        llm.complete(system="instructions", prompt="answer")
    assert PRIVATE not in "".join(traceback.format_exception(caught.value))
    assert len(llm.log) == 1 and llm.log[0]["error"] and PRIVATE not in json.dumps(llm.log)
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("response", [
    FileNotFoundError(PRIVATE),
    {"result": PRIVATE},
    {"result": json.dumps({"score": PRIVATE})},
    {"result": json.dumps({"score": 3, "confidence": PRIVATE})},
])
def test_interview_survives_provider_failure_without_saving_diagnostics(provider, response):
    llm, calls = provider(response)
    engine = InterviewEngine.new(llm, load_questions()[:1], warmup=False, ask_candidate_questions=False)
    list(engine.start())
    finished = list(engine.step("I would test the edge cases first."))[-1]
    assert isinstance(finished, Finished)
    record = finished.session["questions"][0]
    assert record["turn_errors"] == 1 and record["evaluation"] is None
    assert "failed" in record["error"] and len(calls) == 3
    assert PRIVATE not in json.dumps(finished.session)
