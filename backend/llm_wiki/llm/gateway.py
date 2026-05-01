"""LLM Gateway — pure-technical Anthropic API wrapper with retry.

All business code should go through the business adapter (LLMClient);
direct gateway usage is allowed only when cost tracking is not needed.
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import AsyncIterator
from typing import Any

import httpx

try:
    import anthropic
    from anthropic import AsyncAnthropic, APIError, APIStatusError, APITimeoutError

    _HAS_ANTHROPIC = True
except Exception:
    _HAS_ANTHROPIC = False

from llm_wiki.llm.models import LLMResponse, ToolCall, Usage

MAX_RETRIES = 3
BASE_BACKOFF_SECONDS = 1.0
RETRYABLE_STATUS_CODES = {429, 500, 502, 503, 504}


class LLMGenerationError(Exception):
    """Raised when LLM generation fails with a non-retryable error."""


class LLMUnavailableError(Exception):
    """Raised when LLM API is unavailable after all retries.

    Callers should degrade gracefully:
    - Ingest/Lint: return failed status
    - Query/Chat: return "LLM service temporarily unavailable"
    """


class LLMGateway:
    """Anthropic LLM API gateway — pure technical layer.

    Responsibilities:
    - Call Anthropic API (streaming & non-streaming)
    - Retry with exponential backoff
    - Parse responses (text + tool_use blocks)
    - Report usage metadata

    NOT responsible for:
    - Cost tracking / business context
    - Prompt construction
    - Tool execution loops
    """

    def __init__(
        self,
        api_key: str,
        default_model: str = "claude-sonnet-4-7",
        base_url: str | None = None,
    ):
        """Initialize the LLM Gateway.

        Args:
            api_key: Anthropic API key.
            default_model: Default model for standard tasks.
            base_url: Optional custom base URL for Anthropic API proxy.
        """
        self.default_model = default_model

        if not _HAS_ANTHROPIC:
            raise RuntimeError(
                "anthropic SDK is required. Install: pip install anthropic>=0.30"
            )

        client_kwargs: dict[str, Any] = {
            "api_key": api_key,
            "timeout": httpx.Timeout(1800.0, connect=10.0),
        }
        if base_url:
            client_kwargs["base_url"] = base_url

        self._client = AsyncAnthropic(**client_kwargs)

    async def generate(
        self,
        messages: list[dict[str, Any]],
        model: str | None = None,
        system: str | None = None,
        stream: bool = False,
        max_tokens: int = 4096,
        temperature: float = 0.7,
        tools: list[dict[str, Any]] | None = None,
    ) -> LLMResponse | AsyncIterator[str]:
        """Generate text via Anthropic API.

        Non-streaming: returns LLMResponse.
        Streaming: yields token chunks (str).

        Args:
            messages: List of message dicts with 'role' and 'content'.
            model: Model identifier override.
            system: System prompt override.
            stream: Whether to stream output.
            max_tokens: Maximum tokens to generate.
            temperature: Sampling temperature.
            tools: Optional Anthropic tool definitions for tool-use.

        Returns:
            LLMResponse for non-streaming, AsyncIterator[str] for streaming.
        """
        selected_model = model or self.default_model
        effective_system = system or ""

        if stream:
            return self._stream_generate(
                messages=messages,
                model=selected_model,
                system=effective_system,
                max_tokens=max_tokens,
                temperature=temperature,
                tools=tools,
            )
        return await self._non_stream_generate(
            messages=messages,
            model=selected_model,
            system=effective_system,
            max_tokens=max_tokens,
            temperature=temperature,
            tools=tools,
        )

    async def _non_stream_generate(
        self,
        messages: list[dict[str, Any]],
        model: str,
        system: str,
        max_tokens: int,
        temperature: float,
        tools: list[dict[str, Any]] | None,
    ) -> LLMResponse:
        """Non-streaming generation with retry logic."""
        start_time = time.perf_counter()
        last_exception: Exception | None = None

        kwargs: dict[str, Any] = {
            "model": model,
            "max_tokens": max_tokens,
            "temperature": temperature,
            "messages": messages,  # type: ignore[arg-type]
        }
        if system:
            kwargs["system"] = system
        if tools:
            kwargs["tools"] = tools

        for attempt in range(MAX_RETRIES + 1):
            try:
                response = await self._client.messages.create(**kwargs)

                content = ""
                tool_calls: list[ToolCall] = []
                for block in response.content:
                    if block.type == "text":
                        content += block.text
                    elif block.type == "tool_use":
                        tool_calls.append(
                            ToolCall(
                                id=block.id,
                                name=block.name,
                                arguments=block.input,
                            )
                        )

                usage = Usage(
                    tokens_input=response.usage.input_tokens,
                    tokens_output=response.usage.output_tokens,
                )
                latency_ms = int((time.perf_counter() - start_time) * 1000)

                return LLMResponse(
                    content=content,
                    model=model,
                    usage=usage,
                    latency_ms=latency_ms,
                    tool_calls=tool_calls,
                )

            except (httpx.TimeoutException, httpx.ConnectError, APITimeoutError) as e:
                last_exception = e
                if attempt < MAX_RETRIES:
                    await self._backoff(attempt)
                else:
                    raise LLMUnavailableError(
                        "LLM API connection timeout after retries"
                    ) from e

            except (httpx.HTTPStatusError, APIStatusError) as e:
                last_exception = e
                status_code = (
                    e.response.status_code
                    if isinstance(e, httpx.HTTPStatusError)
                    else e.status_code
                )
                if status_code in RETRYABLE_STATUS_CODES and attempt < MAX_RETRIES:
                    await self._backoff(attempt)
                else:
                    if status_code in RETRYABLE_STATUS_CODES:
                        raise LLMUnavailableError(
                            f"LLM API unavailable (HTTP {status_code}) after retries"
                        ) from e
                    msg = getattr(e, "message", str(e))
                    raise LLMGenerationError(
                        f"LLM API error (HTTP {status_code}): {msg}"
                    ) from e

            except (httpx.HTTPError, APIError) as e:
                last_exception = e
                raise LLMGenerationError(f"LLM API error: {e}") from e

        raise LLMUnavailableError(
            f"LLM API failed after {MAX_RETRIES} retries"
        ) from last_exception

    async def _stream_generate(
        self,
        messages: list[dict[str, Any]],
        model: str,
        system: str,
        max_tokens: int,
        temperature: float,
        tools: list[dict[str, Any]] | None,
    ) -> AsyncIterator[str]:
        """Streaming generation with retry logic."""
        start_time = time.perf_counter()

        kwargs: dict[str, Any] = {
            "model": model,
            "max_tokens": max_tokens,
            "temperature": temperature,
            "messages": messages,  # type: ignore[arg-type]
            "stream": True,
        }
        if system:
            kwargs["system"] = system
        if tools:
            kwargs["tools"] = tools

        for attempt in range(MAX_RETRIES + 1):
            try:
                stream_response = await self._client.messages.create(**kwargs)

                async for event in stream_response:
                    if event.type == "content_block_delta":
                        if hasattr(event.delta, "text"):
                            yield event.delta.text

                return

            except (httpx.TimeoutException, httpx.ConnectError, APITimeoutError) as e:
                if attempt < MAX_RETRIES:
                    await self._backoff(attempt)
                else:
                    raise LLMUnavailableError(
                        "LLM API unavailable during streaming"
                    ) from e

            except (httpx.HTTPStatusError, APIStatusError) as e:
                status_code = (
                    e.response.status_code
                    if isinstance(e, httpx.HTTPStatusError)
                    else e.status_code
                )
                if status_code in RETRYABLE_STATUS_CODES and attempt < MAX_RETRIES:
                    await self._backoff(attempt)
                else:
                    raise LLMUnavailableError(
                        "LLM API unavailable during streaming"
                    ) from e

            except (httpx.HTTPError, APIError) as e:
                raise LLMGenerationError(
                    f"LLM API error during streaming: {e}"
                ) from e

        raise LLMUnavailableError("Streaming failed after all retries")

    async def _backoff(self, attempt: int) -> None:
        """Exponential backoff: 1s, 2s, 4s."""
        delay = BASE_BACKOFF_SECONDS * (2 ** attempt)
        await asyncio.sleep(delay)

    async def close(self) -> None:
        """Close the LLM client."""
        await self._client.close()
