"""Lint Workflow —— Scan → Analyze → Propose Fix → Report.

参照架构文档 §4.3 时序图 + §3.2 LintWorkflow 职责 + §10.1.4 Lint API + §6.2 状态机 + §6.7 数据生命周期.
"""

from __future__ import annotations

import json
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import yaml

from llm_wiki.fs import WikiFS
from llm_wiki.llm_client import LLMClient
from llm_wiki.memory_index import IndexService
from llm_wiki.pending_service import PendingService
from llm_wiki.workflow.engine import JobResult, StepResult, WorkflowContext, WorkflowEngine, WorkflowStep
from llm_wiki.schema_loader import SchemaLoader


# ---------------------------------------------------------------------------
# 数据类
# ---------------------------------------------------------------------------


@dataclass
class LintIssue:
    """Lint 发现的问题."""

    type: str  # contradiction | outdated | orphaned | missing_ref | schema_drift | missing_concept_page | data_gap
    severity: str  # high | medium | low
    pages: list[str]
    description: str
    evidence: str  # 引用具体原文
    suggested_fix: str
    suggested_research: str = ""  # data_gap 专用：建议搜索关键词或补充方向


@dataclass
class BatchResult:
    """单批分析结果."""

    batch_idx: int
    issues: list[LintIssue]


@dataclass
class LintReport:
    """Lint 健康报告."""

    report_id: str
    wiki_id: str
    status: str  # completed | partial | failed
    issue_count: int
    pending_count: int
    issues: list[dict]
    pending_ids: list[str]
    data_gaps: list[dict] = field(default_factory=list)
    missing_concepts: list[dict] = field(default_factory=list)
    created_at: str = ""


# ---------------------------------------------------------------------------
# System Prompt 模板
# ---------------------------------------------------------------------------


LINT_SYSTEM_PROMPT = """你是 {wiki_name} 的健康检查助手。请分析以下 wiki 页面，找出问题。

Schema:
{schema_rules}

页面内容：
{batch_pages}

检查项：
1. 矛盾：同一概念在不同页面中的陈述是否冲突
2. 过时：是否有明显过时的声明（如"最新"但日期久远）
3. 孤立：是否有页面没有任何链接关联
4. 缺失引用：关键声明是否缺少 source_refs
5. Schema 漂移：页面结构是否符合 Schema.md
6. 重要概念缺页面：是否有重要概念在多处被提及但没有独立页面（如多个页面提到"需求工程师"但无 entities/需求工程师.md）
7. 数据缺口：页面是否缺少关键信息（如概念未定义、数据无来源、流程缺步骤），给出建议的搜索关键词或补充方向

要求：
- 每项发现必须引用具体原文
- 给出修复建议
- data_gap 类型必须提供 suggested_research（建议搜索关键词或补充方向）
- missing_concept_page 类型的 suggested_fix 应为建议创建的页面路径
- 如无问题，返回空列表

请以 JSON 格式返回，结构如下：
{{
  "issues": [
    {{
      "type": "contradiction|outdated|orphaned|missing_ref|schema_drift|missing_concept_page|data_gap",
      "severity": "high|medium|low",
      "pages": ["page1.md", "page2.md"],
      "description": "问题描述",
      "evidence": "具体原文引用",
      "suggested_fix": "修复建议",
      "suggested_research": "建议搜索关键词或补充方向（data_gap 必填）"
    }}
  ]
}}
"""


FIX_SYSTEM_PROMPT = """你是 {wiki_name} 的修复助手。请基于以下问题生成修复 diff。

问题描述：
{issue_description}

涉及页面：
{page_content}

请生成统一 diff 格式的修复方案（unified diff），可以直接应用到目标页面。
如果涉及多个页面，请分别生成每个页面的 diff。

请以 JSON 格式返回：
{{
  "fixes": [
    {{
      "target_path": "pages/entities/Example.md",
      "diff_content": "--- a/...\\n+++ b/...\\n@@ ..."
    }}
  ]
}}
"""


# ---------------------------------------------------------------------------
# 工具函数
# ---------------------------------------------------------------------------


