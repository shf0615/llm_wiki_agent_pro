"""领域模型 —— 内存数据结构定义.

参照架构文档 §10.2.2 Python 数据结构.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Optional


@dataclass
class PageInfo:
    """内存中的页面元数据缓存.

    id vs relative_path 职责分离：
    - id: 全局唯一 UUID，生成后永不变。用于 API 引用、索引关联、链接图。
    - relative_path: 文件系统定位路径（如 "entities/Transformer.md"）。
      理论上可变（页面重命名），但 LLM 生成后通常不变。
    - 两者通常一一对应。relative_path 变更时，id 保持不变，
      需要同步更新所有引用该页面的链接和索引。
    """

    id: str                       # UUID v4，全局唯一，永不变
    wiki_id: str
    relative_path: str            # 文件系统路径，如 "entities/Transformer.md"
    title: str
    page_type: str                # 'entity' | 'concept' | 'synthesis' | 'index' | 'log'
    status: str                   # 'normal' | 'protected' | 'locked'
    source_refs: list[str]        # source IDs
    outgoing_links: list[str]
    incoming_links: list[str]
    word_count: int
    frontmatter: dict
    created_at: datetime
    updated_at: datetime


@dataclass
class LinkGraph:
    """页面链接关系图."""

    outgoing: set[str] = field(default_factory=set)   # 此页面链接到的其他页面
    incoming: set[str] = field(default_factory=set)   # 链接到此页面的其他页面


@dataclass
class MemoryIndex:
    """内存搜索索引 —— 启动时从文件系统构建."""

    # 倒排索引：词（小写）→ 页面路径集合
    term_pages: dict[str, set[str]] = field(default_factory=dict)

    # 页面词频：页面路径 → {词: 出现次数}
    page_terms: dict[str, dict[str, int]] = field(default_factory=dict)

    # 页面元数据缓存：页面路径 → PageInfo
    page_info: dict[str, PageInfo] = field(default_factory=dict)

    # 链接图：页面路径 → LinkGraph
    link_graph: dict[str, LinkGraph] = field(default_factory=dict)

    # 文档频率：词 → 包含该词的文档数（用于 TF-IDF）
    doc_freq: dict[str, int] = field(default_factory=dict)

    # 总文档数
    total_docs: int = 0

    def search(self, query: str, top_k: int = 10) -> list[SearchResult]:
        """基于 TF-IDF 的关键词搜索."""
        # 1. 分词
        # 2. 查倒排索引获取候选页面
        # 3. 计算每个候选页面的 TF-IDF 得分
        # 4. 按得分排序，返回 top_k
        raise NotImplementedError("MemoryIndex.search 由索引 Agent 实现")

    def add_page(self, page_path: str, content: str, frontmatter: dict) -> None:
        """增量添加页面到索引."""
        raise NotImplementedError("MemoryIndex.add_page 由索引 Agent 实现")

    def remove_page(self, page_path: str) -> None:
        """从索引中移除页面."""
        raise NotImplementedError("MemoryIndex.remove_page 由索引 Agent 实现")

    def update_links(self, page_path: str, outgoing: list[str]) -> None:
        """更新页面链接关系."""
        raise NotImplementedError("MemoryIndex.update_links 由索引 Agent 实现")


@dataclass
class SourceInfo:
    """Source 元数据."""

    id: str
    filename: str
    file_path: str              # 相对 wiki 根目录的路径
    file_size: int
    content_type: str
    extract_status: str         # 'pending' | 'extracting' | 'done' | 'failed'
    extracted_text_path: Optional[str]
    page_count: Optional[int]
    created_at: datetime


@dataclass
class PendingChange:
    """待确认变更."""

    id: str
    operation_type: str         # 'create' | 'update' | 'delete'
    target_path: str
    diff_content: str
    reason: str
    source_ref: Optional[str]
    status: str                 # 'pending' | 'approved' | 'rejected' | 'edited'
    created_at: datetime


@dataclass
class WikiInfo:
    """Wiki 信息."""

    id: str
    name: str
    slug: str
    base_path: str
    page_count: int
    source_count: int
    last_activity: Optional[datetime]
    created_at: datetime


@dataclass
class ChatMessage:
    """聊天消息."""

    role: str                   # 'user' | 'assistant' | 'system'
    content: str
    wiki_id: Optional[str]
    citations: list[str] = field(default_factory=list)
    timestamp: datetime = field(default_factory=lambda: datetime.now().astimezone())


@dataclass
class JobCheckpoint:
    """工作流检查点."""

    id: str
    type: str                   # 'ingest' | 'query' | 'lint'
    wiki_id: str
    source_ids: list[str]
    status: str                 # 'planning' | 'drafting' | 'pending_review' | 'committing' | 'done' | 'failed'
    current_step: int
    total_steps: int
    step_results: list[dict]
    created_at: datetime
    updated_at: datetime


@dataclass
class CostRecord:
    """单次 LLM 调用成本记录."""

    timestamp: datetime
    operation_type: str         # 'ingest' | 'query' | 'lint' | 'chat' | 'intent'
    wiki_id: Optional[str]
    source_id: Optional[str]
    job_id: Optional[str]
    model: str
    tokens_input: int
    tokens_output: int
    cost_usd: float
    latency_ms: int


@dataclass
class BudgetStatus:
    """预算状态."""

    month: str                  # "YYYY-MM"
    total_cost_usd: float
    total_tokens_input: int
    total_tokens_output: int
    budget_limit: float
    budget_usage_percent: float
    status: str                 # 'normal' | 'warning' | 'exceeded' | 'strict'


@dataclass
class SearchResult:
    """搜索结果."""

    page_path: str
    title: str
    score: float
    highlights: list[str]


@dataclass
class IntentResult:
    """意图识别结果."""

    intent: str                 # 'ingest' | 'query' | 'lint' | 'edit' | 'switch_wiki' | 'archive' | 'unknown'
    params: dict
    confidence: float
