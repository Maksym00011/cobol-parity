"""LLM provider clients (OpenAI-compatible / local vLLM/Ollama, Anthropic, and Mock)."""

from __future__ import annotations

import json
import os
import urllib.request
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Callable


@dataclass(frozen=True)
class LLMMessage:
    """Single chat message passed to an LLM provider."""

    role: str
    content: str


@dataclass(frozen=True)
class LLMResponse:
    """Text response returned by an LLM provider."""

    content: str
    model: str
    usage: dict[str, int] = field(default_factory=dict)


class LLMClient(ABC):
    """Abstract chat-completion client."""

    @abstractmethod
    def complete(self, messages: list[LLMMessage]) -> LLMResponse:
        """Return the model's completion for the given chat messages."""


class OpenAICompatibleClient(LLMClient):
    """HTTP client for OpenAI, Ollama, vLLM, or any /v1/chat/completions endpoint."""

    def __init__(
        self,
        model: str = "gpt-4o-mini",
        api_key: str | None = None,
        base_url: str | None = None,
        temperature: float = 0.0,
        timeout_seconds: float = 90.0,
    ) -> None:
        self.model = model
        self.api_key = api_key or os.environ.get("OPENAI_API_KEY", "")
        self.base_url = (
            base_url or os.environ.get("OPENAI_BASE_URL") or "https://api.openai.com/v1"
        ).rstrip("/")
        self.temperature = temperature
        self.timeout_seconds = timeout_seconds

    def complete(self, messages: list[LLMMessage]) -> LLMResponse:
        payload = {
            "model": self.model,
            "temperature": self.temperature,
            "messages": [{"role": m.role, "content": m.content} for m in messages],
        }
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"

        req = urllib.request.Request(
            f"{self.base_url}/chat/completions",
            data=json.dumps(payload).encode("utf-8"),
            headers=headers,
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=self.timeout_seconds) as resp:
            data = json.loads(resp.read().decode("utf-8"))

        content = data["choices"][0]["message"]["content"]
        usage = data.get("usage") or {}
        return LLMResponse(content=content, model=self.model, usage=usage)


class AnthropicClient(LLMClient):
    """HTTP client for Anthropic Messages API."""

    def __init__(
        self,
        model: str = "claude-sonnet-4-20250514",
        api_key: str | None = None,
        base_url: str = "https://api.anthropic.com/v1",
        max_tokens: int = 4096,
        timeout_seconds: float = 90.0,
    ) -> None:
        self.model = model
        self.api_key = api_key or os.environ.get("ANTHROPIC_API_KEY", "")
        self.base_url = base_url.rstrip("/")
        self.max_tokens = max_tokens
        self.timeout_seconds = timeout_seconds

    def complete(self, messages: list[LLMMessage]) -> LLMResponse:
        system_parts = [m.content for m in messages if m.role == "system"]
        chat_msgs = [{"role": m.role, "content": m.content} for m in messages if m.role != "system"]
        payload: dict = {
            "model": self.model,
            "max_tokens": self.max_tokens,
            "messages": chat_msgs,
        }
        if system_parts:
            payload["system"] = "\n\n".join(system_parts)

        req = urllib.request.Request(
            f"{self.base_url}/messages",
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "x-api-key": self.api_key,
                "anthropic-version": "2023-06-01",
            },
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=self.timeout_seconds) as resp:
            data = json.loads(resp.read().decode("utf-8"))

        text_blocks = [b["text"] for b in data.get("content", []) if b.get("type") == "text"]
        return LLMResponse(
            content="\n".join(text_blocks),
            model=self.model,
            usage=data.get("usage") or {},
        )


class MockLLMClient(LLMClient):
    """Deterministic offline LLM stub for tests and scripted demos."""

    def __init__(
        self,
        responses: list[str] | None = None,
        responder: Callable[[list[LLMMessage], int], str] | None = None,
    ) -> None:
        self._responses = list(responses or [])
        self._responder = responder
        self.calls: list[list[LLMMessage]] = []

    def complete(self, messages: list[LLMMessage]) -> LLMResponse:
        attempt = len(self.calls)
        self.calls.append(list(messages))
        if self._responder is not None:
            text = self._responder(messages, attempt)
        elif attempt < len(self._responses):
            text = self._responses[attempt]
        elif self._responses:
            text = self._responses[-1]
        else:
            raise RuntimeError("MockLLMClient exhausted with no responses configured")
        return LLMResponse(content=text, model="mock-llm")
