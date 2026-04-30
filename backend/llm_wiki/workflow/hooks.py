"""自动维护钩子 —— Index/Log 自动维护.

参照架构文档 §3.2 WorkflowEngine 职责 + P2-1 需求 + §6.7 数据生命周期.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

import yaml

from llm_wiki.fs import WikiFS


# ---------------------------------------------------------------------------
# 数据类
# ---------------------------------------------------------------------------


@dataclass
class PageIndexEntry:
    """index.md 中的页面条目."""

    title: str
    page_type: str
    summary: str
    relative_path: str
    updated_at: str


# ---------------------------------------------------------------------------
# WikiIndexUpdater
# ---------------------------------------------------------------------------


class WikiIndexUpdater:
    """Ingest/Query/Lint 完成后自动更新 index.md.

    扫描 pages/ 目录，按类型分组生成内容目录。
    每页包含：标题、类型、一句话摘要、最后更新。
    """

    def __init__(self, wiki_fs: WikiFS) -> None:
        self.wiki_fs = wiki_fs

    def update(self, wiki_id: str) -> None:
        """更新指定 wiki 的 index.md.

        Args:
            wiki_id: wiki slug
        """
        try:
            paths = self.wiki_fs.get_wiki(wiki_id)
        except Exception:
            return

        pages_dir = paths.pages_dir
        if not pages_dir.exists():
            return

        entries = self._scan_pages(pages_dir)
        index_content = self._generate_index_content(entries, paths.slug)

        self.wiki_fs.safe_write(paths.index_path, index_content)

        # 自动 git commit
        try:
            self.wiki_fs.git_commit(
                paths.base_path,
                f"Auto-update index.md ({len(entries)} pages)",
                author="llm-wiki",
            )
        except Exception:
            pass

    def _scan_pages(self, pages_dir: Path) -> list[PageIndexEntry]:
        """扫描 pages/ 目录，收集页面信息."""
        entries: list[PageIndexEntry] = []

        for md_file in sorted(pages_dir.rglob("*.md")):
            relative_path = md_file.relative_to(pages_dir).as_posix()
            try:
                content = md_file.read_text(encoding="utf-8")
                frontmatter, body = self._extract_frontmatter(content)

                title = self._extract_title(content, frontmatter)
                page_type = frontmatter.get("type", "normal")
                summary = self._extract_summary(body)
                updated_at = frontmatter.get("updated", "")
                if not updated_at:
                    updated_at = frontmatter.get("created", "")

                entries.append(PageIndexEntry(
                    title=title,
                    page_type=page_type,
                    summary=summary,
                    relative_path=relative_path,
                    updated_at=str(updated_at),
                ))
            except Exception:
                continue

        return entries

    def _generate_index_content(self, entries: list[PageIndexEntry], wiki_slug: str) -> str:
        """生成 index.md 内容."""
        lines: list[str] = [
            f"# {wiki_slug}",
            "",
            "> Wiki 内容目录，由系统自动维护。",
            "",
        ]

        # 按类型分组
        groups: dict[str, list[PageIndexEntry]] = {}
        for entry in entries:
            groups.setdefault(entry.page_type, []).append(entry)

        # 按固定顺序输出类型组
        type_order = ["entity", "concept", "synthesis", "paper_review", "index", "log", "normal"]
        for page_type in type_order:
            if page_type not in groups:
                continue
            type_entries = groups.pop(page_type)
            lines.append(f"## {page_type.capitalize()} Pages")
            lines.append("")
            for entry in type_entries:
                lines.append(f"- [{entry.title}](pages/{entry.relative_path}) — {entry.summary}")
                if entry.updated_at:
                    lines.append(f"  > 最后更新: {entry.updated_at}")
            lines.append("")

        # 输出剩余未定义类型
        for page_type, type_entries in sorted(groups.items()):
            lines.append(f"## {page_type.capitalize()} Pages")
            lines.append("")
            for entry in type_entries:
                lines.append(f"- [{entry.title}](pages/{entry.relative_path}) — {entry.summary}")
                if entry.updated_at:
                    lines.append(f"  > 最后更新: {entry.updated_at}")
            lines.append("")

        return "\n".join(lines) + "\n"

    @staticmethod
    def _extract_frontmatter(content: str) -> tuple[dict, str]:
        """提取 frontmatter 和正文."""
        if content.startswith("---"):
            parts = content.split("---", 2)
            if len(parts) >= 3:
                try:
                    frontmatter = yaml.safe_load(parts[1]) or {}
                    return frontmatter, parts[2]
                except Exception:
                    pass
        return {}, content

    @staticmethod
    def _extract_title(content: str, frontmatter: dict) -> str:
        """提取页面标题."""
        if "title" in frontmatter:
            return str(frontmatter["title"])
        match = re.search(r"^#\s+(.+)$", content, re.MULTILINE)
        if match:
            return match.group(1).strip()
        return "Untitled"

    @staticmethod
    def _extract_summary(body: str, max_len: int = 80) -> str:
        """提取一句话摘要.

        优先从 "## 概述" / "## Overview" 段落提取第一句。
        否则取正文第一段第一句。
        """
        # 尝试匹配概述段落
        overview_match = re.search(
            r"##\s*(?:概述|Overview|Summary)\s*\n+(.*?)(?:\n##|\n\n|\Z)",
            body,
            re.DOTALL | re.IGNORECASE,
        )
        if overview_match:
            text = overview_match.group(1).strip()
            # 取第一句
            first_sentence = re.split(r"[。\.\n]", text, maxsplit=1)[0].strip()
            if first_sentence:
                return first_sentence[:max_len] + ("..." if len(first_sentence) > max_len else "")

        #  fallback：取正文第一段第一句
        paragraphs = [p.strip() for p in body.split("\n\n") if p.strip()]
        for para in paragraphs:
            # 跳过标题行和空行
            if para.startswith("#"):
                continue
            first_sentence = re.split(r"[。\.\n]", para, maxsplit=1)[0].strip()
            if first_sentence:
                return first_sentence[:max_len] + ("..." if len(first_sentence) > max_len else "")

        return ""


# ---------------------------------------------------------------------------
# WikiLogAppender
# ---------------------------------------------------------------------------


class WikiLogAppender:
    """Ingest/Query/Lint 完成后自动追加 log.md.

    格式: [timestamp] [操作类型] [wiki_id] [source_id/job_id] [状态] [摘要]
    log.md 保留最近 1000 条，超出时归档到 log-archive/{year}-{month}.md
    """

    MAX_ENTRIES = 1000

    def __init__(self, wiki_fs: WikiFS) -> None:
        self.wiki_fs = wiki_fs

    def append(
        self,
        wiki_id: str,
        operation_type: str,
        job_id: str,
        status: str,
        summary: str,
        source_id: str | None = None,
    ) -> None:
        """追加一条日志记录.

        Args:
            wiki_id: wiki slug
            operation_type: 'ingest' | 'query' | 'lint' | 'archive' | 'edit'
            job_id: 任务 ID
            status: 'done' | 'failed' | 'pending_review'
            summary: 操作摘要
            source_id: 关联 source ID（可选）
        """
        try:
            paths = self.wiki_fs.get_wiki(wiki_id)
        except Exception:
            return

        now = datetime.now(timezone.utc)
        timestamp = now.strftime("%Y-%m-%d %H:%M:%S")
        ref_id = source_id or job_id

        log_line = f"- [{timestamp}] [{operation_type}] [{wiki_id}] [{ref_id}] [{status}] {summary}\n"

        # 读取现有日志
        existing_lines: list[str] = []
        if paths.log_path.exists():
            try:
                existing_text = paths.log_path.read_text(encoding="utf-8")
                existing_lines = existing_text.splitlines(keepends=True)
            except Exception:
                pass

        # 找到日志正文起始位置（跳过标题行）
        header_lines: list[str] = []
        body_lines: list[str] = []
        in_body = False
        for line in existing_lines:
            if not in_body and line.strip() and not line.startswith("#"):
                in_body = True
            if not in_body:
                header_lines.append(line)
            else:
                body_lines.append(line)

        # 追加新行
        body_lines.append(log_line)

        # 检查是否超出最大条目数
        entry_lines = [l for l in body_lines if l.strip().startswith("-")]
        if len(entry_lines) > self.MAX_ENTRIES:
            # 归档旧日志
            self._archive_old_logs(paths, body_lines, now)
            # 只保留最近的 MAX_ENTRIES 条
            body_lines = body_lines[-self.MAX_ENTRIES:]

        # 写回文件
        new_content = "".join(header_lines) + "".join(body_lines)
        self.wiki_fs.safe_write(paths.log_path, new_content)

        # 自动 git commit
        try:
            self.wiki_fs.git_commit(
                paths.base_path,
                f"Auto-append log: {operation_type} {status}",
                author="llm-wiki",
            )
        except Exception:
            pass

    def _archive_old_logs(self, paths, body_lines: list[str], now: datetime) -> None:
        """将超出限制的日志归档到 log-archive/."""
        archive_dir = paths.base_path / "log-archive"
        archive_dir.mkdir(parents=True, exist_ok=True)

        archive_name = now.strftime("%Y-%m")
        archive_path = archive_dir / f"{archive_name}.md"

        # 取超出部分
        excess_lines = body_lines[: -(self.MAX_ENTRIES)]
        archive_content = f"# Log Archive: {archive_name}\n\n"
        archive_content += "".join(excess_lines)

        if archive_path.exists():
            existing = archive_path.read_text(encoding="utf-8")
            archive_content = existing + "\n" + "".join(excess_lines)

        self.wiki_fs.safe_write(archive_path, archive_content)


# ---------------------------------------------------------------------------
# WorkflowHooks
# ---------------------------------------------------------------------------


class WorkflowHooks:
    """钩子注册与触发机制.

    事件类型:
    - 'ingest.complete': Ingest 工作流完成
    - 'query.complete': Query 工作流完成
    - 'lint.complete': Lint 工作流完成
    - 'pending.commit': Pending 变更被提交
    """

    def __init__(self, wiki_fs: WikiFS) -> None:
        self.wiki_fs = wiki_fs
        self.hooks: dict[str, list[Callable]] = {}
        self._index_updater = WikiIndexUpdater(wiki_fs)
        self._log_appender = WikiLogAppender(wiki_fs)

    def register(self, event: str, handler: Callable) -> None:
        """注册钩子.

        Args:
            event: 事件名称，如 'ingest.complete'
            handler: 回调函数，签名: handler(context: dict) -> None
        """
        if event not in self.hooks:
            self.hooks[event] = []
        self.hooks[event].append(handler)

    def unregister(self, event: str, handler: Callable) -> None:
        """注销钩子."""
        if event in self.hooks and handler in self.hooks[event]:
            self.hooks[event].remove(handler)

    def trigger(self, event: str, context: dict) -> None:
        """触发钩子.

        Args:
            event: 事件名称
            context: 上下文数据，包含 wiki_id, job_id, status 等
        """
        # 先执行内置钩子
        self._run_builtin_hooks(event, context)

        # 再执行用户注册的钩子
        for handler in self.hooks.get(event, []):
            try:
                handler(context)
            except Exception:
                # 钩子失败不阻断主流程
                pass

    def _run_builtin_hooks(self, event: str, context: dict) -> None:
        """执行内置自动维护钩子."""
        wiki_id = context.get("wiki_id", "")
        if not wiki_id:
            return

        if event in ("ingest.complete", "query.complete", "lint.complete", "pending.commit"):
            # 更新 index.md
            try:
                self._index_updater.update(wiki_id)
            except Exception:
                pass

            # 追加 log.md
            try:
                job_id = context.get("job_id", "")
                status = context.get("status", "done")
                summary = context.get("summary", "")
                source_id = context.get("source_id")
                operation_type = event.split(".")[0]

                self._log_appender.append(
                    wiki_id=wiki_id,
                    operation_type=operation_type,
                    job_id=job_id,
                    status=status,
                    summary=summary,
                    source_id=source_id,
                )
            except Exception:
                pass
