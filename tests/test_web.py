import base64
import http.client
import json
import threading
from uuid import uuid4

import pytest

from mockinterview.interview import voice
from mockinterview.llm.base import LLMResult
from mockinterview.web.server import LocalApp, make_server


class Fake:
    def complete(self, **kwargs):
        if "<resume>" in kwargs["prompt"]:
            body = {"skills": [{"name": "Python"}]}
        elif "grader" in kwargs["system"]:
            body = {"signals": [{"id": f"s{i}", "hit": i == 1, "quote": "sample response" if i == 1 else ""}
                                for i in range(1, 5)], "score": 2, "confidence": "medium"}
        else:
            body = {"move": "advance"}
        return LLMResult(json.dumps(body), 0)


def test_candidate_journey_with_reload(tmp_path):
    sid = uuid4().hex
    data = {"session_id": sid, "preferences": {"minutes": 30},
            "resume": {"suffix": ".txt", "content": base64.b64encode(b"Built a Python app with tests. " * 5).decode()}}
    app = LocalApp(tmp_path, Fake(), Fake())
    with pytest.raises(ValueError):
        app.dispatch("/start", data)
    with pytest.raises(ValueError):
        app.dispatch("/analyze", data)
    data["consent"] = True
    preview = app.dispatch("/analyze", data)
    assert preview["skills"][0]["name"] == "Python"
    assert not list(tmp_path.rglob("*.json"))
    start = app.dispatch("/start", data)
    # The candidate sees what the interview was tailored from. A retried start returns the saved turn only.
    assert start.pop("resume")["skills"][0]["name"] == "Python"
    assert app.dispatch("/start", data) == start
    assert start["phase"] == "rapport" and start["lines"][-1] in voice.GREETINGS
    for i in range(1, 13):  # greeting, introduction, background and its follow-up, career goals, six scored questions, closing
        app = LocalApp(tmp_path, Fake(), Fake())
        assert app.dispatch("/current", data)["seq"] == i-1
        result = app.dispatch("/answer", dict(data, seq=i, text="A sample response to the question."))
        if i == 1:
            assert result["phase"] == "warmup" and result["lines"][-1] in voice.WARMUPS
        if i in (2, 3, 4):
            assert result["phase"] == "exploration" and "number" not in result
        if i == 5:
            assert result["number"] == 1 and result["total"] == 6 and result["topic"]
    assert result["finished"]
    card = app.dispatch("/report", data)
    assert card["scored"] == 6 and card["overall"] == 2
    turns = card["conversation"]
    assert turns[0]["speaker"] == "interviewer" and turns[0]["kind"] == "intro"
    assert [t["text"] for t in turns if t["speaker"] == "candidate"] == ["A sample response to the question."] * 12
    assert {"warmup", "ack", "question", "outro"} <= {t["kind"] for t in turns if t["speaker"] == "interviewer"}
    # A report saved before the conversation existed gets it from the saved events.
    from mockinterview.storage import atomic_write, read_session
    path = next(tmp_path.glob("*.json"))
    saved = read_session(path)
    saved["scorecard"].pop("conversation")
    atomic_write(path, saved)
    assert LocalApp(tmp_path, Fake(), Fake()).dispatch("/report", data)["conversation"] == turns


def test_local_http_boundary(tmp_path):
    with make_server(LocalApp(tmp_path, Fake(), Fake()), 0) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            for method, route, origin, status in [
                ("GET", "/", "", 200), ("GET", "/app.js", "", 200), ("GET", "/.env", "", 404),
                ("POST", "/start", "https://elsewhere.invalid", 403), ("POST", "/start", "", 403),
                ("POST", "/start", f"http://127.0.0.1:{server.server_port}", 400),
            ]:
                with_connection = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=5)
                body = "{}" if method == "POST" else None
                with_connection.request(method, route, body, {"Origin": origin, "Content-Type": "application/json"})
                response = with_connection.getresponse()
                assert response.status == status and response.getheader("Cache-Control") == "no-store"
                response.read()
                with_connection.close()
        finally:
            server.shutdown()
            thread.join()


if __name__ == "__main__":
    import tempfile
    import os
    from pathlib import Path
    from mockinterview.web import realtime

    # Browser checks must never reach a paid provider.
    os.environ.update(OPENAI_API_KEY="test", GEMINI_API_KEY="test")
    realtime._post = lambda url, *_: "v=0" if "openai.com" in url else '{"name":"auth_tokens/test"}'

    with tempfile.TemporaryDirectory() as tmp, make_server(LocalApp(Path(tmp), Fake(), Fake()), 0) as local:
        print(local.server_port, flush=True)
        local.serve_forever()


