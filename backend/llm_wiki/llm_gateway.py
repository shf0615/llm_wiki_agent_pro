"""LLM Gateway - Unified Anthropic/OpenAI-compatible API wrapper with cost tracking, retry, and fallback."""

from __future__ import annotations

import asyncio
import json
import time
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from typing import Any

import httpx

# Only module allowed to import anthropic SDK directly
try:
    import anthropic
    from anthropic import AsyncAnthropic, APIError, APIStatusError, APITimeoutError
    _HAS_ANTHROPIC = True
except Exception:
    _HAS_ANTHROPIC = False


@dataclass
class LLMResponse:
    """Non-streaming LLM response with metadata."""

    content: str
    model: str
    tokens_input: int
    tokens_output: int
    cost_usd: float
    latency_ms: int


@dataclass
class CostRecord:
    """Cost record for a single LLM call."""

    timestamp: str  # ISO format
    operation_type: str  # ingest | query | lint | chat | intent
    wiki_id: str | None
    source_id: str | None
    job_id: str | None
    model: str
    tokens_input: int
    tokens_output: int
    cost_usd: float
    latency_ms: int


# Default pricing per 1M tokens (input / output)
DEFAULT_PRICING: dict[str, dict[str, float]] = {
    "claude-sonnet-4-7": {"input": 3.0, "output": 15.0},
    "claude-haiku-4-5": {"input": 0.8, "output": 4.0},
    "kimi-coding/k2p6": {"input": 3.0, "output": 15.0},
}

# Retry configuration
MAX_RETRIES = 3
BASE_BACKOFF_SECONDS = 1.0

# Retryable status codes
RETRYABLE_STATUS_CODES = {429, 500, 502, 503, 504}


