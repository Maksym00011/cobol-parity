"""LLM provider clients (OpenAI-compatible / local vLLM/Ollama, Anthropic, and Mock)."""

from __future__ import annotations

import json
import os
import socket
import urllib.error
import urllib.request
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Callable


class LLMError(RuntimeError):
    """Raised when an LLM request fails or is misconfigured."""


class LLMTimeoutError(LLMError, TimeoutError):
    """Raised when an LLM request exceeds its timeout."""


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


def _is_timeout_url_error(exc: urllib.error.URLError) -> bool:
    reason = getattr(exc, "reason", None)
    return isinstance(reason, (TimeoutError, socket.timeout)) or "timed out" in str(exc).lower()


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
        try:
            with urllib.request.urlopen(req, timeout=self.timeout_seconds) as resp:
                data = json.loads(resp.read().decode("utf-8"))
        except (TimeoutError, socket.timeout) as exc:
            raise LLMTimeoutError(f"LLM call timed out after {self.timeout_seconds}s") from exc
        except urllib.error.URLError as exc:
            if _is_timeout_url_error(exc):
                raise LLMTimeoutError(f"LLM call timed out after {self.timeout_seconds}s") from exc
            raise LLMError(f"OpenAI-compatible request failed: {exc.reason}") from exc

        content = data["choices"][0]["message"]["content"]
        usage = data.get("usage") or {}
        return LLMResponse(content=content, model=self.model, usage=usage)


class AnthropicClient(LLMClient):
    """HTTP client for Anthropic Messages API reading API key strictly from ANTHROPIC_API_KEY."""

    DEFAULT_MODEL = "claude-sonnet-5-5"
    SUPPORTED_MODELS = ("claude-sonnet-5-5", "claude-opus-5-5")

    def __init__(
        self,
        model: str = DEFAULT_MODEL,
        base_url: str = "https://api.anthropic.com/v1",
        max_tokens: int = 4096,
        timeout_seconds: float = 90.0,
    ) -> None:
        self.model = model
        self.base_url = base_url.rstrip("/")
        self.max_tokens = max_tokens
        self.timeout_seconds = timeout_seconds

    def __repr__(self) -> str:
        return f"AnthropicClient(model={self.model!r}, timeout_seconds={self.timeout_seconds!r})"

    def complete(self, messages: list[LLMMessage]) -> LLMResponse:
        api_key = os.environ.get("ANTHROPIC_API_KEY", "").strip()
        if not api_key:
            raise LLMError("ANTHROPIC_API_KEY environment variable is not set")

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
                "x-api-key": api_key,
                "anthropic-version": "2023-06-01",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=self.timeout_seconds) as resp:
                data = json.loads(resp.read().decode("utf-8"))
        except (TimeoutError, socket.timeout) as exc:
            raise LLMTimeoutError(f"Anthropic request timed out after {self.timeout_seconds}s") from exc
        except urllib.error.HTTPError as exc:
            raise LLMError(f"Anthropic API returned HTTP {exc.code}") from exc
        except urllib.error.URLError as exc:
            if _is_timeout_url_error(exc):
                raise LLMTimeoutError(
                    f"Anthropic request timed out after {self.timeout_seconds}s"
                ) from exc
            raise LLMError(f"Anthropic request failed: {exc.reason}") from exc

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
