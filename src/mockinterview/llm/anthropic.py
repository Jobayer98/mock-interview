"""Anthropic Messages adapter. A partial stream is never a completed decision."""
from __future__ import annotations

import http.client
import json
import os
import time
from threading import Event

from .base import LLMError, LLMResult


class AnthropicLLM:
    def __init__(self, model: str, timeout_s: float = 45, *, api_key: str | None = None, cancel: Event | None = None):
        self.model = model
        self._key = api_key or os.environ.get("ANTHROPIC_API_KEY")
        if not self._key:
            raise LLMError("ANTHROPIC_API_KEY is required for API mode")
        if not 0 < timeout_s <= 300:
            raise LLMError("Invalid provider timeout")
        self.timeout_s = timeout_s
        self.cancel = cancel or Event()

    def complete(self, *, system: str, prompt: str, model: str | None = None) -> LLMResult:
        started = time.monotonic()
        chosen = model or self.model
        payload = {"model": chosen, "max_tokens": 4096, "stream": True,
                   "system": [{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],
                   "messages": [{"role": "user", "content": prompt}]}
        headers = {"x-api-key": self._key, "anthropic-version": "2023-06-01", "Content-Type": "application/json"}
        if self.cancel.is_set():
            raise LLMError("Model request cancelled")
        conn = http.client.HTTPSConnection("api.anthropic.com", timeout=self.timeout_s)
        try:
            conn.request("POST", "/v1/messages", json.dumps(payload).encode(), headers)
            response = conn.getresponse()
            if response.status != 200:
                raise LLMError(f"Model request failed (HTTP {response.status})")
            parts = []
            usage = {}
            stop = None
            for raw in response:
                elapsed = time.monotonic() - started
                if self.cancel.is_set() or elapsed >= self.timeout_s:
                    raise LLMError("Model request cancelled or timed out")
                if conn.sock:
                    conn.sock.settimeout(self.timeout_s - elapsed)
                if not raw.startswith(b"data:"):
                    continue
                event = json.loads(raw[5:])
                kind = event["type"]
                if kind == "message_start":
                    usage.update(event["message"]["usage"])
                elif kind == "content_block_delta" and event["delta"]["type"] == "text_delta":
                    parts.append(event["delta"]["text"])
                elif kind == "message_delta":
                    usage.update(event["usage"])
                    stop = event["delta"]["stop_reason"]
                elif kind == "error":
                    raise LLMError("Model stream failed")
                elif kind == "message_stop":
                    text = "".join(parts)
                    if stop != "end_turn" or not text.strip():
                        break
                    tokens = {k: usage.get(k, 0) for k in ("input_tokens", "output_tokens",
                                                        "cache_creation_input_tokens", "cache_read_input_tokens")}
                    if any(type(v) is not int or v < 0 for v in tokens.values()):
                        raise LLMError("Invalid model usage")
                    return LLMResult(text, elapsed, model=chosen, usage=tokens)
            raise LLMError("Incomplete model response")
        except (http.client.HTTPException, OSError, ValueError, TypeError, KeyError, AttributeError, RecursionError):
            raise LLMError("Model transport or response error") from None
        finally:
            conn.close()
