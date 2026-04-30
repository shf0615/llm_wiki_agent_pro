"""内存搜索索引——启动时从文件系统构建.

参照架构文档 §3.2 IndexService 职责 + §10.2.2 MemoryIndex 数据结构 + §10.4 编码规范.
"""

from __future__ import annotations

import json
import math
import re
import uuid
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Optional

from llm_wiki.models import LinkGraph, MemoryIndex, PageInfo, SearchResult


class _DateTimeEncoder(json.JSONEncoder):
    """JSON 编码器，支持 datetime 和 date 对象."""

    def default(self, obj):
        if isinstance(obj, datetime):
            return obj.isoformat()
        if isinstance(obj, date):
            return obj.isoformat()
        return super().default(obj)


# 索引序列化版本号，用于兼容性检查
_INDEX_VERSION = 1

# 内部链接正则：[[page-path]] 或 [[page-path|显示文本]]
_WIKI_LINK_RE = re.compile(r"\[\[([^|\]]+)(?:\|[^\]]*)?\]\]")

# 分词正则：匹配英文单词、中文字符、数字
# 英文按单词，中文按字，数字保留
_TOKEN_RE = re.compile(r"[a-zA-Z]+|\d+|[一-鿿]")


def _tokenize(text: str) -> dict[str, int]:
    """分词并统计词频.

    - 英文转为小写，按空格/标点分割
    - 中文按单个字符分割
    - 返回 {词: 出现次数}
    """
    terms: dict[str, int] = {}
    for match in _TOKEN_RE.finditer(text):
        term = match.group().lower()
        if len(term) >= 1:
            terms[term] = terms.get(term, 0) + 1
    return terms


def _parse_wiki_links(content: str) -> list[str]:
    """解析 markdown 中的 [[page-path|标题]] 内部链接.

    - page-path 使用相对路径（如 entities/Transformer.md）
    - 如果路径不含 .md 后缀，自动补全
    - 返回去重后的页面路径列表
    """
    links: list[str] = []
    seen: set[str] = set()
    for match in _WIKI_LINK_RE.finditer(content):
        page_path = match.group(1).strip()
        # 统一使用 POSIX 路径分隔符
        page_path = page_path.replace("\\", "/")
        if not page_path.endswith(".md"):
            page_path += ".md"
        if page_path not in seen:
            seen.add(page_path)
            links.append(page_path)
    return links


def _extract_frontmatter(content: str) -> tuple[dict, str]:
    """从 markdown 内容中提取 frontmatter 和正文.

    返回 (frontmatter_dict, body_text).
    """
    if content.startswith("---"):
        parts = content.split("---", 2)
        if len(parts) >= 3:
            try:
                import yaml

                frontmatter = yaml.safe_load(parts[1]) or {}
                body = parts[2]
                return frontmatter, body
            except Exception:
                pass
    return {}, content


def _extract_title(content: str, frontmatter: dict) -> str:
    """从内容中提取标题.

    优先使用 frontmatter 中的 title，其次从正文第一个 # 标题提取.
    """
    if "title" in frontmatter:
        return str(frontmatter["title"])
    match = re.search(r"^#\s+(.+)$", content, re.MULTILINE)
    if match:
        return match.group(1).strip()
    return "Untitled"


def _count_words(content: str) -> int:
    """统计字数/词数.

    - 中文按字计数
    - 英文按单词计数
    """
    # 移除 frontmatter
    _, body = _extract_frontmatter(content)
    # 中文字符数
    cn_chars = len(re.findall(r"[一-鿿]", body))
    # 英文单词数
    en_words = len(re.findall(r"[a-zA-Z]+", body))
    return cn_chars + en_words


def _parse_datetime(value) -> datetime:
    """解析 datetime 值，支持字符串和 datetime 对象."""
    if isinstance(value, datetime):
        return value
    if isinstance(value, str):
        # 尝试 ISO 格式
        try:
            return datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            pass
    return datetime.now(timezone.utc)