def _parse_llm_issues(raw: str) -> list[LintIssue]:
    """解析 LLM 返回的 JSON issues 列表."""
    issues: list[LintIssue] = []
    try:
        data = json.loads(raw)
        items = data.get("issues", [])
        if not isinstance(items, list):
            items = []
    except json.JSONDecodeError:
        # 尝试从 markdown 代码块中提取 JSON
        import re
        m = re.search(r"```(?:json)?\s*\n(.*?)\n```", raw, re.DOTALL)
        if m:
            try:
                data = json.loads(m.group(1))
                items = data.get("issues", [])
            except json.JSONDecodeError:
                items = []
        else:
            items = []

    for item in items:
        if not isinstance(item, dict):
            continue
        issue_type = item.get("type", "")
        if issue_type not in {"contradiction", "outdated", "orphaned", "missing_ref", "schema_drift", "missing_concept_page", "data_gap"}:
            issue_type = "missing_ref"
        severity = item.get("severity", "medium")
        if severity not in {"high", "medium", "low"}:
            severity = "medium"
        pages = item.get("pages", [])
        if isinstance(pages, str):
            pages = [pages]
        issues.append(
            LintIssue(
                type=issue_type,
                severity=severity,
                pages=pages,
                description=item.get("description", ""),
                evidence=item.get("evidence", ""),
                suggested_fix=item.get("suggested_fix", ""),
                suggested_research=item.get("suggested_research", ""),
            )
        )
    return issues


def _parse_llm_fixes(raw: str) -> list[dict]:
    """解析 LLM 返回的 JSON fixes 列表."""
    try:
        data = json.loads(raw)
        fixes = data.get("fixes", [])
        if not isinstance(fixes, list):
            fixes = []
    except json.JSONDecodeError:
        import re
        m = re.search(r"```(?:json)?\s*\n(.*?)\n```", raw, re.DOTALL)
        if m:
            try:
                data = json.loads(m.group(1))
                fixes = data.get("fixes", [])
            except json.JSONDecodeError:
                fixes = []
        else:
            fixes = []
    return fixes


def _build_batch_pages_text(wiki_path: Path, page_paths: list[str]) -> str:
    """构建批次页面内容文本，供 LLM 分析."""
    lines: list[str] = []
    for page_path in page_paths:
        file_path = wiki_path / "pages" / page_path
        if not file_path.exists():
            continue
        try:
            content = file_path.read_text(encoding="utf-8")
        except Exception:
            continue
        lines.append(f"--- FILE: {page_path} ---")
        lines.append(content)
        lines.append("")
    return "\n".join(lines)


def _build_schema_rules_text(schema_rules: Any) -> str:
    """构建 Schema 规则文本."""
    lines: list[str] = []
    if hasattr(schema_rules, "page_types"):
        lines.append(f"页面类型: {', '.join(schema_rules.page_types)}")
    if hasattr(schema_rules, "frontmatter_schema"):
        lines.append(f"Frontmatter 要求: {schema_rules.frontmatter_schema}")
    if hasattr(schema_rules, "naming_conventions"):
        lines.append(f"命名约定: {schema_rules.naming_conventions}")
    return "\n".join(lines) if lines else "使用默认 Schema"


def _issue_to_dict(issue: LintIssue) -> dict:
    """将 LintIssue 转为字典."""
    return {
        "type": issue.type,
        "severity": issue.severity,
        "pages": issue.pages,
        "description": issue.description,
        "evidence": issue.evidence,
        "suggested_fix": issue.suggested_fix,
        "suggested_research": issue.suggested_research,
    }


# ---------------------------------------------------------------------------
# Workflow Steps
# ---------------------------------------------------------------------------


class ScanStep(WorkflowStep):
    """Phase 1: 扫描所有页面，按批次分组."""

    name = "scan"
    idempotent = True

    def __init__(self, memory_index: IndexService, batch_size: int = 50) -> None:
        self.memory_index = memory_index
        self.batch_size = batch_size

    async def execute(self, context: WorkflowContext) -> StepResult:
        """扫描页面并分组."""
        wiki_id = context.wiki_id
        all_pages = self.memory_index.get_all_page_paths()

        # 过滤出当前 wiki 的页面
        wiki_pages = [
            p for p in all_pages
            if (info := self.memory_index.get_page_info(p)) and info.wiki_id == wiki_id
        ]

        # 按批次分组
        batches: list[list[str]] = []
        for i in range(0, len(wiki_pages), self.batch_size):
            batches.append(wiki_pages[i : i + self.batch_size])

        return StepResult(
            status="done",
            result={
                "total_pages": len(wiki_pages),
                "batch_count": len(batches),
                "batches": batches,
            },
        )


