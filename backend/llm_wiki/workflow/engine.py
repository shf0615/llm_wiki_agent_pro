"""Workflow engine —— 状态机、任务队列、checkpoint 持久化、中断恢复.

参照架构文档 §3.2 WorkflowEngine 职责 + §6.2 状态机 + §10.2.1 job checkpoint 格式 + §10.4 编码规范.
"""

from __future__ import annotations

import asyncio
import logging
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

import yaml

from llm_wiki.models import JobCheckpoint


# ---------------------------------------------------------------------------
# 数据类
# ---------------------------------------------------------------------------


@dataclass
class WorkflowContext:
    """工作流上下文 —— 在步骤间传递的数据."""

    job_id: str
    wiki_id: str
    wiki_path: Path
    data: dict = field(default_factory=dict)


@dataclass
class StepResult:
    """步骤执行结果."""

    status: str  # 'done' | 'failed'
    result: dict | None = None
    error: str | None = None


@dataclass
class JobResult:
    """工作流最终执行结果."""

    job_id: str
    status: str  # 'done' | 'failed'
    wiki_id: str
    workflow_type: str
    step_results: list[dict]
    error: str | None = None


# ---------------------------------------------------------------------------
# 步骤基类
# ---------------------------------------------------------------------------


class WorkflowStep:
    """工作流步骤基类.

    子类必须实现 `execute` 方法。
    对于非幂等步骤（如文件写入），子类应设置 `idempotent = False`
    并在 `execute` 中检查输出是否已存在，避免重复执行。
    """

    name: str = "unnamed-step"
    max_retries: int = 3
    idempotent: bool = True  # 默认幂等；非幂等步骤需设为 False

    def __init__(self) -> None:
        self.retry_count: int = 0

    async def execute(self, context: WorkflowContext) -> StepResult:
        """执行步骤，返回结果或抛出异常."""
        raise NotImplementedError

    def check_output_exists(self, context: WorkflowContext) -> bool:
        """检查该步骤的输出是否已存在（用于非幂等步骤的恢复检查）.

        子类可覆盖此方法。返回 True 表示输出已存在，可跳过执行。
        """
        return False


# ---------------------------------------------------------------------------
# 工作流引擎
# ---------------------------------------------------------------------------


