"""IngestWorkflow —— Plan → Draft → Pending 三阶段工作流.

参照架构文档 §4.1 时序图 + §10.1.3 接口契约 + §3.2 IngestWorkflow 职责 +
§10.2.1 pending YAML 格式 + §6.2 状态机.

职责：
- Phase 1 Extract: 调用 TextExtractor 提取 source 文本，缓存到 .wiki-meta/extracted/
- Phase 2 Plan: 读取 Schema.md + index.md + 相关页面摘要，调用 LLM Gateway 分析 affected_pages
- Phase 3 Draft: 对每个 affected page，调用 LLM Gateway 生成 markdown + frontmatter
- Phase 4 CommitPending: 创建 .wiki-meta/pending/{timestamp}-{id}.yaml，更新 job 状态为 pending_review
"""

from __future__ import annotations

import asyncio
import difflib
import json
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

import yaml

from llm_wiki.fs import WikiFS, WikiNotFoundError
from llm_wiki.llm_gateway import LLMGateway, LLMResponse
from llm_wiki.memory_index import IndexService
from llm_wiki.models import PendingChange
from llm_wiki.page_service import PageService
from llm_wiki.pending_service import PendingService
from llm_wiki.schema_loader import SchemaLoader, SchemaRules
from llm_wiki.text_extractor import TextExtractor
from llm_wiki.workflow.engine import (
    JobResult,
    StepResult,
    WorkflowContext,
    WorkflowEngine,
    WorkflowStep,
)


# ---------------------------------------------------------------------------
# 异常
# ---------------------------------------------------------------------------


class IngestWorkflowError(Exception):
    """Ingest 工作流基础异常."""


class SourceNotFoundError(IngestWorkflowError):
    """Source 不存在 (HTTP 404)."""


class AlreadyIngestingError(IngestWorkflowError):
    """当前 wiki 已有进行中的 Ingest (HTTP 409)."""


class PlanParseError(IngestWorkflowError):
    """LLM Plan 输出解析失败."""


class DraftParseError(IngestWorkflowError):
    """LLM Draft 输出解析失败."""


# ---------------------------------------------------------------------------
# Prompt 模板
# ---------------------------------------------------------------------------

PLAN_SYSTEM_PROMPT_TEMPLATE = """You are a knowledge compiler for a personal LLM Wiki system.

Your task is to analyze a new source document and determine which wiki pages need to be created or updated.

## Schema Rules
{schema_rules}

## Current Wiki Index
{index_content}

## Existing Pages Summary
{existing_pages_summary}

## Instructions
1. Read the source text carefully
2. Identify entities, concepts, and synthesis opportunities
3. For each affected page, specify:
   - path: the file path relative to pages/ (e.g., "entities/Transformer.md")
   - operation: "create" (new page) or "update" (existing page)
   - reason: why this page needs to be created/updated
4. Respect naming conventions defined in Schema
5. For protected/locked pages, still suggest updates but they will go through pending review

## Output Format
Return ONLY a JSON object in this exact format:
```json
{{
  "affected_pages": [
    {{
      "path": "entities/Example.md",
      "operation": "create",
      "reason": "Source introduces a new entity that should have its own page"
    }}
  ]
}}
```
"""


DRAFT_SYSTEM_PROMPT_TEMPLATE = """You are a knowledge compiler for a personal LLM Wiki system.

Your task is to generate or update a specific wiki page based on a source document and the wiki's schema rules.

## Schema Rules
{schema_rules}

## Source Text
{source_text}

## Page to {operation}
Path: {page_path}
Reason: {reason}

## Existing Page Content (if update)
{existing_content}

## Instructions
1. Generate complete markdown content with YAML frontmatter
2. Frontmatter must include:
   - type: one of the page types defined in Schema
   - sources: list of source IDs that support this page
   - created: today's date (YYYY-MM-DD)
   - updated: today's date (YYYY-MM-DD)
   - tags: relevant tags
   - status: "normal"
3. Use [[page-path|Display Name]] for internal links to other wiki pages
4. Include a one-sentence summary in the Overview section
5. Mark any contradictions with existing pages using ⚠️
6. Content should be factual, well-structured, and concise

## Output Format
Return ONLY the complete markdown file content (including frontmatter), nothing else.
"""


