"""Provider-agnostic LLM abstraction supporting genuine tool/function calling."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional


@dataclass
class ToolDefinition:
    """Normalized MCP tool schema passed to any LLM provider."""

    name: str
    description: str
    input_schema: Dict[str, Any]


@dataclass
class ToolCall:
    """Single structured function/tool call requested by an LLM."""

    id: str
    name: str
    arguments: Dict[str, Any] = field(default_factory=dict)


@dataclass
class ToolExecutionResult:
    """Normalized result of executing an MCP tool, returned back to the LLM."""

    tool_call_id: str
    name: str
    content: Dict[str, Any]
    is_error: bool = False


@dataclass
class LLMMessage:
    """Provider-independent conversation message."""

    role: str  # "user" | "assistant" | "tool"
    content: str = ""
    tool_calls: List[ToolCall] = field(default_factory=list)
    tool_results: List[ToolExecutionResult] = field(default_factory=list)
    # Optional opaque provider-specific message content (e.g. Gemini thought signatures)
    raw_content: Any = None


@dataclass
class TokenUsage:
    """Token counts used for honest evaluation cost reporting."""

    input_tokens: int = 0
    output_tokens: int = 0

    def add(self, other: "TokenUsage") -> None:
        self.input_tokens += other.input_tokens
        self.output_tokens += other.output_tokens


@dataclass
class LLMResponse:
    """Structured single-turn response from any LLMProvider."""

    text: str = ""
    tool_calls: List[ToolCall] = field(default_factory=list)
    usage: TokenUsage = field(default_factory=TokenUsage)
    model: str = ""
    provider: str = ""
    raw_content: Any = None


class LLMProviderError(Exception):
    """Raised when an LLM provider is misconfigured or fails to respond."""


class LLMProvider(ABC):
    """Abstract interface allowing seamless switching between Gemini, Groq, OpenRouter, etc."""

    provider_name: str = "abstract"

    @abstractmethod
    async def generate(
        self,
        *,
        system_prompt: str,
        messages: List[LLMMessage],
        tools: List[ToolDefinition],
        temperature: float = 0.2,
    ) -> LLMResponse:
        """Generate assistant text and/or structured tool calls."""
