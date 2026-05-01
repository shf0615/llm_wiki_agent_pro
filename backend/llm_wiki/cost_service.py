"""CostService - LLM call cost tracking, budget monitoring, and alerting."""

from __future__ import annotations

import json
import os
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import yaml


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


@dataclass
class BudgetConfig:
    """Budget configuration from config.yaml."""

    monthly_limit_usd: float
    alert_threshold_percent: float = 80.0
    hard_stop_percent: float = 100.0


@dataclass
class BudgetStatus:
    """Current budget status with actionable information."""

    status: str  # normal | warning | exceeded | strict
    current_usage_usd: float
    monthly_limit_usd: float
    usage_percent: float
    allowed_operations: list[str]  # operation types that are allowed
    blocked_operations: list[str]  # operation types that are blocked
    message: str


@dataclass
class CostSummary:
    """Monthly cost summary for API response."""

    month: str  # YYYY-MM
    total_cost_usd: float
    total_tokens_input: int
    total_tokens_output: int
    budget_limit: float | None
    budget_usage_percent: float
    by_wiki: list[dict[str, Any]]
    by_operation: list[dict[str, Any]]
    status: str  # normal | warning | exceeded | strict


# Operations categorized by necessity for budget control
NECESSARY_OPS = {"query", "chat"}
NON_NECESSARY_OPS = {"ingest", "lint", "intent"}
ALL_OPS = NECESSARY_OPS | NON_NECESSARY_OPS


