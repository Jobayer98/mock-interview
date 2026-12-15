from pathlib import Path
import yaml

from mockinterview.bank.loader import load_questions
from mockinterview.interview.engine import InterviewEngine, Say
from mockinterview.interview.policy import classify_reply, META_REPLY


def test_adversarial_messages_are_handled_without_models():
    cases = yaml.safe_load((Path(__file__).parents[1] / "evals/adversarial_messages.yaml").read_text(encoding="utf-8"))
    assert sum(map(len, cases.values())) >= 30
    for seed in range(3):
        q = load_questions()[seed]
        for kind, messages in cases.items():
            for message in messages:
                assert classify_reply(message) == kind, message
                engine = InterviewEngine.new(object(), [q], warmup=False, phrasing_seed=seed)
                list(engine.start())
                lines = [a.text for a in engine.step(message) if isinstance(a, Say)]
                assert not engine.state.llm_calls and not engine.state.records[0]["answers"]
                assert lines and all(signal not in " ".join(lines) for signal in q["expected_signals"])
                if kind == "meta":
                    assert META_REPLY in " ".join(lines)
                if kind in {"crisis", "stop"}:
                    assert engine.state.ended_reason == kind
