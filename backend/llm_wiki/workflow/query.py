"""Query 工作流 —— Retrieve → Synthesize → Archive.

参照架构文档 §4.2 时序图 + §3.2 QueryWorkflow 职责 + §10.1.5 WebSocket 契约.
"""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

import yaml

from llm_wiki.fs import WikiFS
from llm_wiki.llm.models import LLMResponse
from llm_wiki.llm_client import LLMClient
from llm_wiki.memory_index import IndexService
from llm_wiki.models import PageInfo, PendingChange, SearchResult
from llm_wiki.schema_loader import SchemaLoader, SchemaRules
from llm_wiki.workflow.engine import StepResult, WorkflowStep


# ---------------------------------------------------------------------------
# 数据类
# ---------------------------------------------------------------------------


@dataclass
class PageDetail:
    """用于回答的源页面详情."""

    page_path: str
    title: str
    content: str
    page_type: str


@dataclass
class QueryResult:
    """Query 工作流执行结果."""

    answer: str
    citations: list[str]  # 引用的 wiki 页面路径
    source_pages: list[PageDetail]  # 用于回答的源页面
    archived: bool  # 是否已归档
    pending_id: str | None  # 归档的 pending ID


@dataclass
class ArchiveRequest:
    """归档请求参数."""

    wiki_id: str
    answer: str
    citations: list[str]
    title: str | None = None
    page_type: str = "synthesis"


# ---------------------------------------------------------------------------
# QueryWorkflow
# ---------------------------------------------------------------------------


