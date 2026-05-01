"""Business-aware LLM client — wraps the pure gateway with cost tracking.

This is the adapter layer between the technical LLM gateway and business code.
It preserves the convenience of automatic cost tracking while keeping the
pure gateway (llm_wiki.llm) free of business logic.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from datetime import datetime, timezone
from typing import Any

from llm_wiki.cost_service import CostRecord, CostService
from llm_wiki.llm import LLMGateway
from llm_wiki.llm.models import LLMResponse
from llm_wiki.llm.pricing import calculate_cost


class LLMClient:
    """Business-aware LLM client with automatic cost tracking.

    Interface is intentionally close to the old LLMGateway so that
    call-sites require minimal changes during the refactor.

    Differences from pure LLMGateway:
    - Accepts business context params (operation_type, wiki_id, etc.)
    - Automatically records CostRecord after each non-streaming call
    - Delegates all technical work to LLMGateway
    """

    def __init__(
        self,
        gateway: LLMGateway,
        cost_service: CostService,
        budget_model: str = "claude-haiku-4-5",
    ) -> None:
        self._gateway = gateway
        self._cost_service = cost_service
        self.budget_model = budget_model

    @property
    def default_model(self) -> str:
        return self._gateway.default_model

    async def generate(
        self,
        messages: list[dict[str, Any]],
        model: str | None = None,
        system: str | None = None,
        stream: bool = False,
        max_tokens: int = 4096,
        temperature: float = 0.7,
        tools: list[dict[str, Any]] | None = None,
        operation_type: str = "query",
        wiki_id: str | None = None,
        source_id: str | None = None,
        job_id: str | None = None,
    ) -> LLMResponse | AsyncIterator[str]:
        """Generate text with automatic cost tracking.

        Args match LLMGateway.generate plus business context params.
        """
        selected_model = model or self.default_model
        effective_system = system or ""

        # Historical behaviour: inject wiki context into system prompt
        if wiki_id and effective_system:
            effective_system = (
                f"{effective_system}\n\n[Schema context for wiki {wiki_id}]"
            )

        response = await self._gateway.generate(
            messages=messages,
            model=selected_model,
            system=effective_system,
            stream=stream,
            max_tokens=max_tokens,
            temperature=temperature,
            tools=tools,
        )

        # Cost tracking (non-streaming only; streaming is fire-and-forget)
        if not stream and isinstance(response, LLMResponse):
            cost = calculate_cost(
                response.model,
                response.usage.tokens_input,
                response.usage.tokens_output,
            )
            record = CostRecord(
                timestamp=datetime.now(timezone.utc).isoformat(),
                operation_type=operation_type,
                wiki_id=wiki_id,
                source_id=source_id,
                job_id=job_id,
                model=response.model,
                tokens_input=response.usage.tokens_input,
                tokens_output=response.usage.tokens_output,
                cost_usd=cost,
                latency_ms=response.latency_ms,
            )
            await self._cost_service.record_cost(record)

        return response

    async def close(self) -> None:
        """Close the underlying LLM client."""
        await self._gateway.close()
