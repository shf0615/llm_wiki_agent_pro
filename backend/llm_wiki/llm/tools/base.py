"""Tool protocol for LLM-callable tools."""

from __future__ import annotations

from typing import Any, Protocol, runtime_checkable


@runtime_checkable
class Tool(Protocol):
    """Protocol for LLM-callable tools.

    Any object implementing this protocol can be registered with ToolExecutor
    and invoked by the LLM via Anthropic's tool-use API.
    """

    name: str
    description: str
    input_schema: dict[str, Any]

    async def execute(self, arguments: dict[str, Any]) -> str:
        """Execute the tool with given arguments.

        Args:
            arguments: Parsed JSON object matching input_schema.

        Returns:
            Tool result as a string (will be fed back to the LLM).
        """
        ...