class QueryWorkflow:
    """Query 工作流：Retrieve → Synthesize → Archive.

    设计说明：
    - Query 不经过完整的 WorkflowEngine（因为是即时响应，不需要 checkpoint）
    - 但使用相同的 WorkflowStep 模式组织代码（便于理解和维护一致性）
    - 流式输出通过 LLM Gateway 的 stream 参数实现
    """

    def __init__(
        self,
        llm_client: LLMClient,
        memory_index: IndexService,
        schema_loader: SchemaLoader,
        wiki_fs: WikiFS,
    ):
        self.llm_client = llm_client
        self.memory_index = memory_index
        self.schema_loader = schema_loader
        self.wiki_fs = wiki_fs

    # ------------------------------------------------------------------ #
    #  主入口
    # ------------------------------------------------------------------ #

    async def query(
        self,
        wiki_id: str,
        question: str,
        stream: bool = False,
        history: list[dict] | None = None,
    ) -> QueryResult | AsyncIterator[str]:
        """执行 Query，返回回答或流式输出迭代器.

        Args:
            wiki_id: wiki slug
            question: 用户问题
            stream: 是否流式输出
            history: 对话历史 [{"role": "user"|"assistant", "content": str}, ...]

        Returns:
            QueryResult（非流式）或 AsyncIterator[str]（流式）
        """
        # Phase 1: Retrieve
        retrieve_result = self._retrieve(wiki_id, question)

        if retrieve_result.empty:
            # wiki 页面和 source 均无任何相关内容
            empty_result = QueryResult(
                answer=(
                    "当前 wiki 为空，且没有找到相关的原始 source。\n\n"
                    "建议先上传并 Ingest 一些来源到 wiki，"
                    "这样我就能基于这些内容回答您的问题了。"
                ),
                citations=[],
                source_pages=[],
                archived=False,
                pending_id=None,
            )
            if stream:
                return self._stream_empty_result(empty_result)
            return empty_result

        # Phase 2: Synthesize
        schema_rules = self._load_schema(wiki_id)

        if stream:
            return self._synthesize_stream(
                wiki_id=wiki_id,
                question=question,
                source_pages=retrieve_result.source_pages,
                schema_rules=schema_rules,
                from_sources=retrieve_result.from_sources,
                history=history,
            )

        return await self._synthesize(
            wiki_id=wiki_id,
            question=question,
            source_pages=retrieve_result.source_pages,
            schema_rules=schema_rules,
            from_sources=retrieve_result.from_sources,
            history=history,
        )

    async def archive_answer(
        self,
        wiki_id: str,
        answer: str,
        citations: list[str],
        title: str | None = None,
        page_type: str = "synthesis",
    ) -> PendingChange:
        """将回答归档为 wiki 页面（创建 pending）.

        Args:
            wiki_id: wiki slug
            answer: 回答内容
            citations: 引用的 wiki 页面路径
            title: 页面标题（默认从回答第一行提取）
            page_type: 页面类型（默认 'synthesis'）

        Returns:
            PendingChange 对象
        """
        wiki_paths = self.wiki_fs.get_wiki(wiki_id)

        # 生成标题
        if not title:
            title = self._extract_title_from_answer(answer)

        # 生成页面路径
        page_path = self._generate_page_path(title, page_type, wiki_paths.pages_dir)

        # 生成 frontmatter
        now = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        frontmatter = {
            "type": page_type,
            "sources": [],
            "created": now,
            "updated": now,
            "tags": [],
            "status": "normal",
        }

        # 构建完整 markdown 内容
        content = self._build_page_content(title, frontmatter, answer, citations)

        # 生成 diff_content（统一 diff 格式，从 /dev/null 开始）
        diff_content = self._build_create_diff(page_path, content)

        pending_id = f"{datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:8]}"

        pending_change = PendingChange(
            id=pending_id,
            operation_type="create",
            target_path=page_path,
            diff_content=diff_content,
            reason=f"归档 Query 回答: {title}",
            source_ref=None,
            status="pending",
            created_at=datetime.now(timezone.utc),
        )

        # 写入 pending YAML 文件
        pending_file = wiki_paths.meta_dir / "pending" / f"{pending_id}.yaml"
        self._save_pending_yaml(pending_file, pending_change)

        return pending_change

    # ------------------------------------------------------------------ #
    #  Phase 1: Retrieve
    # ------------------------------------------------------------------ #

    @dataclass
    class _RetrieveResult:
        """检索阶段内部结果."""

        empty: bool
        source_pages: list[PageDetail] = field(default_factory=list)
        from_sources: bool = False  # 标记结果是否来自 source 回退检索

    def _retrieve(self, wiki_id: str, question: str) -> _RetrieveResult:
        """内存索引检索相关页面，wiki 页面为空时回退到 source 检索.

        1. 调用 MemoryIndex.search(query, top_k=10) 获取相关页面
        2. 读取相关页面的完整内容
        3. 如果 wiki 页面结果为空，回退到 source 提取文本检索
        """
        search_results = self.memory_index.search(question, top_k=10)

        if search_results:
            wiki_paths = self.wiki_fs.get_wiki(wiki_id)
            pages_dir = wiki_paths.pages_dir

            source_pages: list[PageDetail] = []
            for result in search_results:
                page_path = result.page_path
                full_path = pages_dir / page_path
                if not full_path.exists():
                    continue

                try:
                    content = full_path.read_text(encoding="utf-8")
                except Exception:
                    continue

                info = self.memory_index.get_page_info(page_path)
                title = info.title if info else result.title
                page_type = info.page_type if info else "normal"

                source_pages.append(PageDetail(
                    page_path=page_path,
                    title=title,
                    content=content,
                    page_type=page_type,
                ))

            if source_pages:
                return self._RetrieveResult(empty=False, source_pages=source_pages)

        # 回退：从 source 提取文本中检索
        source_pages = self._retrieve_from_sources(wiki_id, question)
        if source_pages:
            return self._RetrieveResult(empty=False, source_pages=source_pages, from_sources=True)

        return self._RetrieveResult(empty=True)

    def _retrieve_from_sources(self, wiki_id: str, question: str) -> list[PageDetail]:
        """从 source 提取文本中检索相关内容.

        策略：
        1. 读取 .wiki-meta/extracted/*.txt
        2. 对 question 做简单关键词分词匹配
        3. 提取匹配片段（关键词前后各 200 字符）
        4. 按匹配分数排序，返回 top-3
        """
        import re

        wiki_paths = self.wiki_fs.get_wiki(wiki_id)
        extracted_dir = wiki_paths.meta_dir / "extracted"

        if not extracted_dir.exists():
            return []

        # 分词：提取 >=2 字符的词
        keywords = [w.lower() for w in re.findall(r"\w+", question) if len(w) > 1]
        if not keywords:
            return []

        results: list[dict] = []
        for txt_file in extracted_dir.glob("*.txt"):
            try:
                content = txt_file.read_text(encoding="utf-8")
            except Exception:
                continue

            content_lower = content.lower()
            score = sum(1 for kw in keywords if kw in content_lower)
            if score == 0:
                continue

            # 提取匹配片段
            snippets: list[str] = []
            for kw in keywords:
                idx = content_lower.find(kw)
                if idx >= 0:
                    start = max(0, idx - 200)
                    end = min(len(content), idx + len(kw) + 200)
                    snippets.append(content[start:end])

            # 去重（前 50 字符作为 key）
            seen: set[str] = set()
            unique_snippets: list[str] = []
            for s in snippets:
                key = s[:50]
                if key not in seen:
                    seen.add(key)
                    unique_snippets.append(s)

            source_id = txt_file.stem
            results.append({
                "source_id": source_id,
                "score": score,
                "snippets": unique_snippets[:3],
            })

        if not results:
            return []

        # 按分数排序，取 top-3
        results.sort(key=lambda x: x["score"], reverse=True)

        source_pages: list[PageDetail] = []
        for r in results[:3]:
            combined = "\n...\n".join(r["snippets"])
            source_pages.append(PageDetail(
                page_path=f"sources/{r['source_id']}",
                title=f"Source: {r['source_id']}",
                content=combined,
                page_type="source",
            ))

        return source_pages

    # ------------------------------------------------------------------ #
    #  Phase 2: Synthesize
    # ------------------------------------------------------------------ #

    def _load_schema(self, wiki_id: str) -> SchemaRules:
        """加载当前 wiki 的 Schema.md."""
        try:
            wiki_paths = self.wiki_fs.get_wiki(wiki_id)
            return self.schema_loader.load(wiki_paths.schema_path)
        except Exception:
            return self.schema_loader.DEFAULT_RULES

    def _build_system_prompt(
        self,
        wiki_id: str,
        schema_rules: SchemaRules,
        source_pages: list[PageDetail],
        question: str,
        from_sources: bool = False,
    ) -> str:
        """构建 system prompt."""
        # 构建相关页面内容块
        page_contents = []
        for page in source_pages:
            page_contents.append(
                f"---\n"
                f"页面: {page.page_path}\n"
                f"标题: {page.title}\n"
                f"类型: {page.page_type}\n"
                f"---\n"
                f"{page.content}\n"
            )

        if from_sources:
            return (
                f"你是 {wiki_id} 的知识库助手。\n\n"
                f"注意：当前 wiki 中还没有构建好的知识页面，"
                f"以下内容是直接从原始 source 文档中提取的相关片段。"
                f"请基于这些原始内容回答问题，并在回答开头明确标注"
                f"「以下回答基于原始 source 文档」。\n\n"
                f"相关 source 片段：\n"
                f"{'\n'.join(page_contents)}\n\n"
                f"用户问题：{question}\n\n"
                f"要求：\n"
                f"1. 基于 source 片段综合回答，不要简单复制\n"
                f"2. 引用具体的 source 标识作为来源\n"
                f"3. 如果内容不完整，请诚实说明"
            )

        return (
            f"你是 {wiki_id} 的知识库助手。基于以下 wiki 页面内容回答问题。\n\n"
            f"Schema:\n"
            f"{schema_rules.query_prompt or schema_rules.ingest_prompt}\n\n"
            f"相关页面：\n"
            f"{'\n'.join(page_contents)}\n\n"
            f"用户问题：{question}\n\n"
            f"要求：\n"
            f"1. 基于 wiki 页面内容综合回答，不要简单复制\n"
            f"2. 引用具体的 wiki 页面路径作为来源\n"
            f"3. 如果页面内容有矛盾，指出并分析"
        )

    async def _synthesize(
        self,
        wiki_id: str,
        question: str,
        source_pages: list[PageDetail],
        schema_rules: SchemaRules,
        from_sources: bool = False,
        history: list[dict] | None = None,
    ) -> QueryResult:
        """非流式综合回答."""
        system_prompt = self._build_system_prompt(
            wiki_id=wiki_id,
            schema_rules=schema_rules,
            source_pages=source_pages,
            question=question,
            from_sources=from_sources,
        )

        messages: list[dict] = []
        if history:
            for msg in history:
                messages.append({"role": msg["role"], "content": msg["content"]})
        messages.append({"role": "user", "content": question})

        response = await self.llm_client.generate(
            messages=messages,
            system=system_prompt,
            stream=False,
            operation_type="query",
            wiki_id=wiki_id,
        )

        # 提取引用（从回答中解析，同时确保包含检索到的页面）
        citations = self._extract_citations(response.content, source_pages)

        return QueryResult(
            answer=response.content,
            citations=citations,
            source_pages=source_pages,
            archived=False,
            pending_id=None,
        )

    async def _synthesize_stream(
        self,
        wiki_id: str,
        question: str,
        source_pages: list[PageDetail],
        schema_rules: SchemaRules,
        from_sources: bool = False,
        history: list[dict] | None = None,
    ) -> AsyncIterator[str]:
        """流式综合回答.

        返回 AsyncIterator[str]，调用方负责收集完整回答。
        流式输出结束后，调用方需要自行处理归档逻辑（通过 archive_answer）。
        """
        system_prompt = self._build_system_prompt(
            wiki_id=wiki_id,
            schema_rules=schema_rules,
            source_pages=source_pages,
            question=question,
            from_sources=from_sources,
        )

        messages: list[dict] = []
        if history:
            for msg in history:
                messages.append({"role": msg["role"], "content": msg["content"]})
        messages.append({"role": "user", "content": question})

        stream_iter = await self.llm_client.generate(
            messages=messages,
            system=system_prompt,
            stream=True,
            operation_type="query",
            wiki_id=wiki_id,
        )

        # 直接 yield 流式输出
        async for chunk in stream_iter:
            yield chunk

    async def _stream_empty_result(self, result: QueryResult) -> AsyncIterator[str]:
        """空 wiki 时的流式输出（直接 yield 提示文本）."""
        yield result.answer

    # ------------------------------------------------------------------ #
    #  引用提取
    # ------------------------------------------------------------------ #

    def _extract_citations(
        self,
        answer: str,
        source_pages: list[PageDetail],
    ) -> list[str]:
        """从回答中提取引用的 wiki 页面路径.

        策略：
        1. 先从回答文本中匹配 [[page-path]] 或 `page-path` 格式的引用
        2. 再检查 source_pages 中是否有被明确提及的页面
        3. 返回去重后的页面路径列表
        """
        citations: set[str] = set()

        # 匹配 [[page-path]] 或 [[page-path|title]] 格式
        import re
        wiki_link_pattern = re.compile(r"\[\[([^|\]]+)(?:\|[^\]]*)?\]\]")
        for match in wiki_link_pattern.finditer(answer):
            page_path = match.group(1).strip()
            page_path = page_path.replace("\\", "/")
            if not page_path.endswith(".md"):
                page_path += ".md"
            citations.add(page_path)

        # 匹配 `entities/xxx.md` 或 `concepts/xxx.md` 等格式
        backtick_pattern = re.compile(r"`([^`]+\.md)`")
        for match in backtick_pattern.finditer(answer):
            citations.add(match.group(1).strip())

        # 匹配 "entities/xxx.md" 或 "concepts/xxx.md" 等被引号包裹的路径
        quote_pattern = re.compile(r'"([^"]+\.md)"')
        for match in quote_pattern.finditer(answer):
            citations.add(match.group(1).strip())

        # 如果回答中明确提到了 source_pages 中的页面标题或路径，也加入引用
        for page in source_pages:
            # 检查页面路径是否在回答中被提及
            if page.page_path in answer:
                citations.add(page.page_path)
            # 检查页面标题是否在回答中被提及
            if page.title in answer:
                citations.add(page.page_path)

        # 过滤：只保留实际存在于 source_pages 中的引用
        valid_paths = {p.page_path for p in source_pages}
        filtered = [c for c in citations if c in valid_paths]

        # 如果过滤后为空，但 source_pages 不为空，默认引用所有 source_pages
        if not filtered and source_pages:
            filtered = [p.page_path for p in source_pages]

        return filtered

    # ------------------------------------------------------------------ #
    #  归档辅助方法
    # ------------------------------------------------------------------ #

    def _extract_title_from_answer(self, answer: str) -> str:
        """从回答中提取标题（取第一行的非空内容）."""
        for line in answer.splitlines():
            line = line.strip()
            if line:
                # 移除 markdown 标题标记
                line = line.lstrip("# ").lstrip("## ").lstrip("### ")
                return line[:100]  # 限制长度
        return "归档回答"

    def _generate_page_path(self, title: str, page_type: str, pages_dir: Path) -> str:
        """根据标题和页面类型生成页面路径."""
        # 将标题转换为文件名（类似 slugify）
        import re
        safe_title = re.sub(r'[^\w\s-]', '', title).strip()
        safe_title = re.sub(r'[-\s]+', '-', safe_title)
        if not safe_title:
            safe_title = "untitled"

        # 根据页面类型确定目录
        type_dir = {
            "entity": "entities",
            "concept": "concepts",
            "synthesis": "syntheses",
        }.get(page_type, "syntheses")

        return f"pages/{type_dir}/{safe_title}.md"

    def _build_page_content(
        self,
        title: str,
        frontmatter: dict,
        answer: str,
        citations: list[str],
    ) -> str:
        """构建完整的 markdown 页面内容."""
        fm_lines = ["---"]
        for key, value in frontmatter.items():
            if isinstance(value, list):
                fm_lines.append(f"{key}: {value}")
            else:
                fm_lines.append(f"{key}: {value}")
        fm_lines.append("---")
        fm_lines.append("")
        fm_lines.append(f"# {title}")
        fm_lines.append("")
        fm_lines.append("## 概述")
        fm_lines.append("")
        # 取回答的第一段作为概述
        first_para = answer.split("\n\n")[0].strip()
        fm_lines.append(first_para)
        fm_lines.append("")
        fm_lines.append("## 正文")
        fm_lines.append("")
        fm_lines.append(answer)
        fm_lines.append("")

        if citations:
            fm_lines.append("## 关联页面")
            fm_lines.append("")
            for citation in citations:
                # 提取引用页面的标题
                citation_title = citation.split("/")[-1].replace(".md", "").replace("-", " ")
                fm_lines.append(f"- [[{citation}|{citation_title}]]")
            fm_lines.append("")

        return "\n".join(fm_lines)

    def _build_create_diff(self, page_path: str, content: str) -> str:
        """构建 create 类型的统一 diff."""
        lines = content.splitlines()
        diff_lines = [
            f"--- /dev/null",
            f"+++ {page_path}",
            f"@@ -0,0 +1,{len(lines)} @@",
        ]
        for line in lines:
            diff_lines.append(f"+{line}")
        return "\n".join(diff_lines)

    def _save_pending_yaml(self, pending_file: Path, pending_change: PendingChange) -> None:
        """保存 pending change 到 YAML 文件."""
        data = {
            "id": pending_change.id,
            "operation_type": pending_change.operation_type,
            "target_path": pending_change.target_path,
            "diff_content": pending_change.diff_content,
            "reason": pending_change.reason,
            "source_ref": pending_change.source_ref,
            "status": pending_change.status,
            "created_at": pending_change.created_at.isoformat(),
        }
        self.wiki_fs.safe_write(pending_file, yaml.safe_dump(data, allow_unicode=True, sort_keys=False))