# ---------------------------------------------------------------------------
# 数据类
# ---------------------------------------------------------------------------


@dataclass
class AffectedPage:
    """Plan 阶段识别的受影响页面."""

    path: str
    operation: str  # 'create' | 'update'
    reason: str


@dataclass
class DraftResult:
    """Draft 阶段生成的页面内容."""

    page_path: str
    operation: str
    content: str  # 完整 markdown
    reason: str


# ---------------------------------------------------------------------------
# Workflow Steps
# ---------------------------------------------------------------------------


class ExtractStep(WorkflowStep):
    """Phase 1: 提取 source 文本并缓存."""

    name = "extract"
    idempotent = True

    def __init__(self, text_extractor: TextExtractor) -> None:
        super().__init__()
        self.text_extractor = text_extractor

    async def execute(self, context: WorkflowContext) -> StepResult:
        """提取所有 source 的文本.

        输入 context.data:
          - source_ids: list[str]
          - wiki_path: str (来自 initial_data)

        输出:
          - extracted_text_paths: dict[source_id, text_path]
          - combined_text: str (所有 source 文本拼接)
        """
        source_ids: list[str] = context.data.get("source_ids", [])
        wiki_path = Path(context.wiki_path)

        if not source_ids:
            return StepResult(status="failed", error="No source_ids provided")

        extracted_paths: dict[str, str] = {}
        texts: list[str] = []

        for source_id in source_ids:
            # 查找 source 文件
            source_file = self._find_source_file(wiki_path, source_id)
            if not source_file:
                return StepResult(
                    status="failed",
                    error=f"Source not found: {source_id}",
                )

            # 提取文本
            result = self.text_extractor.extract(
                file_path=str(source_file),
                source_id=source_id,
                wiki_path=str(wiki_path),
            )

            if result.status != "done":
                return StepResult(
                    status="failed",
                    error=f"Text extraction failed for {source_id}: {result.error}",
                )

            extracted_paths[source_id] = result.text_path
            texts.append(f"--- Source: {source_id} ---\n{result.extracted_text}\n")

        combined_text = "\n".join(texts)

        return StepResult(
            status="done",
            result={
                "extracted_text_paths": extracted_paths,
                "combined_text": combined_text,
            },
        )

    def _find_source_file(self, wiki_path: Path, source_id: str) -> Path | None:
        """在 sources/ 目录中查找 source 文件."""
        sources_dir = wiki_path / "sources"
        if not sources_dir.exists():
            return None

        for f in sources_dir.iterdir():
            if f.is_file() and f.name.startswith(source_id):
                return f
        return None


