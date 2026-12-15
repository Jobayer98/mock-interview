import json

import pytest

from mockinterview.evaluate.evaluator import EvaluationError, answer_revision, evaluate_answer
from mockinterview.interview.planning import Preferences, build_plan
from mockinterview.llm.base import LLMResult
from mockinterview.report.scorecard import build_scorecard


def assessment():
    plan, questions = [], []
    for index, q in enumerate(build_plan(Preferences(phases=("technical", "communication")), seed=3)):
        answers = ["Here is my example using a small list. I measured the result."]
        signals = [{"id": f"s{i}", "text": text, "hit": i <= 1 + index,
                    "quote": ["", "my example", "the result"][i] if i <= 1 + index else ""}
                   for i, text in enumerate(q["expected_signals"], 1)]
        evaluation = dict(signals=signals, injection_attempt=False, score=2 + index, confidence="medium",
                          strengths=[], gaps=[], answer_revision=answer_revision(answers), rubric_version=q["rubric_version"])
        questions.append(dict(q, question_id=q["id"], skipped=False, error=None, answers=answers, followups=[],
                              evaluation=evaluation, rubric={str(k): v for k, v in q["rubric"].items()}))
        plan.append(dict(question_id=q["id"], weight=q["phase_weight"], phase=q["phase"]))
    return dict(questions=questions, plan=plan, ended_early=False, ended_reason=None, session_id="c"*32)


@pytest.mark.parametrize("changes", [{"id":"s3"}, {"id":[]}, {"hit":"false"}, {"quote":42}, {"id":"s9"}])
def test_invalid_signal_fails_closed(changes):
    q = assessment()["questions"][0]
    q["evaluation"]["signals"][0].update(changes)
    class Fake:
        def complete(self, **kwargs):
            return LLMResult(json.dumps(q["evaluation"]), 0)
    with pytest.raises(EvaluationError):
        evaluate_answer(Fake(), q, q["answers"][0])


def test_weighted_score_excludes_personal_traits_and_requires_complete_coverage():
    session = assessment()
    for metadata in (dict(accent="a", speed=100), dict(accent="b", speed=200)):
        card = build_scorecard(dict(session, **metadata))
        assert card["overall"] == round((25*2+10*3)/35, 2)
        assert card["by_phase"] == {"technical":2, "communication":3}
    session["questions"][0]["evaluation"]["signals"][0]["hit"] = False
    partial = build_scorecard(session)
    assert partial["overall"] is None
    assert partial["questions"][0]["score"] is None and partial["questions"][0]["practice_next"]
    session["questions"].pop(0)
    assert build_scorecard(session)["overall"] is None


def test_stale_evidence_is_rejected():
    session = assessment()
    session["questions"][0]["answers"][0] += " A correction."
    with pytest.raises(ValueError, match="Stale"):
        build_scorecard(session)


def test_review_history_rebuilds_and_rejects_stale_or_invented_evidence(tmp_path):
    from mockinterview.storage import save_completion, read_session, generate_report
    from mockinterview.report.review import correct, reviewed

    session = assessment()
    path = save_completion(session, tmp_path)
    q = session["questions"][0]
    request = {"question_id": q["question_id"], "answer_revision": answer_revision(q["answers"]),
               "expected_revision": 0, "reviewer": "r1", "reason": "Second criterion is explicit.",
               "evidence": {"s1":"my example", "s2":"the result"}, "score": 3}
    with pytest.raises(ValueError):
        correct(path, dict(request, evidence={"s1":"made up"}))
    assert correct(path, request)["overall"] == 3
    with pytest.raises(ValueError):
        correct(path, request)
    saved = read_session(path)
    assert saved["session"]["questions"][0]["evaluation"]["score"] == 2
    assert len(saved["reviews"]) == 1
    assert generate_report(path) == build_scorecard(reviewed(saved))


def test_roadmap_and_safe_portable_reports(tmp_path):
    from mockinterview.report.export import export
    session = assessment()
    session["questions"][0]["question"] = "<script>alert(1)</script>"
    card = build_scorecard(session)
    assert card["roadmap"][0]["priority"] == 1 and card["roadmap"][0]["criterion"]
    html = tmp_path / "feedback.html"
    export(card, html)
    assert "<script>" not in html.read_text(encoding="utf-8")
    with pytest.raises(FileExistsError):
        export(card, html)
    destination = tmp_path / "feedback.json"
    export(card, destination)
    assert json.loads(destination.read_text()) == card


def test_history_matches_versions_and_forgets_deleted_records(tmp_path):
    from mockinterview.report.history import history
    from mockinterview.storage import save_completion, generate_report, delete_session
    for index, version in enumerate(["v1", "v1", "v2"]):
        session = dict(assessment(), role="junior", started_at=100+index, versions={"evaluator":version},
                       session_id=str(index)*32)
        generate_report(save_completion(session, tmp_path))
    summary = history(tmp_path)
    assert summary["operations"]["reports_pending"] == 0
    assert summary["completed"] == 3 and len(summary["trends"]) == 4
    assert [t["change"] for t in summary["trends"]].count(0) == 2
    assert "my example" not in json.dumps(summary)
    delete_session(tmp_path, "0"*32)
    assert all(t["change"] is None for t in history(tmp_path)["trends"])