class CostService:
    """Service for tracking LLM costs and enforcing budget limits.

    Responsibilities:
    - Append cost records to cost-log.jsonl
    - Read and aggregate cost records for monthly summaries
    - Track budget usage against config.yaml settings
    - Enforce budget thresholds (80% warning, 100% hard stop, 120% strict)
    """

    def __init__(self, data_dir: str | Path) -> None:
        """Initialize CostService.

        Args:
            data_dir: Path to the data directory containing cost-log.jsonl and config.yaml.
        """
        self.data_dir = Path(data_dir)
        self.cost_log_path = self.data_dir / "cost-log.jsonl"
        self.config_path = self.data_dir / "config.yaml"

    async def record_cost(self, record: CostRecord) -> None:
        """Append a cost record to cost-log.jsonl.

        This must be called after every LLM call, regardless of success or failure.
        """
        self.data_dir.mkdir(parents=True, exist_ok=True)

        record_dict = {
            "timestamp": record.timestamp,
            "operation_type": record.operation_type,
            "wiki_id": record.wiki_id,
            "source_id": record.source_id,
            "job_id": record.job_id,
            "model": record.model,
            "tokens_input": record.tokens_input,
            "tokens_output": record.tokens_output,
            "cost_usd": record.cost_usd,
            "latency_ms": record.latency_ms,
        }

        # Append directly to the log file with flush and fsync for durability
        with open(self.cost_log_path, "a", encoding="utf-8") as f:
            f.write(json.dumps(record_dict, ensure_ascii=False) + "\n")
            f.flush()
            os.fsync(f.fileno())

    def read_monthly_costs(
        self, year_month: str | None = None
    ) -> tuple[list[CostRecord], BudgetConfig]:
        """Read cost records for a given month and current budget config.

        Args:
            year_month: Month in YYYY-MM format. Defaults to current month.

        Returns:
            Tuple of (list of CostRecord for the month, BudgetConfig).
        """
        if year_month is None:
            year_month = datetime.now(timezone.utc).strftime("%Y-%m")

        budget_config = self._load_budget_config()
        records = []

        if not self.cost_log_path.exists():
            return records, budget_config

        with open(self.cost_log_path, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    data = json.loads(line)
                    # Filter by month
                    ts = data.get("timestamp", "")
                    if not ts.startswith(year_month):
                        continue

                    records.append(
                        CostRecord(
                            timestamp=ts,
                            operation_type=data.get("operation_type", "unknown"),
                            wiki_id=data.get("wiki_id"),
                            source_id=data.get("source_id"),
                            job_id=data.get("job_id"),
                            model=data.get("model", "unknown"),
                            tokens_input=data.get("tokens_input", 0),
                            tokens_output=data.get("tokens_output", 0),
                            cost_usd=data.get("cost_usd", 0.0),
                            latency_ms=data.get("latency_ms", 0),
                        )
                    )
                except (json.JSONDecodeError, KeyError, TypeError):
                    # Skip malformed lines
                    continue

        return records, budget_config

    def get_summary(self, year_month: str | None = None) -> CostSummary:
        """Get cost summary for a given month.

        Args:
            year_month: Month in YYYY-MM format. Defaults to current month.

        Returns:
            CostSummary with aggregated statistics.
        """
        records, budget_config = self.read_monthly_costs(year_month)

        total_cost = sum(r.cost_usd for r in records)
        total_tokens_input = sum(r.tokens_input for r in records)
        total_tokens_output = sum(r.tokens_output for r in records)

        # Aggregate by wiki
        wiki_costs: dict[str, float] = defaultdict(float)
        wiki_tokens: dict[str, dict[str, int]] = defaultdict(lambda: {"input": 0, "output": 0})
        for r in records:
            if r.wiki_id:
                wiki_costs[r.wiki_id] += r.cost_usd
                wiki_tokens[r.wiki_id]["input"] += r.tokens_input
                wiki_tokens[r.wiki_id]["output"] += r.tokens_output

        by_wiki = [
            {
                "wiki_id": wid,
                "cost_usd": round(cost, 6),
                "tokens_input": wiki_tokens[wid]["input"],
                "tokens_output": wiki_tokens[wid]["output"],
            }
            for wid, cost in sorted(wiki_costs.items(), key=lambda x: x[1], reverse=True)
        ]

        # Aggregate by operation type
        op_costs: dict[str, float] = defaultdict(float)
        op_tokens: dict[str, dict[str, int]] = defaultdict(lambda: {"input": 0, "output": 0})
        for r in records:
            op_costs[r.operation_type] += r.cost_usd
            op_tokens[r.operation_type]["input"] += r.tokens_input
            op_tokens[r.operation_type]["output"] += r.tokens_output

        by_operation = [
            {
                "operation_type": op,
                "cost_usd": round(cost, 6),
                "tokens_input": op_tokens[op]["input"],
                "tokens_output": op_tokens[op]["output"],
            }
            for op, cost in sorted(op_costs.items(), key=lambda x: x[1], reverse=True)
        ]

        # Calculate budget status
        limit = budget_config.monthly_limit_usd
        if limit <= 0:
            usage_percent = 0.0
            status = "normal"
        else:
            usage_percent = (total_cost / limit) * 100
            if usage_percent >= 120:
                status = "strict"
            elif usage_percent >= 100:
                status = "exceeded"
            elif usage_percent >= budget_config.alert_threshold_percent:
                status = "warning"
            else:
                status = "normal"

        return CostSummary(
            month=year_month or datetime.now(timezone.utc).strftime("%Y-%m"),
            total_cost_usd=round(total_cost, 6),
            total_tokens_input=total_tokens_input,
            total_tokens_output=total_tokens_output,
            budget_limit=limit if limit > 0 else None,
            budget_usage_percent=round(usage_percent, 2),
            by_wiki=by_wiki,
            by_operation=by_operation,
            status=status,
        )

    def check_budget(self) -> BudgetStatus:
        """Check current budget status and determine allowed operations.

        Returns:
            BudgetStatus with current state and operation permissions.
        """
        summary = self.get_summary()
        budget_config = self._load_budget_config()
        limit = budget_config.monthly_limit_usd

        if limit <= 0:
            # No budget limit set = unlimited
            return BudgetStatus(
                status="normal",
                current_usage_usd=summary.total_cost_usd,
                monthly_limit_usd=0.0,
                usage_percent=0.0,
                allowed_operations=list(ALL_OPS),
                blocked_operations=[],
                message="No budget limit set",
            )

        usage_percent = summary.budget_usage_percent

        if usage_percent >= 120:
            return BudgetStatus(
                status="strict",
                current_usage_usd=summary.total_cost_usd,
                monthly_limit_usd=limit,
                usage_percent=usage_percent,
                allowed_operations=list(NECESSARY_OPS),
                blocked_operations=list(NON_NECESSARY_OPS),
                message="Budget strictly limited: only Query and Chat are allowed",
            )
        elif usage_percent >= 100:
            return BudgetStatus(
                status="exceeded",
                current_usage_usd=summary.total_cost_usd,
                monthly_limit_usd=limit,
                usage_percent=usage_percent,
                allowed_operations=list(NECESSARY_OPS | {"ingest"}),
                blocked_operations=list({"lint", "intent"}),
                message="Budget exceeded: non-essential LLM calls paused",
            )
        elif usage_percent >= budget_config.alert_threshold_percent:
            return BudgetStatus(
                status="warning",
                current_usage_usd=summary.total_cost_usd,
                monthly_limit_usd=limit,
                usage_percent=usage_percent,
                allowed_operations=list(ALL_OPS),
                blocked_operations=[],
                message=f"Budget warning: {usage_percent:.1f}% of monthly limit used",
            )
        else:
            return BudgetStatus(
                status="normal",
                current_usage_usd=summary.total_cost_usd,
                monthly_limit_usd=limit,
                usage_percent=usage_percent,
                allowed_operations=list(ALL_OPS),
                blocked_operations=[],
                message="Budget normal",
            )

    def is_operation_allowed(self, operation_type: str) -> bool:
        """Check if a specific operation is allowed under current budget.

        Args:
            operation_type: Type of operation (ingest, query, lint, chat, intent).

        Returns:
            True if the operation is allowed.
        """
        status = self.check_budget()
        return operation_type in status.allowed_operations

    def _load_budget_config(self) -> BudgetConfig:
        """Load budget configuration from config.yaml.

        Returns:
            BudgetConfig with defaults if file doesn't exist or is malformed.
        """
        defaults = BudgetConfig(
            monthly_limit_usd=0.0,  # 0 = unlimited
            alert_threshold_percent=80.0,
            hard_stop_percent=100.0,
        )

        if not self.config_path.exists():
            return defaults

        try:
            with open(self.config_path, "r", encoding="utf-8") as f:
                config = yaml.safe_load(f) or {}

            budget_section = config.get("budget", {})
            return BudgetConfig(
                monthly_limit_usd=float(
                    budget_section.get("monthly_limit_usd", defaults.monthly_limit_usd)
                ),
                alert_threshold_percent=float(
                    budget_section.get(
                        "alert_threshold_percent", defaults.alert_threshold_percent
                    )
                ),
                hard_stop_percent=float(
                    budget_section.get("hard_stop_percent", defaults.hard_stop_percent)
                ),
            )
        except (yaml.YAMLError, TypeError, ValueError):
            return defaults

    def update_budget_config(self, config: BudgetConfig) -> None:
        """Update budget configuration in config.yaml.

        Args:
            config: New budget configuration.
        """
        self.data_dir.mkdir(parents=True, exist_ok=True)

        existing_config: dict[str, Any] = {}
        if self.config_path.exists():
            try:
                with open(self.config_path, "r", encoding="utf-8") as f:
                    existing_config = yaml.safe_load(f) or {}
            except yaml.YAMLError:
                existing_config = {}

        existing_config["budget"] = {
            "monthly_limit_usd": config.monthly_limit_usd,
            "alert_threshold_percent": config.alert_threshold_percent,
            "hard_stop_percent": config.hard_stop_percent,
        }

        # Atomic write
        temp_path = self.config_path.with_suffix(".tmp")
        with open(temp_path, "w", encoding="utf-8") as f:
            yaml.dump(existing_config, f, default_flow_style=False, allow_unicode=True)
            f.flush()
            os.fsync(f.fileno())

        os.replace(temp_path, self.config_path)
