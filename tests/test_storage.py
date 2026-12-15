import json
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import pytest

from mockinterview import storage
from mockinterview.interview.engine import SessionState


def completed(reason=None):
    return dict(session_id=uuid4().hex, questions=[], ended_reason=reason, ended_early=bool(reason))


def test_id_survives_checkpoint():
    state = SessionState([])
    assert SessionState.from_dict(state.to_dict()).session_id == state.session_id


def test_simultaneous_completion(tmp_path):
    results = [completed() for _ in range(12)]
    with ThreadPoolExecutor(4) as pool:
        paths = list(pool.map(lambda result: storage.save_completion(result, tmp_path), results))
    assert len(set(paths)) == len(results)
    for path, result in zip(paths, results):
        assert json.loads(path.read_text())["session"] == result


def test_failed_report_is_recoverable_and_idempotent(tmp_path, monkeypatch):
    result = completed()
    path = storage.save_completion(result, tmp_path)
    with monkeypatch.context() as m:
        m.setattr(storage, "build_scorecard", lambda _: 1 / 0)
        with pytest.raises(ZeroDivisionError):
            storage.generate_report(path)
    assert json.loads(path.read_text())["report_status"] == "pending"
    card = storage.generate_report(path)
    ready = path.read_bytes()
    monkeypatch.setattr(storage, "build_scorecard", lambda _: pytest.fail("unnecessary rebuild"))
    assert storage.save_completion(result, tmp_path) == path
    assert storage.generate_report(path) == card
    assert path.read_bytes() == ready


def test_failed_replace_leaves_completion(tmp_path, monkeypatch):
    path = storage.save_completion(completed(), tmp_path)
    saved = path.read_bytes()
    def fail(*args):
        raise OSError("interrupted")
    monkeypatch.setattr(storage.os, "replace", fail)
    with pytest.raises(OSError):
        storage.generate_report(path)
    assert path.read_bytes() == saved and list(tmp_path.iterdir()) == [path]


def test_suppress_crisis_and_reject_conflict(tmp_path):
    result = completed("crisis")
    path = storage.save_completion(result, tmp_path)
    assert storage.generate_report(path) is None
    assert "scorecard" not in json.loads(path.read_text())
    with pytest.raises(ValueError):
        storage.save_completion(dict(result, ended_reason=None), tmp_path)
    with pytest.raises(ValueError):
        storage.save_completion(dict(result, session_id="../bad"), tmp_path)
