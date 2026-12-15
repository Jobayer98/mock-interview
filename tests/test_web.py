import base64
import http.client
import json
import threading
from uuid import uuid4

import pytest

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
    data["consent"] = True
    start = app.dispatch("/start", data)
    assert app.dispatch("/start", data) == start
    for i in range(1, 9):
        app = LocalApp(tmp_path, Fake(), Fake())
        assert app.dispatch("/current", data)["seq"] == i-1
        result = app.dispatch("/answer", dict(data, seq=i, text="A sample response to the question."))
    assert result["finished"]
    card = app.dispatch("/report", data)
    assert card["scored"] == 6 and card["overall"] == 2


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
                with_connection.request(method, route, "{}", {"Origin": origin, "Content-Type": "application/json"})
                response = with_connection.getresponse()
                assert response.status == status and response.getheader("Cache-Control") == "no-store"
                response.read()
                with_connection.close()
        finally:
            server.shutdown()
            thread.join()


if __name__ == "__main__":
    import tempfile
    from pathlib import Path

    with tempfile.TemporaryDirectory() as tmp, make_server(LocalApp(Path(tmp), Fake(), Fake()), 0) as local:
        print(local.server_port, flush=True)
        local.serve_forever()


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
