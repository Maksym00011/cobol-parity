"""LLM clients and prompt builders for self-healing COBOL-to-Java translation."""

from cobol_parity.llm.client import (
    AnthropicClient,
    LLMClient,
    LLMMessage,
    LLMResponse,
    MockLLMClient,
    OpenAICompatibleClient,
)
from cobol_parity.llm.prompts import (
    build_initial_translation_prompt,
    build_repair_prompt,
    extract_java_code,
)

__all__ = [
    "AnthropicClient",
    "LLMClient",
    "LLMMessage",
    "LLMResponse",
    "MockLLMClient",
    "OpenAICompatibleClient",
    "build_initial_translation_prompt",
    "build_repair_prompt",
    "extract_java_code",
]
