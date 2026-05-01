"""LLM module — pure-technical layer for Anthropic API interaction.

This module contains:
- gateway: LLM API caller with retry logic
- models: Response/usage data models
- pricing: Cost calculation functions
- tools: Bash execution, skill registry, tool-use loop executor

Business code should use LLMClient (in llm_wiki.llm_client) for
cost tracking and business context; direct gateway usage is allowed
when cost tracking is not needed.
"""

from llm_wiki.llm.gateway import LLMGateway, LLMGenerationError, LLMUnavailableError
from llm_wiki.llm.models import LLMResponse, ToolCall, Usage
from llm_wiki.llm.pricing import DEFAULT_PRICING, calculate_cost

__all__ = [
    "LLMGateway",
    "LLMResponse",
    "LLMGenerationError",
    "LLMUnavailableError",
    "Usage",
    "ToolCall",
    "calculate_cost",
    "DEFAULT_PRICING",
]