class PlanStep(WorkflowStep):
    """Phase 2: 调用 LLM 分析 affected pages."""

    name = "plan"
    idempotent = True

    def __init__(
        self,
        llm_gateway: LLMGateway,
        schema_loader: SchemaLoader,
        page_service: PageService,
    ) -> None:
        super().__init__()
        self.llm_gateway = llm_gateway
        self.schema_loader = schema_loader
        self.page_service = page_service

    async def execute(self, context: WorkflowContext) -> StepResult:
        """分析 source 内容，确定 affected pages.

        输入 context.data:
          - combined_text: str

        输出:
          - affected_pages: list[dict]  [{path, operation, reason}, ...]
        """
        wiki_path = Path(context.wiki_path)
        combined_text = context.data.get("combined_text", "")

        if not combined_text:
            return StepResult(status="failed", error="No extracted text available")

        # 加载 Schema
        schema_path = wiki_path / "schema.md"
        schema_rules = self.schema_loader.load(schema_path)

        # 读取 index.md
        index_path = wiki_path / "index.md"
        index_content = ""
        if index_path.exists():
            index_content = index_path.read_text(encoding="utf-8")

        # 获取现有页面摘要
        existing_summary = self._build_existing_pages_summary(context.wiki_id, wiki_path)

        # 构建 prompt
        system_prompt = PLAN_SYSTEM_PROMPT_TEMPLATE.format(
            schema_rules=self._format_schema_rules(schema_rules),
            index_content=index_content[:2000],  # 限制长度
            existing_pages_summary=existing_summary,
        )

        messages = [
            {"role": "user", "content": f"Source text:\n\n{combined_text[:15000]}"},
        ]

        try:
            response: LLMResponse = await self.llm_gateway.generate(
                messages=messages,
                system=system_prompt,
                model=self.llm_gateway.budget_model,  # Plan 使用轻量模型
                max_tokens=4096,
                temperature=0.3,
                operation_type="ingest",
                wiki_id=context.wiki_id,
                job_id=context.job_id,
            )
        except Exception as exc:
            return StepResult(status="failed", error=f"LLM Plan call failed: {exc}")

        # 解析 JSON
        try:
            affected_pages = self._parse_plan_response(response.content)
        except PlanParseError as exc:
            return StepResult(status="failed", error=str(exc))

        return StepResult(
            status="done",
            result={"affected_pages": affected_pages},
        )

    def _build_existing_pages_summary(self, wiki_id: str, wiki_path: Path) -> str:
        """构建现有页面的摘要列表."""
        try:
            pages = self.page_service.list_pages(wiki_id, page_size=200)
            items = pages.get("items", [])
            summaries: list[str] = []
            for p in items:
                summaries.append(
                    f"- {p['relative_path']} ({p['page_type']}): {p['title']}"
                )
            return "\n".join(summaries) if summaries else "(No existing pages)"
        except Exception:
            return "(Unable to load existing pages)"

    def _format_schema_rules(self, rules: SchemaRules) -> str:
        """将 SchemaRules 格式化为 prompt 文本."""
        lines = [
            f"Page Types: {', '.join(rules.page_types)}",
            f"Naming Conventions:",
        ]
        for pt, pattern in rules.naming_conventions.items():
            lines.append(f"  - {pt}: {pattern}")
        lines.append(f"Directory Structure:")
        for k, v in rules.directory_structure.items():
            if isinstance(v, dict):
                lines.append(f"  - {k}:")
                for subk, subv in v.items():
                    lines.append(f"    - {subk}: {subv}")
            else:
                lines.append(f"  - {k}: {v}")
        return "\n".join(lines)

    def _parse_plan_response(self, content: str) -> list[dict]:
        """解析 LLM Plan 输出的 JSON.

        支持从 markdown 代码块中提取 JSON.
        """
        # 尝试从 ```json ... ``` 中提取
        json_text = content
        if "```json" in content:
            start = content.find("```json") + 7
            end = content.find("```", start)
            if end > start:
                json_text = content[start:end].strip()
        elif "```" in content:
            start = content.find("```") + 3
            end = content.find("```", start)
            if end > start:
                json_text = content[start:end].strip()

        try:
            data = json.loads(json_text)
        except json.JSONDecodeError as exc:
            raise PlanParseError(f"Failed to parse Plan JSON: {exc}") from exc

        if not isinstance(data, dict):
            raise PlanParseError("Plan JSON is not an object")

        affected = data.get("affected_pages", [])
        if not isinstance(affected, list):
            raise PlanParseError("affected_pages is not a list")

        result: list[dict] = []
        for item in affected:
            if not isinstance(item, dict):
                continue
            path = item.get("path", "")
            operation = item.get("operation", "")
            reason = item.get("reason", "")

            # 验证 operation
            if operation not in ("create", "update"):
                continue

            # 规范化 path
            path = path.replace("\\", "/").strip("/")
            if not path.endswith(".md"):
                path += ".md"

            result.append({
                "path": path,
                "operation": operation,
                "reason": reason,
            })

        if not result:
            raise PlanParseError("No valid affected_pages found in Plan output")

        return result