class AnalyzeStep(WorkflowStep):
    """Phase 2: 对每个批次调用 LLM 分析."""

    name = "analyze"
    idempotent = True

    def __init__(
        self,
        llm_client: LLMClient,
        schema_loader: SchemaLoader,
        wiki_fs: WikiFS,
    ) -> None:
        self.llm_client = llm_client
        self.schema_loader = schema_loader
        self.wiki_fs = wiki_fs

    async def execute(self, context: WorkflowContext) -> StepResult:
        """分析所有批次."""
        wiki_id = context.wiki_id
        wiki_path = context.wiki_path
        batches: list[list[str]] = context.data.get("batches", [])

        if not batches:
            return StepResult(
                status="done",
                result={"all_issues": [], "analyzed_batches": 0},
            )

        # 读取 Schema
        schema_path = wiki_path / "schema.md"
        schema_rules = self.schema_loader.load(schema_path)
        schema_text = _build_schema_rules_text(schema_rules)

        all_issues: list[dict] = []
        analyzed_batches = 0

        for batch_idx, batch_pages in enumerate(batches):
            batch_text = _build_batch_pages_text(wiki_path, batch_pages)
            if not batch_text.strip():
                continue

            system_prompt = LINT_SYSTEM_PROMPT.format(
                wiki_name=wiki_id,
                schema_rules=schema_text,
                batch_pages=batch_text,
            )

            try:
                response = await self.llm_client.generate(
                    messages=[{"role": "user", "content": "请分析以上页面并返回 JSON 格式的问题列表。"}],
                    system=system_prompt,
                    temperature=0.1,
                    max_tokens=4096,
                    operation_type="lint",
                    wiki_id=wiki_id,
                    job_id=context.job_id,
                )
                if hasattr(response, "content"):
                    batch_issues = _parse_llm_issues(response.content)
                    for issue in batch_issues:
                        all_issues.append(_issue_to_dict(issue))
                    analyzed_batches += 1
            except Exception:
                # LLM 调用失败时跳过该批次，继续下一批
                continue

        return StepResult(
            status="done",
            result={
                "all_issues": all_issues,
                "analyzed_batches": analyzed_batches,
            },
        )