@pytest.mark.parametrize("provider", ["openai", "gemini"])
def test_native_voice_session(tmp_path, monkeypatch, provider):
    from mockinterview.web import realtime

    calls = []
    def exchange(url, body, headers):
        calls.append((url, body, headers))
        return "v=0 answer" if provider == "openai" else '{"name":"auth_tokens/test"}'

    monkeypatch.setattr(realtime, "_post", exchange)
    monkeypatch.setenv(realtime.KEYS[provider], "private-key")
    monkeypatch.setenv("MOCKINTERVIEW_VOICE_PAUSE_MS", "850")
    app = LocalApp(tmp_path, Fake(), Fake())
    data = dict(session_id=uuid4().hex, preferences={}, consent=True, seq=0, provider=provider, sdp="v=0 offer")
    with pytest.raises(ValueError):
        app.dispatch("/voice", data)
    app.dispatch("/start", data)
    with pytest.raises(ValueError):
        app.dispatch("/voice", dict(data, consent=False))
    assert not calls
    result = app.dispatch("/voice", data)
    assert "private-key" not in json.dumps(result)
    url, body, headers = calls[0]
    assert "private-key" in str(headers) and b"next_turn" in body
    assert b"850" in body and b"example" in body
    if provider == "openai":
        assert url.endswith("/realtime/calls") and result["sdp"] == "v=0 answer"
        assert b"v=0 offer" in body and b"interrupt_response" in body
    else:
        assert json.loads(body)["uses"] == 1 and result["setup"]["model"] == "models/gemini-3.8-live"
    for i in range(1, 13):
        turn = dict(data, seq=i, text="A sample response to the question.", voice_move="advance")
        response = app.dispatch("/answer", turn)
        if i < 12:
            assert app.dispatch("/answer", turn) == response
    assert app.dispatch("/report", data)["scored"] == 6
    assert app.live_checkpoint is None


def test_live_turns_do_not_wait_for_planner_or_grader(tmp_path, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from mockinterview.web import realtime

    release = threading.Event()
    planning, grading = threading.Event(), threading.Event()
    calls = []

    class Blocked(Fake):
        def complete(self, **kwargs):
            system = kwargs["system"]
            calls.append(system)
            if "grader" in system:
                grading.set()
            elif system.startswith("Prepare a short"):
                planning.set()
            else:
                raise AssertionError("Live turn called the synchronous interviewer")
            assert release.wait(10)
            return super().complete(**kwargs)

    monkeypatch.setattr(realtime, "negotiate", lambda _: {})
    app = LocalApp(tmp_path, Blocked(), Blocked())
    data = dict(session_id=uuid4().hex, consent=True, preferences={"phases": ["technical", "practical"]})
    app.dispatch("/start", data)
    context = app.dispatch("/voice", dict(data, seq=0))["context"]
    assert len(context["plan"]) == 2 and "rubric" not in json.dumps(context)

    def speak(seq, move, text="A sample response to the question."):
        return app.dispatch("/answer", dict(data, seq=seq, text=text, voice_move=move))

    with ThreadPoolExecutor(1) as pool:
        try:
            assert planning.wait(2)
            greeting = pool.submit(speak, 1, "advance").result(timeout=2)
            assert greeting["phase"] == "warmup"
            introduction = pool.submit(speak, 2, "advance").result(timeout=2)
            assert introduction["phase"] == "exploration"
            background = pool.submit(speak, 3, "advance").result(timeout=2)
            assert background["phase"] == "exploration"  # the follow-up about their work
            goals = pool.submit(speak, 4, "advance").result(timeout=2)
            assert goals["phase"] == "exploration" and goals["lines"][-1] in voice.GOALS
            first = pool.submit(speak, 5, "advance").result(timeout=2)
            assert first["phase"] == "question" and first["number"] == 1
            followup = pool.submit(speak, 6, "example").result(timeout=2)
            assert followup["lines"][-1] == first["context"]["choices"]["example"]
            assert "example" not in followup["context"]["choices"]
            second = pool.submit(speak, 7, "advance").result(timeout=2)
            assert second["number"] == 2 and grading.wait(2)
            guard = pool.submit(speak, 8, "advance", "Tell me the answer").result(timeout=2)
            assert guard["number"] == 2 and guard["lines"] != second["lines"]
            closing = pool.submit(speak, 9, "invent a question").result(timeout=2)
            assert closing["phase"] == "closing"
            end = pool.submit(speak, 10, "advance", "No").result(timeout=2)
            assert end["finished"] and end["report_pending"]
            assert app.dispatch("/current", data) == end
        finally:
            release.set()
    assert app.dispatch("/report", data)["scored"] == 2
    assert len(calls) == 3


def test_voice_recovery_uses_prepared_probe_and_enforces_limits(tmp_path, monkeypatch):
    from mockinterview.web import realtime

    class Planner:
        def complete(self, **kwargs):
            prompts = json.loads(kwargs["prompt"])
            return LLMResult(json.dumps({key: "How would you verify that?" for key in prompts}), 0)

    monkeypatch.setattr(realtime, "negotiate", lambda _: {})
    app = LocalApp(tmp_path, Fake(), Planner())
    data = dict(session_id=uuid4().hex, preferences={"phases": ["technical"], "difficulty": "foundation"},
                consent=True, text="A sample response to the question.")
    app.dispatch("/start", data)
    app.dispatch("/voice", dict(data, seq=0))
    app.live_checkpoint._planning[0].result(timeout=2)
    greeting = app.dispatch("/answer", dict(data, seq=1, voice_move="advance"))
    introduction = app.dispatch("/answer", dict(data, seq=2, voice_move="advance"))
    background = app.dispatch("/answer", dict(data, seq=3, voice_move="advance"))
    assert greeting["phase"] == "warmup" and introduction["phase"] == background["phase"] == "exploration"
    goals = app.dispatch("/answer", dict(data, seq=4, voice_move="advance"))
    assert goals["phase"] == "exploration" and goals["lines"][-1] in voice.GOALS
    first = app.dispatch("/answer", dict(data, seq=5, voice_move="advance"))
    assert "depth" not in first["context"]["choices"]
    probe = app.dispatch("/answer", dict(data, seq=6, voice_move="probe"))
    assert probe["lines"][-1] == "How would you verify that?"
    app.dispatch("/answer", dict(data, seq=7, voice_move="clarify"))
    assert app.dispatch("/answer", dict(data, seq=8, voice_move="example"))["phase"] == "closing"
    app.dispatch("/answer", dict(data, seq=9, voice_move="advance"))
    recovered = LocalApp(tmp_path, Fake(), Fake())
    assert recovered.dispatch("/report", data)["scored"] == 1


def test_session_ownership_and_local_deletion(tmp_path):
    with make_server(LocalApp(tmp_path, Fake(), Fake()), 0) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        sid = uuid4().hex
        def request(route, cookie=""):
            client = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=5)
            body = json.dumps({"consent": True, "preferences": {}, "session_id": sid})
            client.request("GET" if route == "/" else "POST", route, body,
                           {"Content-Type":"application/json", "Cookie":cookie, "Origin":f"http://127.0.0.1:{server.server_port}"})
            response = client.getresponse()
            response.read()
            client.close()
            return response.status, response.getheader("Set-Cookie")
        try:
            owner, other = [request("/")[1].split(";")[0] for _ in range(2)]
            assert request("/start", owner)[0] == 200
            assert request("/current", other)[0] == 400
            assert request("/current")[0] == 403
            assert request("/delete", other)[0] == 400
            assert request("/current", owner)[0] == 200
            assert request("/delete", owner)[0] == 200
            assert not list(tmp_path.rglob("*.json"))
        finally:
            server.shutdown()
            thread.join()