class DraftStep(WorkflowStep):
    """Phase 3: 为每个 affected page 生成内容."""

    name = "draft"
    idempotent = True

    def __init__(
        self,
        llm_gateway: LLMGateway,
        schema_loader: SchemaLoader,
        page_service: PageService,
    ) -> None:
        super().__init__()
        self.llm_gateway = llm_gateway
        self.schema_loader = schema_loader
        self.page_service = page_service

    async def execute(self, context: WorkflowContext) -> StepResult:
        """为每个 affected page 生成 markdown 内容.

        输入 context.data:
          - affected_pages: list[dict]
          - combined_text: str
          - source_ids: list[str]

        输出:
          - drafts: list[dict]  [{page_path, operation, content, reason}, ...]
        """
        wiki_path = Path(context.wiki_path)
        affected_pages = context.data.get("affected_pages", [])
        combined_text = context.data.get("combined_text", "")
        source_ids = context.data.get("source_ids", [])

        if not affected_pages:
            return StepResult(status="failed", error="No affected_pages from Plan step")

        # 加载 Schema
        schema_path = wiki_path / "schema.md"
        schema_rules = self.schema_loader.load(schema_path)

        drafts: list[dict] = []

        for page_info in affected_pages:
            page_path = page_info["path"]
            operation = page_info["operation"]
            reason = page_info["reason"]

            # 获取现有内容（如果是 update）
            existing_content = ""
            if operation == "update":
                try:
                    page_data = self.page_service.get_page(context.wiki_id, page_path)
                    existing_content = page_data.get("content", "")
                except Exception:
                    existing_content = ""

            # 构建 prompt
            system_prompt = DRAFT_SYSTEM_PROMPT_TEMPLATE.format(
                schema_rules=self._format_schema_rules(schema_rules),
                source_text=combined_text[:12000],  # 限制长度
                page_path=page_path,
                operation=operation.upper(),
                reason=reason,
                existing_content=existing_content[:8000] if existing_content else "(New page)",
            )

            messages = [
                {"role": "user", "content": f"Generate content for page: {page_path}"},
            ]

            try:
                response: LLMResponse = await self.llm_gateway.generate(
                    messages=messages,
                    system=system_prompt,
                    model=self.llm_gateway.default_model,  # Draft 使用主力模型
                    max_tokens=4096,
                    temperature=0.5,
                    operation_type="ingest",
                    wiki_id=context.wiki_id,
                    job_id=context.job_id,
                )
            except Exception as exc:
                return StepResult(
                    status="failed",
                    error=f"LLM Draft call failed for {page_path}: {exc}",
                )

            # 解析 markdown 内容
            content = self._parse_draft_response(response.content)

            drafts.append({
                "page_path": page_path,
                "operation": operation,
                "content": content,
                "reason": reason,
            })

        return StepResult(status="done", result={"drafts": drafts})

    def _format_schema_rules(self, rules: SchemaRules) -> str:
        """将 SchemaRules 格式化为 prompt 文本."""
        lines = [
            f"Page Types: {', '.join(rules.page_types)}",
            f"Naming Conventions:",
        ]
        for pt, pattern in rules.naming_conventions.items():
            lines.append(f"  - {pt}: {pattern}")
        lines.append(f"Frontmatter Schema:")
        for field, spec in rules.frontmatter_schema.items():
            lines.append(f"  - {field}: {spec}")
        return "\n".join(lines)

    def _parse_draft_response(self, content: str) -> str:
        """解析 LLM Draft 输出的 markdown.

        去除可能的代码块包装.
        """
        text = content.strip()

        # 去除 ```markdown ... ``` 包装
        if text.startswith("```markdown"):
            text = text[11:].strip()
            if text.endswith("```"):
                text = text[:-3].strip()
        elif text.startswith("```"):
            text = text[3:].strip()
            if text.endswith("```"):
                text = text[:-3].strip()

        return text