class IndexService:
    """索引服务——封装 MemoryIndex 的构建、查询、维护.

    提供高层 API 供 PageService、WikiService 等调用.
    """

    def __init__(self):
        self.index = MemoryIndex()

    # ------------------------------------------------------------------
    # 构建与加载
    # ------------------------------------------------------------------

    def build_from_wiki(self, wiki_path: Path, wiki_id: str) -> None:
        """扫描 wiki pages/ 目录，构建完整索引.

        Args:
            wiki_path: wiki 根目录路径（如 .../wikis/ai-research/）
            wiki_id: wiki 的 UUID
        """
        pages_dir = wiki_path / "pages"
        if not pages_dir.exists():
            return

        # 先收集所有文件路径，避免 rglob 遍历和索引更新交叉
        md_files = list(pages_dir.rglob("*.md"))

        for md_file in md_files:
            relative_path = md_file.relative_to(pages_dir).as_posix()
            try:
                content = md_file.read_text(encoding="utf-8")
                frontmatter, _ = _extract_frontmatter(content)
                self._add_page_build(relative_path, content, frontmatter, wiki_id)
            except Exception:
                # 跳过无法读取的文件
                continue

        # 所有页面加载完成后，统一构建链接图的 incoming 关系
        self._finalize_link_graph()

    def load_or_build(
        self,
        wiki_path: Path,
        wiki_id: str,
        index_path: Optional[Path] = None,
    ) -> bool:
        """尝试加载缓存索引，如过期或不存在则重建.

        Args:
            wiki_path: wiki 根目录
            wiki_id: wiki UUID
            index_path: 索引缓存文件路径，默认 wiki_path/.wiki-meta/search-index.json

        Returns:
            True 表示从缓存加载成功，False 表示已重建
        """
        if index_path is None:
            index_path = wiki_path / ".wiki-meta" / "search-index.json"

        # 尝试反序列化
        if index_path.exists():
            if self.deserialize(index_path, wiki_path):
                return True

        # 缓存不存在或过期，重建
        self.index = MemoryIndex()
        self.build_from_wiki(wiki_path, wiki_id)
        self.serialize(index_path)
        return False

    # ------------------------------------------------------------------
    # 页面索引操作（增量更新）
    # ------------------------------------------------------------------

    def _add_page_build(
        self,
        page_path: str,
        content: str,
        frontmatter: dict,
        wiki_id: str,
    ) -> None:
        """批量构建时添加页面（不立即更新链接图的 incoming 关系）."""
        # 分词
        terms = _tokenize(content)
        self.index.page_terms[page_path] = terms

        # 更新倒排索引
        for term in terms:
            if term not in self.index.term_pages:
                self.index.term_pages[term] = set()
            self.index.term_pages[term].add(page_path)

        # 解析内部链接
        outgoing_links = _parse_wiki_links(content)

        # 提取元数据
        title = _extract_title(content, frontmatter)
        page_type = frontmatter.get("type", "normal")
        status = frontmatter.get("status", "normal")
        source_refs = frontmatter.get("sources", []) or []
        if isinstance(source_refs, str):
            source_refs = [source_refs]
        word_count = _count_words(content)
        created_at = _parse_datetime(frontmatter.get("created", datetime.now(timezone.utc)))
        updated_at = _parse_datetime(frontmatter.get("updated", datetime.now(timezone.utc)))

        # 生成或复用 page id
        page_id = frontmatter.get("id", str(uuid.uuid4()))

        page_info = PageInfo(
            id=page_id,
            wiki_id=wiki_id,
            relative_path=page_path,
            title=title,
            page_type=page_type,
            status=status,
            source_refs=source_refs,
            outgoing_links=outgoing_links,
            incoming_links=[],
            word_count=word_count,
            frontmatter=frontmatter,
            created_at=created_at,
            updated_at=updated_at,
        )
        self.index.page_info[page_path] = page_info
        self.index.total_docs += 1

        # 仅记录 outgoing 链接，不立即更新双向关系
        if page_path not in self.index.link_graph:
            self.index.link_graph[page_path] = LinkGraph()
        self.index.link_graph[page_path].outgoing = set(outgoing_links)

    def _finalize_link_graph(self) -> None:
        """批量构建完成后，统一计算 doc_freq 和链接图的 incoming 关系."""
        # 计算文档频率
        self.index.doc_freq = {
            term: len(pages)
            for term, pages in self.index.term_pages.items()
        }

        # 构建 incoming 链接（先收集所有新节点，避免迭代时修改字典）
        new_incoming: dict[str, set[str]] = {}
        for page_path, lg in self.index.link_graph.items():
            for target in lg.outgoing:
                new_incoming.setdefault(target, set()).add(page_path)

        for target, sources in new_incoming.items():
            if target not in self.index.link_graph:
                self.index.link_graph[target] = LinkGraph()
            self.index.link_graph[target].incoming.update(sources)

        # 更新所有 PageInfo 的 incoming_links
        for path, info in self.index.page_info.items():
            if path in self.index.link_graph:
                info.incoming_links = list(self.index.link_graph[path].incoming)

    def add_page(
        self,
        page_path: str,
        content: str,
        frontmatter: dict,
        wiki_id: str,
    ) -> None:
        """增量添加页面到索引.

        如果页面已存在，先移除旧条目.
        """
        # 如果已存在，先移除
        if page_path in self.index.page_info:
            self.remove_page(page_path)

        # 分词
        terms = _tokenize(content)
        self.index.page_terms[page_path] = terms

        # 更新倒排索引和文档频率
        for term in terms:
            if term not in self.index.term_pages:
                self.index.term_pages[term] = set()
            self.index.term_pages[term].add(page_path)
            self.index.doc_freq[term] = self.index.doc_freq.get(term, 0) + 1

        # 解析内部链接
        outgoing_links = _parse_wiki_links(content)

        # 提取元数据
        title = _extract_title(content, frontmatter)
        page_type = frontmatter.get("type", "normal")
        status = frontmatter.get("status", "normal")
        source_refs = frontmatter.get("sources", []) or []
        if isinstance(source_refs, str):
            source_refs = [source_refs]
        word_count = _count_words(content)
        created_at = _parse_datetime(frontmatter.get("created", datetime.now(timezone.utc)))
        updated_at = _parse_datetime(frontmatter.get("updated", datetime.now(timezone.utc)))

        # 生成或复用 page id
        page_id = frontmatter.get("id", str(uuid.uuid4()))

        page_info = PageInfo(
            id=page_id,
            wiki_id=wiki_id,
            relative_path=page_path,
            title=title,
            page_type=page_type,
            status=status,
            source_refs=source_refs,
            outgoing_links=outgoing_links,
            incoming_links=[],
            word_count=word_count,
            frontmatter=frontmatter,
            created_at=created_at,
            updated_at=updated_at,
        )
        self.index.page_info[page_path] = page_info
        self.index.total_docs += 1

        # 更新链接图
        self._update_link_graph(page_path, outgoing_links)

    def update_page(
        self,
        page_path: str,
        content: str,
        frontmatter: dict,
        wiki_id: str,
    ) -> None:
        """更新页面索引（先移除旧条目，再添加新条目）."""
        self.add_page(page_path, content, frontmatter, wiki_id)

    def remove_page(self, page_path: str) -> None:
        """从索引中移除页面."""
        if page_path not in self.index.page_info:
            return

        # 移除倒排索引
        terms = self.index.page_terms.pop(page_path, {})
        for term in terms:
            if term in self.index.term_pages:
                self.index.term_pages[term].discard(page_path)
                if not self.index.term_pages[term]:
                    del self.index.term_pages[term]
            self.index.doc_freq[term] = self.index.doc_freq.get(term, 0) - 1
            if self.index.doc_freq.get(term, 0) <= 0:
                self.index.doc_freq.pop(term, None)

        # 移除链接图关系
        if page_path in self.index.link_graph:
            link_graph = self.index.link_graph[page_path]
            # 从被链接页面的 incoming 中移除
            for target in list(link_graph.outgoing):
                if target in self.index.link_graph:
                    self.index.link_graph[target].incoming.discard(page_path)
            # 从链接到本页面的页面的 outgoing 中移除
            for source in list(link_graph.incoming):
                if source in self.index.link_graph:
                    self.index.link_graph[source].outgoing.discard(page_path)
                # 同时更新对应 PageInfo 的 outgoing_links
                if source in self.index.page_info:
                    self.index.page_info[source].outgoing_links = [
                        l for l in self.index.page_info[source].outgoing_links if l != page_path
                    ]
            del self.index.link_graph[page_path]

        # 移除页面信息
        self.index.page_info.pop(page_path, None)
        self.index.total_docs = max(0, self.index.total_docs - 1)

    def update_links(self, page_path: str, outgoing: list[str]) -> None:
        """更新页面链接关系（直接指定 outgoing 链接列表）."""
        self._update_link_graph(page_path, outgoing)
        if page_path in self.index.page_info:
            self.index.page_info[page_path].outgoing_links = outgoing

    def _update_link_graph(self, page_path: str, outgoing: list[str]) -> None:
        """更新链接图的双向关系."""
        # 初始化或获取当前页面的 LinkGraph
        if page_path not in self.index.link_graph:
            self.index.link_graph[page_path] = LinkGraph()

        old_outgoing = set(self.index.link_graph[page_path].outgoing)
        new_outgoing = set(outgoing)

        # 移除旧链接
        for target in old_outgoing - new_outgoing:
            self.index.link_graph[page_path].outgoing.discard(target)
            if target in self.index.link_graph:
                self.index.link_graph[target].incoming.discard(page_path)

        # 添加新链接
        for target in new_outgoing:
            self.index.link_graph[page_path].outgoing.add(target)
            if target not in self.index.link_graph:
                self.index.link_graph[target] = LinkGraph()
            self.index.link_graph[target].incoming.add(page_path)

        # 更新所有 PageInfo 的 incoming_links
        for path, info in self.index.page_info.items():
            if path in self.index.link_graph:
                info.incoming_links = list(self.index.link_graph[path].incoming)

    # ------------------------------------------------------------------
    # 搜索
    # ------------------------------------------------------------------

    def search(self, query: str, top_k: int = 10) -> list[SearchResult]:
        """基于 TF-IDF 的关键词搜索，返回高亮片段.

        TF = 词在文档中出现次数 / 文档总词数
        IDF = log(总文档数 / (包含该词的文档数 + 1))
        得分 = sum(TF * IDF for each query term) + 标题匹配奖励
        """
        query_terms = _tokenize(query)
        if not query_terms or self.index.total_docs == 0:
            return []

        # 收集候选页面（至少包含一个查询词的页面）
        candidate_pages: set[str] = set()
        for term in query_terms:
            candidate_pages.update(self.index.term_pages.get(term, set()))

        # 预计算共享的 IDF 值和查询归一化因子
        idf_cache: dict[str, float] = {}
        for term in query_terms:
            df = self.index.doc_freq.get(term, 0)
            idf_cache[term] = math.log(self.index.total_docs / (df + 1)) + 1

        # 计算每个候选页面的 TF-IDF 得分
        scores: dict[str, float] = {}
        for page_path in candidate_pages:
            page_terms = self.index.page_terms.get(page_path, {})
            total_terms_in_doc = sum(page_terms.values())
            if total_terms_in_doc == 0:
                continue

            score = 0.0
            for term, qtf in query_terms.items():
                tf = page_terms.get(term, 0)
                if tf == 0:
                    continue
                tf_norm = tf / total_terms_in_doc
                score += tf_norm * idf_cache[term] * qtf

            # 标题匹配奖励：查询词出现在标题中给予显著加分
            info = self.index.page_info.get(page_path)
            if info:
                title_lower = info.title.lower()
                title_matches = sum(1 for t in query_terms if t in title_lower)
                if title_matches > 0:
                    score *= (1.0 + 2.0 * title_matches / len(query_terms))

            if score > 0:
                scores[page_path] = score

        # 按得分排序，取 top_k
        sorted_pages = sorted(scores.items(), key=lambda x: x[1], reverse=True)[:top_k]

        results: list[SearchResult] = []
        for page_path, score in sorted_pages:
            info = self.index.page_info.get(page_path)
            if not info:
                continue

            highlights = self._extract_highlights(page_path, list(query_terms.keys()))
            results.append(
                SearchResult(
                    page_path=page_path,
                    title=info.title,
                    score=round(score, 6),
                    highlights=highlights,
                )
            )

        return results

    def _extract_highlights(self, page_path: str, query_terms: list[str]) -> list[str]:
        """提取含查询词的上下文片段作为高亮."""
        info = self.index.page_info.get(page_path)
        if not info:
            return []

        # 尝试从 frontmatter 中恢复原始内容（或通过文件读取）
        # 由于索引不缓存完整内容，这里基于 page_terms 和 query_terms 生成简单摘要
        # 实际高亮需要原始内容，这里返回标题匹配或通用提示
        highlights: list[str] = []
        title_lower = info.title.lower()
        for term in query_terms:
            if term.lower() in title_lower:
                highlights.append(f"标题匹配: {info.title}")
                break

        if not highlights:
            highlights.append(f"页面: {info.title} ({info.word_count} 字)")

        return highlights[:3]

    # ------------------------------------------------------------------
    # 查询接口
    # ------------------------------------------------------------------

    def get_page_info(self, page_path: str) -> Optional[PageInfo]:
        """获取页面元数据."""
        return self.index.page_info.get(page_path)

    def get_incoming_links(self, page_path: str) -> list[str]:
        """获取链接到指定页面的页面列表."""
        if page_path in self.index.link_graph:
            return list(self.index.link_graph[page_path].incoming)
        return []

    def get_outgoing_links(self, page_path: str) -> list[str]:
        """获取指定页面链接到的页面列表."""
        if page_path in self.index.link_graph:
            return list(self.index.link_graph[page_path].outgoing)
        return []

    def get_stats(self) -> dict:
        """返回索引统计信息."""
        total_links = sum(
            len(lg.outgoing) for lg in self.index.link_graph.values()
        )
        broken_links = 0
        for lg in self.index.link_graph.values():
            for target in lg.outgoing:
                if target not in self.index.page_info:
                    broken_links += 1

        return {
            "total_pages": self.index.total_docs,
            "total_terms": len(self.index.term_pages),
            "total_links": total_links,
            "broken_links": broken_links,
        }

    # ------------------------------------------------------------------
    # 序列化 / 反序列化
    # ------------------------------------------------------------------

    def serialize(self, index_path: Path) -> None:
        """序列化索引到 JSON.

        格式参照架构文档 §10.2.2 search-index.json 定义.
        """
        index_path.parent.mkdir(parents=True, exist_ok=True)

        data = {
            "version": _INDEX_VERSION,
            "built_at": datetime.now(timezone.utc).isoformat(),
            "total_docs": self.index.total_docs,
            "term_pages": {
                term: sorted(list(pages))
                for term, pages in self.index.term_pages.items()
            },
            "page_terms": dict(self.index.page_terms),
            "page_info": {},
            "link_graph": {},
        }

        for path, info in self.index.page_info.items():
            data["page_info"][path] = {
                "id": info.id,
                "wiki_id": info.wiki_id,
                "title": info.title,
                "page_type": info.page_type,
                "status": info.status,
                "source_refs": info.source_refs,
                "outgoing_links": info.outgoing_links,
                "incoming_links": info.incoming_links,
                "word_count": info.word_count,
                "frontmatter": info.frontmatter,
                "created_at": info.created_at.isoformat(),
                "updated_at": info.updated_at.isoformat(),
            }

        for path, lg in self.index.link_graph.items():
            data["link_graph"][path] = {
                "outgoing": sorted(list(lg.outgoing)),
                "incoming": sorted(list(lg.incoming)),
            }

        # 原子写入
        temp_path = index_path.with_suffix(".tmp")
        temp_path.write_text(
            json.dumps(data, ensure_ascii=False, indent=2, cls=_DateTimeEncoder),
            encoding="utf-8",
        )
        temp_path.replace(index_path)
        # 确保 mtime 更新，避免 replace 保留旧时间戳
        import os
        os.utime(index_path, None)

    def deserialize(self, index_path: Path, wiki_path: Optional[Path] = None) -> bool:
        """从 JSON 加载索引，返回是否成功.

        如果提供了 wiki_path，会检查索引文件时间戳 vs 最新页面文件，
        过时则返回 False 要求重建.
        """
        try:
            data = json.loads(index_path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, FileNotFoundError):
            return False

        # 版本检查
        if data.get("version") != _INDEX_VERSION:
            return False

        # 时间戳检查
        if wiki_path is not None:
            if not self._is_index_fresh(index_path, wiki_path):
                return False

        # 重建索引
        self.index = MemoryIndex()
        self.index.total_docs = data.get("total_docs", 0)

        # 加载倒排索引
        for term, pages in data.get("term_pages", {}).items():
            self.index.term_pages[term] = set(pages)

        # 加载页面词频
        self.index.page_terms = {
            k: {t: int(c) for t, c in v.items()}
            for k, v in data.get("page_terms", {}).items()
        }

        # 加载文档频率
        self.index.doc_freq = {
            term: len(pages) for term, pages in self.index.term_pages.items()
        }

        # 加载页面信息
        for path, info_data in data.get("page_info", {}).items():
            self.index.page_info[path] = PageInfo(
                id=info_data["id"],
                wiki_id=info_data.get("wiki_id", ""),
                relative_path=path,
                title=info_data["title"],
                page_type=info_data["page_type"],
                status=info_data["status"],
                source_refs=info_data.get("source_refs", []),
                outgoing_links=info_data.get("outgoing_links", []),
                incoming_links=info_data.get("incoming_links", []),
                word_count=info_data["word_count"],
                frontmatter=info_data.get("frontmatter", {}),
                created_at=_parse_datetime(info_data.get("created_at", "")),
                updated_at=_parse_datetime(info_data.get("updated_at", "")),
            )

        # 加载链接图
        for path, lg_data in data.get("link_graph", {}).items():
            self.index.link_graph[path] = LinkGraph(
                outgoing=set(lg_data.get("outgoing", [])),
                incoming=set(lg_data.get("incoming", [])),
            )

        return True

    def _is_index_fresh(self, index_path: Path, wiki_path: Path) -> bool:
        """检查索引是否比所有页面文件都新."""
        if not index_path.exists():
            return False

        index_mtime = index_path.stat().st_mtime
        pages_dir = wiki_path / "pages"
        if not pages_dir.exists():
            return True

        for md_file in pages_dir.rglob("*.md"):
            if md_file.stat().st_mtime > index_mtime:
                return False
        return True

    # ------------------------------------------------------------------
    # 批量操作
    # ------------------------------------------------------------------

    def get_all_page_paths(self) -> list[str]:
        """获取所有页面路径."""
        return list(self.index.page_info.keys())

    def get_pages_by_wiki(self, wiki_id: str) -> list[PageInfo]:
        """获取指定 wiki 的所有页面."""
        return [
            info for info in self.index.page_info.values() if info.wiki_id == wiki_id
        ]

    def clear(self) -> None:
        """清空索引."""
        self.index = MemoryIndex()
