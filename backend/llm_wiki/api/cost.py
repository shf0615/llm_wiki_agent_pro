"""Cost API router - Budget tracking and cost management endpoints."""

from __future__ import annotations
from pathlib import Path

from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from llm_wiki.cost_service import BudgetConfig, CostService

router = APIRouter(prefix="/api/costs", tags=["costs"])


# ---------------------------------------------------------------------------
# Pydantic models for request/response
# ---------------------------------------------------------------------------


class BudgetResponse(BaseModel):
    limit: float = Field(..., description="Monthly budget limit in USD")
    alert_threshold: float = Field(..., description="Alert threshold percentage")
    current_usage: float = Field(..., description="Current month usage in USD")
    status: str = Field(..., description="Budget status: normal | warning | exceeded | strict")
    allowed_operations: list[str] = Field(..., description="Allowed operation types")
    blocked_operations: list[str] = Field(..., description="Blocked operation types")


class CostSummaryResponse(BaseModel):
    month: str = Field(..., description="Month in YYYY-MM format")
    total_cost_usd: float = Field(..., description="Total cost in USD")
    total_tokens_input: int = Field(..., description="Total input tokens")
    total_tokens_output: int = Field(..., description="Total output tokens")
    budget_limit: float | None = Field(None, description="Budget limit in USD")
    budget_usage_percent: float = Field(..., description="Budget usage percentage")
    by_wiki: list[dict[str, Any]] = Field(..., description="Cost breakdown by wiki")
    by_operation: list[dict[str, Any]] = Field(..., description="Cost breakdown by operation type")
    status: str = Field(..., description="Budget status: normal | warning | exceeded | strict")


class BudgetUpdateRequest(BaseModel):
    limit: float = Field(..., ge=0, description="Monthly budget limit in USD (0 = unlimited)")
    alert_threshold: float = Field(80.0, ge=0, le=100, description="Alert threshold percentage")


# ---------------------------------------------------------------------------
# Dependency injection helper
# ---------------------------------------------------------------------------

def get_cost_service() -> CostService:
    """Get CostService instance.

    In production, this should be replaced with proper dependency injection
    that shares the same CostService instance across the application.
    """
    import os

    data_dir = os.environ.get("LLM_WIKI_DATA_DIR", str(Path(__file__).resolve().parents[3] / "data"))
    return CostService(data_dir)


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------


@router.get("/summary", response_model=CostSummaryResponse)
async def get_cost_summary(month: str | None = None) -> CostSummaryResponse:
    """Get monthly cost summary.

    Returns cumulative cost, token usage, budget usage percentage,
    and breakdowns by wiki and operation type.
    """
    service = get_cost_service()
    summary = service.get_summary(year_month=month)

    return CostSummaryResponse(
        month=summary.month,
        total_cost_usd=summary.total_cost_usd,
        total_tokens_input=summary.total_tokens_input,
        total_tokens_output=summary.total_tokens_output,
        budget_limit=summary.budget_limit,
        budget_usage_percent=summary.budget_usage_percent,
        by_wiki=summary.by_wiki,
        by_operation=summary.by_operation,
        status=summary.status,
    )


@router.get("/budget", response_model=BudgetResponse)
async def get_budget() -> BudgetResponse:
    """Get current budget configuration and usage status.

    Returns budget limit, current usage, and allowed/blocked operations.
    """
    service = get_cost_service()
    status = service.check_budget()

    return BudgetResponse(
        limit=status.monthly_limit_usd,
        alert_threshold=service._load_budget_config().alert_threshold_percent,
        current_usage=status.usage_percent,
        status=status.status,
        allowed_operations=status.allowed_operations,
        blocked_operations=status.blocked_operations,
    )


@router.put("/budget", response_model=BudgetResponse)
async def update_budget(request: BudgetUpdateRequest) -> BudgetResponse:
    """Set monthly budget limit and alert threshold.

    Args:
        request: Budget configuration update.

    Returns:
        Updated budget status.
    """
    service = get_cost_service()

    config = BudgetConfig(
        monthly_limit_usd=request.limit,
        alert_threshold_percent=request.alert_threshold,
        hard_stop_percent=100.0,
    )
    service.update_budget_config(config)

    # Return updated status
    status = service.check_budget()
    return BudgetResponse(
        limit=status.monthly_limit_usd,
        alert_threshold=config.alert_threshold_percent,
        current_usage=status.usage_percent,
        status=status.status,
        allowed_operations=status.allowed_operations,
        blocked_operations=status.blocked_operations,
    )