class _OpenAIAdapter:
    """Adapter for OpenAI-compatible APIs (e.g. Kimi)."""

    def __init__(self, api_key: str, base_url: str) -> None:
        self._client = httpx.AsyncClient(
            base_url=base_url.rstrip("/"),
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
            },
            timeout=httpx.Timeout(1800.0, connect=10.0),
        )

    def _build_messages(
        self, messages: list[dict], system: str
    ) -> list[dict]:
        """Convert Anthropic-style messages to OpenAI format."""
        openai_messages: list[dict] = []
        if system:
            openai_messages.append({"role": "system", "content": system})
        openai_messages.extend(messages)
        return openai_messages

    async def chat_completion(
        self,
        model: str,
        messages: list[dict],
        system: str,
        max_tokens: int,
        temperature: float,
    ) -> tuple[str, int, int]:
        """Non-streaming chat completion.

        Returns: (content, tokens_input, tokens_output)
        """
        openai_messages = self._build_messages(messages, system)
        response = await self._client.post(
            "/v1/chat/completions",
            json={
                "model": model,
                "messages": openai_messages,
                "max_tokens": max_tokens,
                "temperature": temperature,
            },
        )
        response.raise_for_status()
        data = response.json()
        content = data["choices"][0]["message"]["content"]
        usage = data.get("usage", {})
        tokens_input = usage.get("prompt_tokens", 0)
        tokens_output = usage.get("completion_tokens", 0)
        return content, tokens_input, tokens_output

    async def stream_chat_completion(
        self,
        model: str,
        messages: list[dict],
        system: str,
        max_tokens: int,
        temperature: float,
    ) -> AsyncIterator[tuple[str, int | None, int | None]]:
        """Streaming chat completion.

        Yields: (chunk, tokens_input, tokens_output)
        tokens are only available in the final chunk (some providers).
        """
        openai_messages = self._build_messages(messages, system)
        async with self._client.stream(
            "POST",
            "/v1/chat/completions",
            json={
                "model": model,
                "messages": openai_messages,
                "max_tokens": max_tokens,
                "temperature": temperature,
                "stream": True,
            },
        ) as response:
            response.raise_for_status()
            accumulated: list[str] = []
            final_tokens_input: int | None = None
            final_tokens_output: int | None = None

            async for line in response.aiter_lines():
                if not line.startswith("data: "):
                    continue
                data_str = line[6:]
                if data_str == "[DONE]":
                    break
                try:
                    event = json.loads(data_str)
                except json.JSONDecodeError:
                    continue

                # Some providers include usage in the final chunk
                usage = event.get("usage")
                if usage:
                    final_tokens_input = usage.get("prompt_tokens")
                    final_tokens_output = usage.get("completion_tokens")

                choices = event.get("choices", [])
                if not choices:
                    continue
                delta = choices[0].get("delta", {})
                chunk = delta.get("content")
                if chunk:
                    accumulated.append(chunk)
                    yield chunk, None, None

            # Estimate tokens if not provided by provider
            if final_tokens_input is None:
                total_input_chars = sum(
                    len(m.get("content", "")) for m in openai_messages
                )
                final_tokens_input = max(1, total_input_chars // 4)
            if final_tokens_output is None:
                output_text = "".join(accumulated)
                final_tokens_output = max(1, len(output_text) // 4)

            yield "", final_tokens_input, final_tokens_output

    async def close(self) -> None:
        await self._client.aclose()


class LLMGateway:
    """Unified LLM API gateway.

    Supports both Anthropic native API and OpenAI-compatible APIs
    (e.g. Kimi via custom base_url).

    All business code must use this gateway; direct SDK usage is prohibited.
    """

    def __init__(
        self,
        api_key: str,
        default_model: str = "claude-sonnet-4-7",
        budget_model: str = "claude-haiku-4-5",
        base_url: str | None = None,
        pricing: dict[str, dict[str, float]] | None = None,
        cost_callback: Any | None = None,
    ):
        """Initialize the LLM Gateway.

        Args:
            api_key: API key (Anthropic or OpenAI-compatible).
            default_model: Default model for standard tasks.
            budget_model: Lightweight model for plan/intent tasks.
            base_url: Optional custom base URL for OpenAI-compatible APIs.
            pricing: Optional custom pricing table (USD per 1M tokens).
            cost_callback: Optional async callable to receive cost records after each call.
        """
        self._base_url = base_url
        self.default_model = default_model
        self.budget_model = budget_model
        self.pricing = pricing or DEFAULT_PRICING
        self._cost_callback = cost_callback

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
        self._openai = None

    async def generate(
        self,
        messages: list[dict],
        model: str | None = None,
        system: str | None = None,
        stream: bool = False,
        max_tokens: int = 4096,
        temperature: float = 0.7,
        operation_type: str = "query",
        wiki_id: str | None = None,
        source_id: str | None = None,
        job_id: str | None = None,
    ) -> LLMResponse | AsyncIterator[str]:
        """Generate text via LLM API.

        Non-streaming: returns LLMResponse.
        Streaming: yields token chunks (str).

        Args:
            messages: List of message dicts with 'role' and 'content'.
            model: Model identifier override.
            system: System prompt override.
            stream: Whether to stream output.
            max_tokens: Maximum tokens to generate.
            temperature: Sampling temperature.
            operation_type: Operation type for cost tracking.
            wiki_id: Wiki ID for cost tracking.
            source_id: Source ID for cost tracking.
            job_id: Job ID for cost tracking.

        Returns:
            LLMResponse for non-streaming, AsyncIterator[str] for streaming.
        """
        selected_model = model or self.default_model
        effective_system = system or ""

        if wiki_id and effective_system:
            effective_system = f"{effective_system}\n\n[Schema context for wiki {wiki_id}]"

        if stream:
            return self._stream_generate(
                messages=messages,
                model=selected_model,
                system=effective_system,
                max_tokens=max_tokens,
                temperature=temperature,
                operation_type=operation_type,
                wiki_id=wiki_id,
                source_id=source_id,
                job_id=job_id,
            )
        return await self._non_stream_generate(
            messages=messages,
            model=selected_model,
            system=effective_system,
            max_tokens=max_tokens,
            temperature=temperature,
            operation_type=operation_type,
            wiki_id=wiki_id,
            source_id=source_id,
            job_id=job_id,
        )

    async def _non_stream_generate(
        self,
        messages: list[dict],
        model: str,
        system: str,
        max_tokens: int,
        temperature: float,
        operation_type: str,
        wiki_id: str | None,
        source_id: str | None,
        job_id: str | None,
    ) -> LLMResponse:
        """Non-streaming generation with retry logic."""
        start_time = time.perf_counter()
        last_exception: Exception | None = None

        for attempt in range(MAX_RETRIES + 1):
            try:
                if self._openai:
                    content, tokens_input, tokens_output = (
                        await self._openai.chat_completion(
                            model=model,
                            messages=messages,
                            system=system,
                            max_tokens=max_tokens,
                            temperature=temperature,
                        )
                    )
                else:
                    response = await self._client.messages.create(
                        model=model,
                        max_tokens=max_tokens,
                        temperature=temperature,
                        system=system or anthropic.NOT_GIVEN,
                        messages=messages,  # type: ignore[arg-type]
                    )
                    content = "".join(
                        block.text
                        for block in response.content
                        if hasattr(block, "text")
                    )
                    tokens_input = response.usage.input_tokens
                    tokens_output = response.usage.output_tokens

                latency_ms = int((time.perf_counter() - start_time) * 1000)
                cost_usd = self.calculate_cost(model, tokens_input, tokens_output)

                llm_response = LLMResponse(
                    content=content,
                    model=model,
                    tokens_input=tokens_input,
                    tokens_output=tokens_output,
                    cost_usd=cost_usd,
                    latency_ms=latency_ms,
                )

                await self._emit_cost_record(
                    operation_type=operation_type,
                    wiki_id=wiki_id,
                    source_id=source_id,
                    job_id=job_id,
                    model=model,
                    tokens_input=tokens_input,
                    tokens_output=tokens_output,
                    cost_usd=cost_usd,
                    latency_ms=latency_ms,
                )

                return llm_response

            except (httpx.TimeoutException, httpx.ConnectError, APITimeoutError) as e:
                last_exception = e
                if attempt < MAX_RETRIES:
                    await self._backoff(attempt)
                else:
                    latency_ms = int((time.perf_counter() - start_time) * 1000)
                    await self._emit_cost_record(
                        operation_type=operation_type,
                        wiki_id=wiki_id,
                        source_id=source_id,
                        job_id=job_id,
                        model=model,
                        tokens_input=0,
                        tokens_output=0,
                        cost_usd=0.0,
                        latency_ms=latency_ms,
                    )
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
                    latency_ms = int((time.perf_counter() - start_time) * 1000)
                    await self._emit_cost_record(
                        operation_type=operation_type,
                        wiki_id=wiki_id,
                        source_id=source_id,
                        job_id=job_id,
                        model=model,
                        tokens_input=0,
                        tokens_output=0,
                        cost_usd=0.0,
                        latency_ms=latency_ms,
                    )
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
                latency_ms = int((time.perf_counter() - start_time) * 1000)
                await self._emit_cost_record(
                    operation_type=operation_type,
                    wiki_id=wiki_id,
                    source_id=source_id,
                    job_id=job_id,
                    model=model,
                    tokens_input=0,
                    tokens_output=0,
                    cost_usd=0.0,
                    latency_ms=latency_ms,
                )
                raise LLMGenerationError(f"LLM API error: {e}") from e

        latency_ms = int((time.perf_counter() - start_time) * 1000)
        await self._emit_cost_record(
            operation_type=operation_type,
            wiki_id=wiki_id,
            source_id=source_id,
            job_id=job_id,
            model=model,
            tokens_input=0,
            tokens_output=0,
            cost_usd=0.0,
            latency_ms=latency_ms,
        )
        raise LLMUnavailableError(
            f"LLM API failed after {MAX_RETRIES} retries"
        ) from last_exception

    async def _stream_generate(
        self,
        messages: list[dict],
        model: str,
        system: str,
        max_tokens: int,
        temperature: float,
        operation_type: str,
        wiki_id: str | None,
        source_id: str | None,
        job_id: str | None,
    ) -> AsyncIterator[str]:
        """Streaming generation with retry logic."""
        start_time = time.perf_counter()

        for attempt in range(MAX_RETRIES + 1):
            try:
                accumulated_content: list[str] = []
                tokens_input = 0
                tokens_output = 0

                if self._openai:
                    async for chunk, t_in, t_out in self._openai.stream_chat_completion(
                        model=model,
                        messages=messages,
                        system=system,
                        max_tokens=max_tokens,
                        temperature=temperature,
                    ):
                        if chunk:
                            accumulated_content.append(chunk)
                            yield chunk
                        if t_in is not None:
                            tokens_input = t_in
                        if t_out is not None:
                            tokens_output = t_out
                else:
                    stream_response = await self._client.messages.create(
                        model=model,
                        max_tokens=max_tokens,
                        temperature=temperature,
                        system=system or anthropic.NOT_GIVEN,
                        messages=messages,  # type: ignore[arg-type]
                        stream=True,
                    )

                    async for event in stream_response:
                        if event.type == "content_block_delta":
                            if hasattr(event.delta, "text"):
                                chunk = event.delta.text
                                accumulated_content.append(chunk)
                                yield chunk
                        elif event.type == "message_start":
                            if event.message and event.message.usage:
                                tokens_input = event.message.usage.input_tokens
                        elif event.type == "message_delta":
                            if event.usage:
                                tokens_output = event.usage.output_tokens

                latency_ms = int((time.perf_counter() - start_time) * 1000)
                cost_usd = self.calculate_cost(model, tokens_input, tokens_output)

                await self._emit_cost_record(
                    operation_type=operation_type,
                    wiki_id=wiki_id,
                    source_id=source_id,
                    job_id=job_id,
                    model=model,
                    tokens_input=tokens_input,
                    tokens_output=tokens_output,
                    cost_usd=cost_usd,
                    latency_ms=latency_ms,
                )

                return

            except (httpx.TimeoutException, httpx.ConnectError, APITimeoutError) as e:
                if attempt < MAX_RETRIES:
                    await self._backoff(attempt)
                else:
                    latency_ms = int((time.perf_counter() - start_time) * 1000)
                    await self._emit_cost_record(
                        operation_type=operation_type,
                        wiki_id=wiki_id,
                        source_id=source_id,
                        job_id=job_id,
                        model=model,
                        tokens_input=0,
                        tokens_output=0,
                        cost_usd=0.0,
                        latency_ms=latency_ms,
                    )
                    raise LLMUnavailableError(
                        "LLM API unavailable during streaming"
                    ) from e

            except (httpx.HTTPStatusError, APIStatusError) as e:
                should_retry = False
                status_code = (
                    e.response.status_code
                    if isinstance(e, httpx.HTTPStatusError)
                    else e.status_code
                )
                if status_code in RETRYABLE_STATUS_CODES:
                    should_retry = True

                if should_retry and attempt < MAX_RETRIES:
                    await self._backoff(attempt)
                else:
                    latency_ms = int((time.perf_counter() - start_time) * 1000)
                    await self._emit_cost_record(
                        operation_type=operation_type,
                        wiki_id=wiki_id,
                        source_id=source_id,
                        job_id=job_id,
                        model=model,
                        tokens_input=0,
                        tokens_output=0,
                        cost_usd=0.0,
                        latency_ms=latency_ms,
                    )
                    raise LLMUnavailableError(
                        "LLM API unavailable during streaming"
                    ) from e

            except (httpx.HTTPError, APIError) as e:
                latency_ms = int((time.perf_counter() - start_time) * 1000)
                await self._emit_cost_record(
                    operation_type=operation_type,
                    wiki_id=wiki_id,
                    source_id=source_id,
                    job_id=job_id,
                    model=model,
                    tokens_input=0,
                    tokens_output=0,
                    cost_usd=0.0,
                    latency_ms=latency_ms,
                )
                raise LLMGenerationError(
                    f"LLM API error during streaming: {e}"
                ) from e

        latency_ms = int((time.perf_counter() - start_time) * 1000)
        await self._emit_cost_record(
            operation_type=operation_type,
            wiki_id=wiki_id,
            source_id=source_id,
            job_id=job_id,
            model=model,
            tokens_input=0,
            tokens_output=0,
            cost_usd=0.0,
            latency_ms=latency_ms,
        )
        raise LLMUnavailableError("Streaming failed after all retries")

    async def _backoff(self, attempt: int) -> None:
        """Exponential backoff: 1s, 2s, 4s."""
        delay = BASE_BACKOFF_SECONDS * (2 ** attempt)
        await asyncio.sleep(delay)

    async def _emit_cost_record(
        self,
        operation_type: str,
        wiki_id: str | None,
        source_id: str | None,
        job_id: str | None,
        model: str,
        tokens_input: int,
        tokens_output: int,
        cost_usd: float,
        latency_ms: int,
    ) -> None:
        """Emit cost record via callback if registered."""
        if self._cost_callback is not None:
            from datetime import datetime, timezone

            record = CostRecord(
                timestamp=datetime.now(timezone.utc).isoformat(),
                operation_type=operation_type,
                wiki_id=wiki_id,
                source_id=source_id,
                job_id=job_id,
                model=model,
                tokens_input=tokens_input,
                tokens_output=tokens_output,
                cost_usd=cost_usd,
                latency_ms=latency_ms,
            )
            try:
                if asyncio.iscoroutinefunction(self._cost_callback):
                    await self._cost_callback(record)
                else:
                    self._cost_callback(record)
            except Exception:
                # Cost callback errors must not break LLM calls
                pass

    def calculate_cost(self, model: str, tokens_input: int, tokens_output: int) -> float:
        """Calculate USD cost based on model pricing.

        Args:
            model: Model identifier.
            tokens_input: Number of input tokens.
            tokens_output: Number of output tokens.

        Returns:
            Cost in USD.
        """
        pricing = self.pricing.get(
            model,
            DEFAULT_PRICING.get(
                self.default_model, {"input": 3.0, "output": 15.0}
            ),
        )
        input_cost = (tokens_input / 1_000_000) * pricing["input"]
        output_cost = (tokens_output / 1_000_000) * pricing["output"]
        return round(input_cost + output_cost, 6)

    async def close(self) -> None:
        """Close the LLM client."""
        if self._openai:
            await self._openai.close()
        elif self._client:
            await self._client.close()


class LLMGenerationError(Exception):
    """Raised when LLM generation fails with a non-retryable error."""


class LLMUnavailableError(Exception):
    """Raised when LLM API is unavailable after all retries.

    Callers should degrade gracefully:
    - Ingest/Lint: return failed status
    - Query/Chat: return "LLM service temporarily unavailable"
    """