class ProposeFixStep(WorkflowStep):
    """Phase 3: 为可修复的问题生成修复 diff 并创建 pending."""

    name = "propose_fix"
    idempotent = False  # 创建 pending 文件是非幂等的

    def __init__(
        self,
        llm_client: LLMClient,
        pending_service: PendingService,
        wiki_fs: WikiFS,
    ) -> None:
        self.llm_client = llm_client
        self.pending_service = pending_service
        self.wiki_fs = wiki_fs

    def check_output_exists(self, context: WorkflowContext) -> bool:
        """检查 pending 文件是否已创建（非幂等恢复检查）."""
        wiki_path = context.wiki_path
        pending_dir = wiki_path / ".wiki-meta" / "pending"
        if not pending_dir.exists():
            return False
        # 检查是否有本 job 创建的 pending 文件
        job_id = context.job_id
        for f in pending_dir.iterdir():
            if f.is_file() and f.suffix == ".yaml":
                try:
                    data = yaml.safe_load(f.read_text(encoding="utf-8")) or {}
                    reason = data.get("reason", "")
                    if job_id in reason:
                        return True
                except Exception:
                    continue
        return False

    async def execute(self, context: WorkflowContext) -> StepResult:
        """为每个可修复问题生成修复."""
        wiki_id = context.wiki_id
        wiki_path = context.wiki_path
        all_issues: list[dict] = context.data.get("all_issues", [])

        if not all_issues:
            return StepResult(
                status="done",
                result={"pending_ids": [], "proposed_count": 0},
            )

        pending_ids: list[str] = []
        proposed_count = 0

        for issue in all_issues:
            # 跳过不可自动修复的问题
            issue_type = issue.get("type", "")
            if issue_type == "orphaned":
                # 孤立页面：建议删除或补充链接，但不自动生成 diff
                continue
            if issue_type == "missing_concept_page":
                # 重要概念缺页面：需要创建新页面，不通过 diff 修复
                continue
            if issue_type == "data_gap":
                # 数据缺口：需要人工研究补充，不自动生成 diff
                continue

            # 构建页面内容上下文
            pages = issue.get("pages", [])
            page_contents: list[str] = []
            for page_path in pages:
                file_path = wiki_path / "pages" / page_path
                if file_path.exists():
                    try:
                        content = file_path.read_text(encoding="utf-8")
                        page_contents.append(f"--- {page_path} ---\n{content}")
                    except Exception:
                        continue

            if not page_contents:
                continue

            system_prompt = FIX_SYSTEM_PROMPT.format(
                wiki_name=wiki_id,
                issue_description=json.dumps(issue, ensure_ascii=False),
                page_content="\n\n".join(page_contents),
            )

            try:
                response = await self.llm_client.generate(
                    messages=[{"role": "user", "content": "请生成修复 diff。"}],
                    system=system_prompt,
                    temperature=0.1,
                    max_tokens=4096,
                    operation_type="lint",
                    wiki_id=wiki_id,
                    job_id=context.job_id,
                )
                if hasattr(response, "content"):
                    fixes = _parse_llm_fixes(response.content)
                    for fix in fixes:
                        target_path = fix.get("target_path", "")
                        diff_content = fix.get("diff_content", "")
                        if not target_path or not diff_content:
                            continue

                        # 确保 target_path 以 pages/ 开头
                        if not target_path.startswith("pages/"):
                            target_path = f"pages/{target_path}"

                        try:
                            result = self.pending_service.create_pending(
                                wiki_id=wiki_id,
                                operation_type="update",
                                target_path=target_path,
                                diff_content=diff_content,
                                reason=f"Lint fix for {issue_type}: {issue.get('description', '')} [job:{context.job_id}]",
                                source_ref=None,
                            )
                            pending_ids.append(result["id"])
                            proposed_count += 1
                        except Exception:
                            continue
            except Exception:
                continue

        return StepResult(
            status="done",
            result={
                "pending_ids": pending_ids,
                "proposed_count": proposed_count,
            },
        )


class ReportStep(WorkflowStep):
    """Phase 4: 生成健康报告并更新 job 状态."""

    name = "report"
    idempotent = False  # 写入报告文件是非幂等的

    def __init__(self, wiki_fs: WikiFS) -> None:
        self.wiki_fs = wiki_fs

    def check_output_exists(self, context: WorkflowContext) -> bool:
        """检查 lint-report.yaml 是否已存在."""
        report_path = context.wiki_path / ".wiki-meta" / "lint-report.yaml"
        return report_path.exists()

    async def execute(self, context: WorkflowContext) -> StepResult:
        """生成 lint-report.yaml."""
        wiki_id = context.wiki_id
        wiki_path = context.wiki_path
        all_issues: list[dict] = context.data.get("all_issues", [])
        pending_ids: list[str] = context.data.get("pending_ids", [])

        # 分区：可修复问题 vs 数据缺口 vs 缺页面概念
        issues: list[dict] = []
        data_gaps: list[dict] = []
        missing_concepts: list[dict] = []
        for issue in all_issues:
            itype = issue.get("type", "")
            if itype == "data_gap":
                data_gaps.append(issue)
            elif itype == "missing_concept_page":
                missing_concepts.append(issue)
            else:
                issues.append(issue)

        report_id = f"lint-{context.job_id}"
        now = datetime.now(timezone.utc)

        report = LintReport(
            report_id=report_id,
            wiki_id=wiki_id,
            status="completed",
            issue_count=len(issues),
            pending_count=len(pending_ids),
            issues=issues,
            pending_ids=pending_ids,
            data_gaps=data_gaps,
            missing_concepts=missing_concepts,
            created_at=now.isoformat(),
        )

        # 写入 lint-report.yaml
        report_path = wiki_path / ".wiki-meta" / "lint-report.yaml"
        report_data = {
            "report_id": report.report_id,
            "wiki_id": report.wiki_id,
            "status": report.status,
            "issue_count": report.issue_count,
            "pending_count": report.pending_count,
            "issues": report.issues,
            "pending_ids": report.pending_ids,
            "data_gaps": report.data_gaps,
            "missing_concepts": report.missing_concepts,
            "created_at": report.created_at,
        }
        self.wiki_fs.safe_write(report_path, yaml.safe_dump(report_data, allow_unicode=True, sort_keys=False))

        # 追加 log.md
        try:
            log_path = wiki_path / "log.md"
            log_line = f"- [{now.strftime('%Y-%m-%d %H:%M:%S')}] [lint] [{wiki_id}] [{context.job_id}] [done] Found {len(all_issues)} issues, proposed {len(pending_ids)} fixes\n"
            if log_path.exists():
                existing = log_path.read_text(encoding="utf-8")
                self.wiki_fs.safe_write(log_path, existing + log_line)
            else:
                self.wiki_fs.safe_write(log_path, f"# Log\n\n{log_line}")
        except Exception:
            pass

        return StepResult(
            status="done",
            result={
                "report_id": report_id,
                "issue_count": len(all_issues),
                "pending_count": len(pending_ids),
            },
        )


