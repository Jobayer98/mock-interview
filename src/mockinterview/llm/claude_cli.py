"""Dev-time LLM backend that shells out to headless Claude Code (`claude -p`).

Prototyping only: each call starts a process (seconds of overhead), gives no sampling control, and rides a personal
subscription. Production uses the Anthropic API behind the same `LLM` interface (see PRODUCT.md).
"""
from __future__ import annotations

import json
import math
import subprocess
import tempfile
import time

from .base import LLMError, LLMResult


class ClaudeCliLLM:
    def __init__(self, model: str | None = None, timeout_s: float = 120.0, executable: str = "claude", *, max_budget_usd: float | None = None):
        self.model = model
        self.timeout_s = timeout_s
        self.executable = executable
        self.max_budget_usd = max_budget_usd

    def complete(self, *, system: str, prompt: str, model: str | None = None) -> LLMResult:
        args = [
            self.executable, "-p", "--output-format", "json",
            "--tools", "", "--system-prompt", system,
            "--no-session-persistence", "--disable-slash-commands",
            "--strict-mcp-config", "--setting-sources", "",
        ]
        if self.max_budget_usd is not None:
            args += ["--max-budget-usd", str(self.max_budget_usd)]
        chosen = model or self.model
        if chosen:
            args += ["--model", chosen]
        started = time.perf_counter()
        try:
            # Concurrent grades must never share a directory or inherit project instructions.
            with tempfile.TemporaryDirectory(prefix="mockinterview_llm_") as cwd:
                proc = subprocess.run(
                    args, input=prompt, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                    text=True, encoding="utf-8", timeout=self.timeout_s, cwd=cwd,
                )
        except subprocess.TimeoutExpired:
            raise LLMError(f"claude CLI timed out after {self.timeout_s}s") from None
        except FileNotFoundError:
            raise LLMError("claude CLI unavailable, check installation and PATH") from None
        except (OSError, subprocess.SubprocessError, ValueError):
            # The original exception may contain the command, prompt or local paths.
            raise LLMError("claude CLI execution failed") from None
        latency = time.perf_counter() - started
        if proc.returncode != 0:
            raise LLMError(f"claude CLI exited with status {proc.returncode}")
        try:
            payload = json.loads(proc.stdout)
        except (ValueError, RecursionError):
            raise LLMError("claude CLI returned invalid JSON") from None
        if not isinstance(payload, dict) or not isinstance(payload.get("is_error", False), bool):
            raise LLMError("claude CLI returned an invalid response")
        if payload.get("is_error"):
            raise LLMError("claude CLI reported a provider error")
        result = payload.get("result")
        if not isinstance(result, str) or not result.strip():
            raise LLMError("claude CLI returned no usable text")
        usage = payload.get("modelUsage", {})
        if not isinstance(usage, dict):
            raise LLMError("claude CLI returned invalid model usage")
        cost = payload.get("total_cost_usd")
        if cost is not None:
            try:
                valid = type(cost) in (int, float) and cost >= 0 and math.isfinite(cost)
            except OverflowError:
                valid = False
            if not valid:
                raise LLMError("claude CLI returned invalid cost")
        return LLMResult(
            text=result,
            latency_s=latency,
            cost_usd=cost,
            model=next(iter(usage), chosen),
        )