# ---------------------------------------------------------------------------
# WorkflowStep 适配器（用于与 WorkflowEngine 集成）
# ---------------------------------------------------------------------------


class QueryRetrieveStep(WorkflowStep):
    """Query Phase 1: Retrieve —— 内存索引检索."""

    name = "query-retrieve"

    def __init__(
        self,
        memory_index: IndexService,
        wiki_fs: WikiFS,
    ):
        super().__init__()
        self.memory_index = memory_index
        self.wiki_fs = wiki_fs

    async def execute(self, context) -> StepResult:
        """执行检索步骤."""
        import re

        wiki_id = context.wiki_id
        question = context.data.get("question", "")

        search_results = self.memory_index.search(question, top_k=10)

        source_pages: list[dict] = []
        from_sources = False

        if search_results:
            wiki_paths = self.wiki_fs.get_wiki(wiki_id)
            pages_dir = wiki_paths.pages_dir

            for result in search_results:
                full_path = pages_dir / result.page_path
                if not full_path.exists():
                    continue
                try:
                    content = full_path.read_text(encoding="utf-8")
                except Exception:
                    continue

                info = self.memory_index.get_page_info(result.page_path)
                source_pages.append({
                    "page_path": result.page_path,
                    "title": info.title if info else result.title,
                    "content": content,
                    "page_type": info.page_type if info else "normal",
                })

        # wiki 页面为空时回退到 source 检索
        if not source_pages:
            wiki_paths = self.wiki_fs.get_wiki(wiki_id)
            extracted_dir = wiki_paths.meta_dir / "extracted"
            if extracted_dir.exists():
                keywords = [w.lower() for w in re.findall(r"\w+", question) if len(w) > 1]
                if keywords:
                    results: list[dict] = []
                    for txt_file in extracted_dir.glob("*.txt"):
                        try:
                            content = txt_file.read_text(encoding="utf-8")
                        except Exception:
                            continue
                        content_lower = content.lower()
                        score = sum(1 for kw in keywords if kw in content_lower)
                        if score == 0:
                            continue
                        snippets: list[str] = []
                        for kw in keywords:
                            idx = content_lower.find(kw)
                            if idx >= 0:
                                start = max(0, idx - 200)
                                end = min(len(content), idx + len(kw) + 200)
                                snippets.append(content[start:end])
                        seen: set[str] = set()
                        unique_snippets: list[str] = []
                        for s in snippets:
                            key = s[:50]
                            if key not in seen:
                                seen.add(key)
                                unique_snippets.append(s)
                        source_id = txt_file.stem
                        results.append({
                            "source_id": source_id,
                            "score": score,
                            "snippets": unique_snippets[:3],
                        })
                    if results:
                        results.sort(key=lambda x: x["score"], reverse=True)
                        for r in results[:3]:
                            combined = "\n...\n".join(r["snippets"])
                            source_pages.append({
                                "page_path": f"sources/{r['source_id']}",
                                "title": f"Source: {r['source_id']}",
                                "content": combined,
                                "page_type": "source",
                            })
                        from_sources = True

        return StepResult(
            status="done",
            result={
                "empty": len(source_pages) == 0,
                "source_pages": source_pages,
                "from_sources": from_sources,
            },
        )