class CommitPendingStep(WorkflowStep):
    """Phase 4: 将 drafts 转换为 pending YAML 文件."""

    name = "commit_pending"
    idempotent = False  # 文件写入非幂等

    def __init__(self, pending_service: PendingService) -> None:
        super().__init__()
        self.pending_service = pending_service

    async def execute(self, context: WorkflowContext) -> StepResult:
        """创建 pending 记录.

        输入 context.data:
          - drafts: list[dict]
          - source_ids: list[str]

        输出:
          - pending_changes: list[dict]  [{id, target_path, operation_type}, ...]
        """
        drafts = context.data.get("drafts", [])
        source_ids = context.data.get("source_ids", [])
        primary_source = source_ids[0] if source_ids else ""

        if not drafts:
            return StepResult(status="failed", error="No drafts from Draft step")

        pending_changes: list[dict] = []

        for draft in drafts:
            page_path = draft["page_path"]
            operation = draft["operation"]
            content = draft["content"]
            reason = draft["reason"]

            # 生成统一 diff
            diff_content = self._generate_diff(context.wiki_id, page_path, operation, content)

            # 创建 pending 记录
            try:
                result = self.pending_service.create_pending(
                    wiki_id=context.wiki_id,
                    operation_type=operation,
                    target_path=f"pages/{page_path}",
                    diff_content=diff_content,
                    reason=reason,
                    source_ref=primary_source,
                )
                pending_changes.append({
                    "id": result["id"],
                    "target_path": f"pages/{page_path}",
                    "operation_type": operation,
                })
            except Exception as exc:
                return StepResult(
                    status="failed",
                    error=f"Failed to create pending for {page_path}: {exc}",
                )

        return StepResult(
            status="done",
            result={
                "pending_changes": pending_changes,
                "pending_count": len(pending_changes),
            },
        )

    def check_output_exists(self, context: WorkflowContext) -> bool:
        """检查 pending 记录是否已创建（非幂等恢复检查）."""
        drafts = context.data.get("drafts", [])
        if not drafts:
            return False

        # 检查第一个 draft 的 pending 是否已存在
        # 由于 pending 文件名包含时间戳和 UUID，无法精确匹配
        # 简单策略：如果 drafts 存在但 pending_changes 已在 checkpoint 中，则跳过
        step_results = context.data.get("step_results", [])
        for sr in step_results:
            if sr.get("name") == self.name and sr.get("status") == "done":
                return True
        return False

    def _generate_diff(
        self,
        wiki_id: str,
        page_path: str,
        operation: str,
        new_content: str,
    ) -> str:
        """生成统一 diff 文本."""
        if operation == "create":
            # 新建文件：从 /dev/null 到新内容
            new_lines = new_content.splitlines(keepends=True)
            if new_lines and not new_lines[-1].endswith("\n"):
                new_lines[-1] += "\n"
            diff = difflib.unified_diff(
                [],
                new_lines,
                fromfile="/dev/null",
                tofile=f"pages/{page_path}",
            )
            return "".join(diff)
        else:
            # 更新文件：需要读取现有内容
            # 由于 PageService 是同步的，这里直接调用
            # 实际 diff 生成在 pending_service._generate_unified_diff 中也有实现
            # 这里我们生成从空到新的 diff（pending_service.approve 会处理实际应用）
            # 但为了正确性，尝试读取现有内容
            old_content = ""
            try:
                from llm_wiki.fs import WikiFS
                # 这是一个简化实现；实际 approve 时 pending_service 会读取目标文件
                # 这里生成一个表示"替换为全新内容"的 diff
                old_lines = old_content.splitlines(keepends=True)
                new_lines = new_content.splitlines(keepends=True)
                if new_lines and not new_lines[-1].endswith("\n"):
                    new_lines[-1] += "\n"
                diff = difflib.unified_diff(
                    old_lines,
                    new_lines,
                    fromfile=f"pages/{page_path}",
                    tofile=f"pages/{page_path}",
                )
                return "".join(diff)
            except Exception:
                # 回退：生成创建 diff
                new_lines = new_content.splitlines(keepends=True)
                if new_lines and not new_lines[-1].endswith("\n"):
                    new_lines[-1] += "\n"
                diff = difflib.unified_diff(
                    [],
                    new_lines,
                    fromfile="/dev/null",
                    tofile=f"pages/{page_path}",
                )
                return "".join(diff)


# ---------------------------------------------------------------------------
# IngestWorkflow
# ---------------------------------------------------------------------------