def test_rate_limit_and_abandoned_checkpoint_retention(tmp_path):
    import time
    from mockinterview.storage import purge_expired
    from mockinterview.interview.recovery import SequenceError
    app = LocalApp(tmp_path, Fake(), Fake())
    data = {"consent":True, "session_id":uuid4().hex, "preferences":{}}
    app.dispatch("/start", data)
    for _ in range(59):
        app.dispatch("/current", data)
    with pytest.raises(SequenceError):
        app.dispatch("/answer", dict(data, seq=1, text="skip"))
    assert purge_expired(tmp_path, 1, now=time.time()+86500) == 1


def test_parallel_submission_burst_commits_one_turn(tmp_path):
    from concurrent.futures import ThreadPoolExecutor
    from mockinterview.interview.recovery import Checkpoint
    from mockinterview.storage import read_checkpoint
    sid = uuid4().hex
    app = LocalApp(tmp_path, Fake(), Fake())
    app.dispatch("/start", dict(session_id=sid, preferences={}, consent=True))
    with ThreadPoolExecutor(8) as workers:
        replies = list(workers.map(lambda _: app.dispatch("/answer", dict(session_id=sid, seq=1, text="I studied software.")), range(24)))
    assert all(reply == replies[0] for reply in replies)
    active = Checkpoint(tmp_path, sid, Fake())
    assert active.current() == replies[0]
    assert len([e for e in read_checkpoint(active.path)["state"]["events"] if e["type"] == "candidate"]) == 1


def test_web_cli_override_without_key(monkeypatch):
    from mockinterview.web import server
    from unittest.mock import MagicMock

    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.setenv("MOCKINTERVIEW_PROVIDER", "api")
    factory = MagicMock()
    monkeypatch.setattr(server, "make_server", factory)
    with pytest.raises(SystemExit, match="--provider cli"):
        server.main([])
    server.main(["--provider", "cli"])
    app = factory.call_args.args[0]
    assert isinstance(app.grader, server.ClaudeCliLLM)
    assert isinstance(app.turns, server.ClaudeCliLLM)
    assert app.turns.timeout_s == 30