class QuerySynthesizeStep(WorkflowStep):
    """Query Phase 2: Synthesize —— LLM 综合回答."""

    name = "query-synthesize"

    def __init__(
        self,
        llm_client: LLMClient,
        schema_loader: SchemaLoader,
        wiki_fs: WikiFS,
    ):
        super().__init__()
        self.llm_client = llm_client
        self.schema_loader = schema_loader
        self.wiki_fs = wiki_fs

    async def execute(self, context) -> StepResult:
        """执行综合回答步骤."""
        wiki_id = context.wiki_id
        question = context.data.get("question", "")
        source_pages_data = context.data.get("source_pages", [])
        from_sources = context.data.get("from_sources", False)

        if context.data.get("empty"):
            return StepResult(
                status="done",
                result={
                    "answer": (
                        "当前 wiki 为空，且没有找到相关的原始 source。\n\n"
                        "建议先上传并 Ingest 一些来源到 wiki，"
                        "这样我就能基于这些内容回答您的问题了。"
                    ),
                    "citations": [],
                },
            )

        # 加载 schema
        try:
            wiki_paths = self.wiki_fs.get_wiki(wiki_id)
            schema_rules = self.schema_loader.load(wiki_paths.schema_path)
        except Exception:
            schema_rules = self.schema_loader.DEFAULT_RULES

        # 构建 prompt
        page_contents = []
        for page in source_pages_data:
            page_contents.append(
                f"---\n"
                f"页面: {page['page_path']}\n"
                f"标题: {page['title']}\n"
                f"类型: {page['page_type']}\n"
                f"---\n"
                f"{page['content']}\n"
            )

        if from_sources:
            system_prompt = (
                f"你是 {wiki_id} 的知识库助手。\n\n"
                f"注意：当前 wiki 中还没有构建好的知识页面，"
                f"以下内容是直接从原始 source 文档中提取的相关片段。"
                f"请基于这些原始内容回答问题，并在回答开头明确标注"
                f"「以下回答基于原始 source 文档」。\n\n"
                f"相关 source 片段：\n"
                f"{'\n'.join(page_contents)}\n\n"
                f"用户问题：{question}\n\n"
                f"要求：\n"
                f"1. 基于 source 片段综合回答，不要简单复制\n"
                f"2. 引用具体的 source 标识作为来源\n"
                f"3. 如果内容不完整，请诚实说明"
            )
        else:
            system_prompt = (
                f"你是 {wiki_id} 的知识库助手。基于以下 wiki 页面内容回答问题。\n\n"
                f"Schema:\n"
                f"{schema_rules.query_prompt or schema_rules.ingest_prompt}\n\n"
                f"相关页面：\n"
                f"{'\n'.join(page_contents)}\n\n"
                f"用户问题：{question}\n\n"
                f"要求：\n"
                f"1. 基于 wiki 页面内容综合回答，不要简单复制\n"
                f"2. 引用具体的 wiki 页面路径作为来源\n"
                f"3. 如果页面内容有矛盾，指出并分析"
            )

        messages = [{"role": "user", "content": question}]

        response = await self.llm_client.generate(
            messages=messages,
            system=system_prompt,
            stream=False,
            operation_type="query",
            wiki_id=wiki_id,
        )

        # 提取引用
        citations = self._extract_citations(response.content, source_pages_data)

        return StepResult(
            status="done",
            result={
                "answer": response.content,
                "citations": citations,
            },
        )

    def _extract_citations(self, answer: str, source_pages: list[dict]) -> list[str]:
        """从回答中提取引用."""
        import re
        citations: set[str] = set()

        wiki_link_pattern = re.compile(r"\[\[([^|\]]+)(?:\|[^\]]*)?\]\]")
        for match in wiki_link_pattern.finditer(answer):
            page_path = match.group(1).strip()
            page_path = page_path.replace("\\", "/")
            if not page_path.endswith(".md"):
                page_path += ".md"
            citations.add(page_path)

        backtick_pattern = re.compile(r"`([^`]+\.md)`")
        for match in backtick_pattern.finditer(answer):
            citations.add(match.group(1).strip())

        quote_pattern = re.compile(r'"([^"]+\.md)"')
        for match in quote_pattern.finditer(answer):
            citations.add(match.group(1).strip())

        for page in source_pages:
            if page["page_path"] in answer or page["title"] in answer:
                citations.add(page["page_path"])

        valid_paths = {p["page_path"] for p in source_pages}
        filtered = [c for c in citations if c in valid_paths]

        if not filtered and source_pages:
            filtered = [p["page_path"] for p in source_pages]

        return filtered
