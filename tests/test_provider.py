import json
from threading import Event

import pytest

from mockinterview.llm.anthropic import AnthropicLLM
from mockinterview.llm.base import LLMError, MeteredLLM, summarize_calls


class Transport:
    sock = None
    status = 200
    closed = False

    def __init__(self):
        self.events = [{"type": "message_start", "message": {"usage": {"input_tokens": 7}}},
                       {"type": "content_block_delta", "delta": {"type": "text_delta", "text": "ok"}},
                       {"type": "message_delta", "delta": {"stop_reason": "end_turn"}, "usage": {"output_tokens": 2}},
                       {"type": "message_stop"}]

    def request(self, method, path, body, headers):
        self.payload = json.loads(body)
        assert method == "POST" and path == "/v1/messages"

    def getresponse(self):
        return self

    def __iter__(self):
        for event in self.events:
            yield b"data: " + json.dumps(event).encode()

    def close(self):
        self.closed = True


@pytest.fixture
def transport(monkeypatch):
    client = Transport()
    monkeypatch.setattr("http.client.HTTPSConnection", lambda *a, **kw: client)
    return client


def test_messages_usage_and_model_override(transport):
    client = MeteredLLM(AnthropicLLM("default", api_key="test"))
    result = client.complete(system="sys", prompt="candidate", model="other")
    assert transport.closed and result.text == "ok" and transport.payload["model"] == "other"
    cost = summarize_calls(client.log)
    assert cost["unpriced_calls"] == 1 and cost["by_purpose"]["other"]["input_tokens"] == 7


@pytest.mark.parametrize("failure", ["partial", "error", "http", "cancel", "limit", "usage"])
def test_stream_failure_cannot_become_a_turn(transport, failure):
    cancel = Event()
    if failure == "partial":
        transport.events.pop()
    elif failure == "error":
        transport.events.insert(1, {"type": "error", "message": "private"})
    elif failure == "http":
        transport.status = 429
    elif failure == "cancel":
        cancel.set()
    elif failure == "limit":
        transport.events[2]["delta"]["stop_reason"] = "max_tokens"
    else:
        transport.events[2]["usage"]["output_tokens"] = "unknown"
    with pytest.raises(LLMError) as error:
        AnthropicLLM("model", api_key="test", cancel=cancel).complete(system="sys", prompt="candidate")
    assert "private" not in str(error.value)
    assert failure == "cancel" or transport.closed