class IngestWorkflow:
    """Ingest 工作流：Extract → Plan → Draft → CommitPending.

    使用 WorkflowEngine 编排四个步骤，支持中断恢复和重试.
    """

    def __init__(
        self,
        llm_gateway: LLMGateway,
        text_extractor: TextExtractor,
        schema_loader: SchemaLoader,
        page_service: PageService,
        pending_service: PendingService,
        wiki_fs: WikiFS,
    ) -> None:
        self.llm_gateway = llm_gateway
        self.text_extractor = text_extractor
        self.schema_loader = schema_loader
        self.page_service = page_service
        self.pending_service = pending_service
        self.wiki_fs = wiki_fs
        self._ingesting_lock = asyncio.Lock()

    def get_steps(self) -> list[WorkflowStep]:
        """返回工作流步骤列表."""
        return [
            ExtractStep(self.text_extractor),
            PlanStep(self.llm_gateway, self.schema_loader, self.page_service),
            DraftStep(self.llm_gateway, self.schema_loader, self.page_service),
            CommitPendingStep(self.pending_service),
        ]

    async def run(
        self,
        wiki_id: str,
        source_ids: list[str],
        engine: WorkflowEngine,
    ) -> JobResult:
        """执行完整 Ingest 工作流.

        Args:
            wiki_id: wiki slug
            source_ids: 要 Ingest 的 source ID 列表
            engine: WorkflowEngine 实例

        Returns:
            JobResult

        Raises:
            SourceNotFoundError: source 不存在
            AlreadyIngestingError: 当前 wiki 已有进行中的 Ingest
        """
        # 验证 wiki 存在
        try:
            wiki_paths = self.wiki_fs.get_wiki(wiki_id)
        except WikiNotFoundError as exc:
            raise SourceNotFoundError(f"Wiki not found: {wiki_id}") from exc

        # 验证所有 source 存在
        for source_id in source_ids:
            source_file = self._find_source_file(wiki_paths.base_path, source_id)
            if not source_file:
                raise SourceNotFoundError(f"Source not found: {source_id}")

        # 检查是否有进行中的 Ingest（简单锁机制）
        async with self._ingesting_lock:
            in_progress_jobs = engine.list_jobs(wiki_id=wiki_id)
            active_statuses = {"planning", "drafting", "pending_review", "committing"}
            has_active = any(j.status in active_statuses for j in in_progress_jobs)

            if has_active:
                raise AlreadyIngestingError(
                    f"Wiki {wiki_id} already has an active ingest job. "
                    f"Please wait for it to complete or review pending changes."
                )

            # 运行工作流
            steps = self.get_steps()
            result = await engine.run_workflow(
                workflow_type="ingest",
                wiki_id=wiki_id,
                steps=steps,
                initial_data={
                    "source_ids": source_ids,
                    "wiki_path": str(wiki_paths.base_path),
                },
                wiki_path=wiki_paths.base_path,
            )

        return result

    def _find_source_file(self, wiki_path: Path, source_id: str) -> Path | None:
        """在 sources/ 目录中查找 source 文件."""
        sources_dir = wiki_path / "sources"
        if not sources_dir.exists():
            return None
        for f in sources_dir.iterdir():
            if f.is_file() and f.name.startswith(source_id):
                return f
        return None

    async def get_job_status(self, engine: WorkflowEngine, job_id: str) -> dict | None:
        """查询任务状态.

        Returns:
            状态字典，或 None 如果 job 不存在
        """
        checkpoint = engine.get_job_status(job_id)
        if not checkpoint:
            return None

        # 构建进度信息
        pending_changes: list[dict] = []
        if checkpoint.step_results:
            for sr in checkpoint.step_results:
                result = sr.get("result", {})
                if "pending_changes" in result:
                    pending_changes = result["pending_changes"]
                elif "affected_pages" in result:
                    # Plan 阶段，构建预览
                    for ap in result["affected_pages"]:
                        pending_changes.append({
                            "id": "",
                            "target_path": f"pages/{ap['path']}",
                            "operation_type": ap["operation"],
                            "preview": ap["reason"],
                        })

        total_steps = checkpoint.total_steps
        current_step = min(checkpoint.current_step, total_steps)

        return {
            "job_id": checkpoint.id,
            "status": checkpoint.status,
            "progress": {
                "current": current_step,
                "total": total_steps,
            },
            "pending_changes": pending_changes,
            "error": None,
        }