# ---------------------------------------------------------------------------
# LintWorkflow
# ---------------------------------------------------------------------------


class LintWorkflow:
    """Lint 工作流：Scan → Analyze → Propose Fix → Report."""

    def __init__(
        self,
        llm_client: LLMClient,
        memory_index: IndexService,
        schema_loader: SchemaLoader,
        pending_service: PendingService,
        wiki_fs: WikiFS,
        batch_size: int = 50,
    ) -> None:
        self.llm_client = llm_client
        self.memory_index = memory_index
        self.schema_loader = schema_loader
        self.pending_service = pending_service
        self.wiki_fs = wiki_fs
        self.batch_size = batch_size

    def get_steps(self) -> list[WorkflowStep]:
        """返回工作流步骤列表."""
        return [
            ScanStep(self.memory_index, self.batch_size),
            AnalyzeStep(self.llm_client, self.schema_loader, self.wiki_fs),
            ProposeFixStep(self.llm_client, self.pending_service, self.wiki_fs),
            ReportStep(self.wiki_fs),
        ]

    async def run(
        self,
        wiki_id: str,
        engine: WorkflowEngine,
    ) -> JobResult:
        """执行完整 Lint 工作流.

        Args:
            wiki_id: wiki slug
            engine: 工作流引擎实例

        Returns:
            JobResult
        """
        wiki_paths = self.wiki_fs.get_wiki(wiki_id)
        wiki_path = wiki_paths.base_path
        wiki_slug = wiki_paths.slug
        steps = self.get_steps()

        return await engine.run_workflow(
            workflow_type="lint",
            wiki_id=wiki_slug,
            steps=steps,
            initial_data={},
            wiki_path=wiki_path,
        )


# ---------------------------------------------------------------------------
# 辅助：本地孤儿页面检测（不依赖 LLM）
# ---------------------------------------------------------------------------


def detect_orphaned_pages(memory_index: IndexService, wiki_id: str) -> list[dict]:
    """检测孤立页面（无 incoming 也无 outgoing 链接）.

    这是一个纯本地计算，不调用 LLM。
    """
    orphaned: list[dict] = []
    all_pages = memory_index.get_all_page_paths()

    for page_path in all_pages:
        info = memory_index.get_page_info(page_path)
        if not info or info.wiki_id != wiki_id:
            continue

        incoming = memory_index.get_incoming_links(page_path)
        outgoing = memory_index.get_outgoing_links(page_path)

        if not incoming and not outgoing:
            orphaned.append({
                "type": "orphaned",
                "severity": "low",
                "pages": [page_path],
                "description": f"页面 {page_path} 无任何链接关联（孤立页面）",
                "evidence": f"incoming_links: {incoming}, outgoing_links: {outgoing}",
                "suggested_fix": f"检查页面 {page_path} 是否需要删除，或补充与其他页面的关联链接",
            })

    return orphaned
