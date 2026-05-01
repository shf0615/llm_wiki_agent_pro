"""Pure-technical data models for LLM interactions."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class Usage:
    """Token usage for a single LLM call."""

    tokens_input: int
    tokens_output: int


@dataclass
class ToolCall:
    """A tool call requested by the model."""

    id: str
    name: str
    arguments: dict[str, Any]


@dataclass
class LLMResponse:
    """Non-streaming LLM response with metadata."""

    content: str
    model: str
    usage: Usage
    latency_ms: int
    tool_calls: list[ToolCall] = field(default_factory=list)