class WorkflowEngine:
    """工作流引擎 —— 支持中断恢复、指数退避重试、checkpoint 持久化."""

    # 状态机合法流转
    VALID_TRANSITIONS: dict[str, tuple[str, ...]] = {
        "planning": ("drafting", "failed"),
        "drafting": ("pending_review", "failed"),
        "pending_review": ("committing", "failed"),
        "committing": ("done", "failed"),
        "done": (),
        "failed": (),
    }

    # 状态机顺序（用于自动推进状态）
    STATE_ORDER = ["planning", "drafting", "pending_review", "committing", "done"]

    def __init__(self, data_dir: Path) -> None:
        self.data_dir = Path(data_dir)
        self.jobs_dir = self.data_dir / "jobs"
        self._lock = asyncio.Lock()
        self._bg_tasks: set[asyncio.Task] = set()

    # ------------------------------------------------------------------ #
    #  公共 API
    # ------------------------------------------------------------------ #

    async def run_workflow(
        self,
        workflow_type: str,
        wiki_id: str,
        steps: list[WorkflowStep],
        initial_data: dict,
        wiki_path: Path | None = None,
        background: bool = False,
    ) -> JobResult:
        """运行工作流，支持中断恢复.

        Args:
            workflow_type: 'ingest' | 'query' | 'lint'
            wiki_id: wiki slug
            steps: 工作流步骤列表
            initial_data: 初始上下文数据
            wiki_path: wiki 根目录路径（可选，默认从 wikis/{wiki_id} 推断）
            background: 为 True 时在后台异步执行，立即返回 planning 状态的 JobResult

        Returns:
            JobResult
        """
        if wiki_path is None:
            wiki_path = self.data_dir / "wikis" / wiki_id

        job_id = str(uuid.uuid4())
        now = datetime.now(timezone.utc)

        checkpoint = JobCheckpoint(
            id=job_id,
            type=workflow_type,
            wiki_id=wiki_id,
            source_ids=initial_data.get("source_ids", []),
            status="planning",
            current_step=0,
            total_steps=len(steps),
            step_results=[],
            created_at=now,
            updated_at=now,
        )

        context = WorkflowContext(
            job_id=job_id,
            wiki_id=wiki_id,
            wiki_path=wiki_path,
            data=initial_data.copy(),
        )

        # 保存初始 checkpoint
        self._save_checkpoint(checkpoint)

        if background:
            task = asyncio.create_task(
                self._execute_steps_bg(checkpoint, steps, context),
            )
            self._bg_tasks.add(task)
            task.add_done_callback(self._bg_tasks.discard)
            return JobResult(
                job_id=job_id,
                status="planning",
                wiki_id=wiki_id,
                workflow_type=workflow_type,
                step_results=[],
                error=None,
            )

        return await self._execute_steps(checkpoint, steps, context)

    def list_jobs(
        self,
        wiki_id: str | None = None,
        status: str | None = None,
    ) -> list[JobCheckpoint]:
        """列出工作流任务.

        Args:
            wiki_id: 过滤指定 wiki
            status: 过滤指定状态

        Returns:
            JobCheckpoint 列表（按创建时间倒序）
        """
        results: list[JobCheckpoint] = []
        if not self.jobs_dir.exists():
            return results

        for f in sorted(self.jobs_dir.iterdir(), key=lambda p: p.name, reverse=True):
            if f.is_file() and f.suffix == ".yaml":
                try:
                    cp = self._load_checkpoint_from_file(f)
                    if cp is None:
                        continue
                    if wiki_id and cp.wiki_id != wiki_id:
                        continue
                    if status and cp.status != status:
                        continue
                    results.append(cp)
                except Exception:
                    continue

        return results

    def get_job_status(self, job_id: str) -> JobCheckpoint | None:
        """获取任务状态."""
        return self._load_checkpoint(job_id)

    async def resume_all(self, steps_factory: dict[str, list[WorkflowStep]]) -> list[JobResult]:
        """进程启动时扫描 jobs 目录，恢复所有 `in_progress` 的 job.

        Args:
            steps_factory: {workflow_type: [WorkflowStep, ...]} —— 各工作流类型的步骤工厂

        Returns:
            恢复执行的 JobResult 列表
        """
        in_progress_statuses = {"planning", "drafting", "pending_review", "committing"}
        results: list[JobResult] = []

        for cp in self.list_jobs():
            if cp.status in in_progress_statuses:
                steps = steps_factory.get(cp.type)
                if not steps:
                    continue
                wiki_path = self.data_dir / "wikis" / cp.wiki_id
                context = WorkflowContext(
                    job_id=cp.id,
                    wiki_id=cp.wiki_id,
                    wiki_path=wiki_path,
                    data=self._rebuild_context_data(cp),
                )
                result = await self._resume_workflow(cp, steps, context)
                results.append(result)

        return results

    # ------------------------------------------------------------------ #
    #  核心执行逻辑
    # ------------------------------------------------------------------ #

    async def _execute_steps(
        self,
        checkpoint: JobCheckpoint,
        steps: list[WorkflowStep],
        context: WorkflowContext,
    ) -> JobResult:
        """执行步骤序列（含重试、checkpoint、状态机推进）."""
        job_id = checkpoint.id
        workflow_type = checkpoint.type

        for step_idx in range(checkpoint.current_step, len(steps)):
            step = steps[step_idx]
            step_result = await self._run_step_with_retry(step, context)

            # 更新 checkpoint
            checkpoint.step_results.append({
                "step": step_idx,
                "name": step.name,
                "status": step_result.status,
                "retry_count": step.retry_count,
                "result": step_result.result,
                "error": step_result.error,
            })
            checkpoint.current_step = step_idx + 1

            # 更新状态机
            next_status = self._next_state(checkpoint.status)
            if next_status:
                checkpoint.status = next_status

            checkpoint.updated_at = datetime.now(timezone.utc)
            self._save_checkpoint(checkpoint)

            if step_result.status == "failed":
                checkpoint.status = "failed"
                checkpoint.updated_at = datetime.now(timezone.utc)
                self._save_checkpoint(checkpoint)
                return JobResult(
                    job_id=job_id,
                    status="failed",
                    wiki_id=checkpoint.wiki_id,
                    workflow_type=workflow_type,
                    step_results=checkpoint.step_results,
                    error=step_result.error,
                )

            # 将步骤结果合并到上下文，供后续步骤使用
            if step_result.result:
                context.data.update(step_result.result)

        # 全部步骤完成
        if checkpoint.status != "failed":
            checkpoint.status = "done"
        checkpoint.updated_at = datetime.now(timezone.utc)
        self._save_checkpoint(checkpoint)

        return JobResult(
            job_id=job_id,
            status=checkpoint.status,
            wiki_id=checkpoint.wiki_id,
            workflow_type=workflow_type,
            step_results=checkpoint.step_results,
            error=None,
        )

    async def _execute_steps_bg(
        self,
        checkpoint: JobCheckpoint,
        steps: list[WorkflowStep],
        context: WorkflowContext,
    ) -> None:
        """后台执行步骤，捕获并记录异常."""
        logger = logging.getLogger("llm_wiki.workflow")
        try:
            await self._execute_steps(checkpoint, steps, context)
        except asyncio.CancelledError:
            logger.warning("Job %s cancelled", checkpoint.id)
            raise
        except Exception as exc:
            logger.exception("Job %s failed with unhandled exception: %s", checkpoint.id, exc)
            checkpoint.status = "failed"
            checkpoint.updated_at = datetime.now(timezone.utc)
            self._save_checkpoint(checkpoint)

    async def _run_step_with_retry(
        self,
        step: WorkflowStep,
        context: WorkflowContext,
    ) -> StepResult:
        """执行单个步骤，支持指数退避重试.

        重试策略：1s → 2s → 4s（指数退避）
        达到 max_retries 后标记失败。
        """
        last_error: str | None = None

        for attempt in range(step.max_retries + 1):
            try:
                result = await step.execute(context)
                if result.status == "done":
                    step.retry_count = attempt
                    return result
                else:
                    last_error = result.error or "Step returned failed status"
            except Exception as exc:
                last_error = f"{type(exc).__name__}: {exc}"

            if attempt < step.max_retries:
                delay = 2 ** attempt  # 1s, 2s, 4s
                await asyncio.sleep(delay)

        step.retry_count = step.max_retries
        return StepResult(status="failed", error=last_error)

    async def _resume_workflow(
        self,
        checkpoint: JobCheckpoint,
        steps: list[WorkflowStep],
        context: WorkflowContext,
    ) -> JobResult:
        """从中断点恢复工作流."""
        current_step_idx = checkpoint.current_step

        if current_step_idx >= len(steps):
            # 所有步骤已执行完，但状态未标记为 done（异常中断）
            checkpoint.status = "done"
            checkpoint.updated_at = datetime.now(timezone.utc)
            self._save_checkpoint(checkpoint)
            return JobResult(
                job_id=checkpoint.id,
                status="done",
                wiki_id=checkpoint.wiki_id,
                workflow_type=checkpoint.type,
                step_results=checkpoint.step_results,
                error=None,
            )

        step = steps[current_step_idx]

        # 检查 retry_count
        last_step_result = checkpoint.step_results[-1] if checkpoint.step_results else None
        retry_count = last_step_result["retry_count"] if last_step_result else 0

        if retry_count >= step.max_retries:
            checkpoint.status = "failed"
            checkpoint.updated_at = datetime.now(timezone.utc)
            self._save_checkpoint(checkpoint)
            return JobResult(
                job_id=checkpoint.id,
                status="failed",
                wiki_id=checkpoint.wiki_id,
                workflow_type=checkpoint.type,
                step_results=checkpoint.step_results,
                error=f"Step '{step.name}' exceeded max retries ({step.max_retries})",
            )

        # 非幂等步骤：检查输出是否已存在
        if not step.idempotent:
            if step.check_output_exists(context):
                # 输出已存在，跳过此步骤，标记为 done
                checkpoint.step_results.append({
                    "step": current_step_idx,
                    "name": step.name,
                    "status": "done",
                    "retry_count": retry_count,
                    "result": {"skipped": True, "reason": "output_already_exists"},
                    "error": None,
                })
                checkpoint.current_step = current_step_idx + 1
                next_status = self._next_state(checkpoint.status)
                if next_status:
                    checkpoint.status = next_status
                checkpoint.updated_at = datetime.now(timezone.utc)
                self._save_checkpoint(checkpoint)
                # 继续执行后续步骤
                return await self._execute_steps(checkpoint, steps, context)

        # 恢复执行：从当前步骤开始
        return await self._execute_steps(checkpoint, steps, context)

    # ------------------------------------------------------------------ #
    #  Checkpoint 持久化
    # ------------------------------------------------------------------ #

    def _save_checkpoint(self, checkpoint: JobCheckpoint) -> None:
        """保存 checkpoint 到 jobs/{job_id}.yaml."""
        self.jobs_dir.mkdir(parents=True, exist_ok=True)
        file_path = self.jobs_dir / f"{checkpoint.id}.yaml"

        data = {
            "id": checkpoint.id,
            "type": checkpoint.type,
            "wiki_id": checkpoint.wiki_id,
            "source_ids": checkpoint.source_ids,
            "status": checkpoint.status,
            "current_step": checkpoint.current_step,
            "total_steps": checkpoint.total_steps,
            "step_results": checkpoint.step_results,
            "created_at": checkpoint.created_at.isoformat() if checkpoint.created_at else None,
            "updated_at": checkpoint.updated_at.isoformat() if checkpoint.updated_at else None,
        }

        # 原子写入
        temp_path = file_path.with_suffix(".tmp")
        try:
            temp_path.write_text(yaml.safe_dump(data, allow_unicode=True, sort_keys=False), encoding="utf-8")
            temp_path.replace(file_path)
        except Exception:
            if temp_path.exists():
                temp_path.unlink()
            raise

    def _load_checkpoint(self, job_id: str) -> JobCheckpoint | None:
        """加载 checkpoint."""
        file_path = self.jobs_dir / f"{job_id}.yaml"
        return self._load_checkpoint_from_file(file_path)

    def _load_checkpoint_from_file(self, file_path: Path) -> JobCheckpoint | None:
        """从文件加载 checkpoint."""
        if not file_path.exists():
            return None

        try:
            data = yaml.safe_load(file_path.read_text(encoding="utf-8")) or {}
        except Exception:
            return None

        return JobCheckpoint(
            id=data.get("id", file_path.stem),
            type=data.get("type", "unknown"),
            wiki_id=data.get("wiki_id", ""),
            source_ids=data.get("source_ids", []),
            status=data.get("status", "failed"),
            current_step=data.get("current_step", 0),
            total_steps=data.get("total_steps", 0),
            step_results=data.get("step_results", []),
            created_at=_parse_iso(data.get("created_at")),
            updated_at=_parse_iso(data.get("updated_at")),
        )

    # ------------------------------------------------------------------ #
    #  辅助方法
    # ------------------------------------------------------------------ #

    def _next_state(self, current: str) -> str | None:
        """根据当前状态返回下一个状态."""
        try:
            idx = self.STATE_ORDER.index(current)
            if idx + 1 < len(self.STATE_ORDER):
                return self.STATE_ORDER[idx + 1]
        except ValueError:
            pass
        return None

    def _rebuild_context_data(self, checkpoint: JobCheckpoint) -> dict:
        """从 checkpoint 重建上下文数据."""
        data: dict = {"source_ids": checkpoint.source_ids}
        # 合并所有步骤的结果到上下文
        for sr in checkpoint.step_results:
            if sr.get("status") == "done" and sr.get("result"):
                result = sr["result"]
                if isinstance(result, dict):
                    data.update(result)
        return data


# ---------------------------------------------------------------------------
# 辅助函数
# ---------------------------------------------------------------------------


def _parse_iso(value: str | None) -> datetime:
    """解析 ISO 格式时间字符串."""
    if not value:
        return datetime.now(timezone.utc)
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return datetime.now(timezone.utc)
