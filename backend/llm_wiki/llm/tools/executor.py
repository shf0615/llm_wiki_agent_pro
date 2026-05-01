"""Tool-use loop executor for Anthropic API.

Manages the request → tool_call → execute → result → request loop
until the model produces a final response without tool calls.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any

from llm_wiki.llm.models import LLMResponse


# Type alias for the LLM generate function that ToolExecutor expects.
# Matches LLMGateway.generate and LLMClient.generate (core args).
LLMGenerateFn = Callable[..., Awaitable[LLMResponse]]


# Callback type: (tool_name, arguments) -> None | Awaitable[None]
ToolCallCallback = Callable[[str, dict[str, Any]], Awaitable[None] | None]


class ToolExecutor:
    """Execute LLM calls with tool-use loops.

    Usage:
        gateway = LLMGateway(api_key="...")
        executor = ToolExecutor(gateway.generate, tools=[BashTool(), SkillTool(registry)])
        response = await executor.run(
            messages=[{"role": "user", "content": "List files in the project"}],
            system="You are a helpful assistant.",
        )
        print(response.content)
    """

    def __init__(
        self,
        llm_generate: LLMGenerateFn,
        tools: list[Any],
        on_tool_call: ToolCallCallback | None = None,
    ) -> None:
        self.llm_generate = llm_generate
        self.tools = {t.name: t for t in tools}
        self.on_tool_call = on_tool_call

    def _to_anthropic_tools(self) -> list[dict[str, Any]]:
        """Convert registered tools to Anthropic API tool schema."""
        return [
            {
                "name": t.name,
                "description": t.description,
                "input_schema": t.input_schema,
            }
            for t in self.tools.values()
        ]

    async def run(
        self,
        messages: list[dict[str, Any]],
        system: str | None = None,
        model: str | None = None,
        max_tokens: int = 4096,
        temperature: float = 0.7,
        max_rounds: int = 10,
    ) -> LLMResponse:
        """Run LLM with tool-use loop until no more tool calls or max rounds reached.

        Args:
            messages: Conversation history (will be mutated in place with tool results).
            system: Optional system prompt.
            model: Model override.
            max_tokens: Max tokens per LLM call.
            temperature: Sampling temperature.
            max_rounds: Maximum tool-use rounds to prevent infinite loops.

        Returns:
            Final LLMResponse after all tool calls are resolved.
        """
        tool_specs = self._to_anthropic_tools()

        for _ in range(max_rounds):
            response = await self.llm_generate(
                messages=messages,
                system=system,
                model=model,
                max_tokens=max_tokens,
                temperature=temperature,
                tools=tool_specs,
            )

            if not response.tool_calls:
                return response

            # Append assistant message with tool calls
            content_blocks: list[dict[str, Any]] = []
            if response.content:
                content_blocks.append({"type": "text", "text": response.content})
            for tc in response.tool_calls:
                content_blocks.append({
                    "type": "tool_use",
                    "id": tc.id,
                    "name": tc.name,
                    "input": tc.arguments,
                })
            messages.append({"role": "assistant", "content": content_blocks})

            # Execute each tool call and append results
            for tc in response.tool_calls:
                if self.on_tool_call:
                    cb_result = self.on_tool_call(tc.name, tc.arguments)
                    if cb_result is not None:
                        await cb_result

                tool = self.tools.get(tc.name)
                if tool is None:
                    result = f"Error: tool '{tc.name}' not found"
                else:
                    try:
                        result = await tool.execute(tc.arguments)
                    except Exception as e:
                        result = f"Error: {type(e).__name__}: {e}"

                messages.append({
                    "role": "user",
                    "content": [
                        {
                            "type": "tool_result",
                            "tool_use_id": tc.id,
                            "content": result,
                        }
                    ],
                })

        # Max rounds reached — return last response
        return response
