"""Agent skills — wiki-aware capabilities for the LLM agent.

Registers skills that let the agent:
- Search wiki pages (TF-IDF)
- Read page contents
- List pages / sources
- Execute bash commands
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from llm_wiki.fs import WikiFS
from llm_wiki.llm.tools.bash import BashTool
from llm_wiki.llm.tools.executor import ToolExecutor
from llm_wiki.llm.tools.skill import Skill, SkillRegistry, SkillTool
from llm_wiki.memory_index import IndexService


def build_agent_tools(
    wiki_fs: WikiFS,
    memory_index: IndexService,
    project_root: str | None = None,
    allow_dangerous_bash: bool = False,
) -> tuple[SkillRegistry, list[Any]]:
    """Build a ToolExecutor + SkillRegistry wired to wiki services.

    Returns:
        (tool_executor, skill_registry) — ready to be injected into ChatService.
    """
    registry = SkillRegistry()

    # ------------------------------------------------------------------ #
    #  Wiki skills
    # ------------------------------------------------------------------ #

    async def search_wiki(query: str, wiki_id: str, top_k: int = 5) -> str:
        """Search wiki pages by TF-IDF relevance."""
        if not query:
            return "Error: query is required"
        try:
            results = memory_index.search(query, wiki_id=wiki_id, top_k=top_k)
            if not results:
                return "No matching pages found."
            lines: list[str] = []
            for r in results:
                lines.append(
                    f"- {r.page_path} (score: {r.score:.3f})\n  snippet: {r.snippet[:200]}"
                )
            return "\n".join(lines)
        except Exception as e:
            return f"Error searching wiki: {type(e).__name__}: {e}"

    async def read_page(page_path: str, wiki_id: str) -> str:
        """Read the full content of a wiki page."""
        if not page_path:
            return "Error: page_path is required"
        # Normalise path
        page_path = page_path.replace("\\", "/")
        if not page_path.endswith(".md"):
            page_path += ".md"
        try:
            wiki_paths = wiki_fs.get_wiki(wiki_id)
            file_path = wiki_paths.pages_dir / page_path
            if not file_path.exists():
                return f"Error: page '{page_path}' not found in wiki '{wiki_id}'"
            return file_path.read_text(encoding="utf-8")
        except Exception as e:
            return f"Error reading page: {type(e).__name__}: {e}"

    async def list_pages(wiki_id: str) -> str:
        """List all pages in a wiki."""
        try:
            wiki_paths = wiki_fs.get_wiki(wiki_id)
            pages_dir = wiki_paths.pages_dir
            if not pages_dir.exists():
                return "No pages directory found."
            pages = sorted(
                str(p.relative_to(pages_dir))
                for p in pages_dir.rglob("*.md")
            )
            return json.dumps(pages, ensure_ascii=False, indent=2)
        except Exception as e:
            return f"Error listing pages: {type(e).__name__}: {e}"

    async def list_sources(wiki_id: str) -> str:
        """List all source files in a wiki."""
        try:
            wiki_paths = wiki_fs.get_wiki(wiki_id)
            sources_dir = wiki_paths.sources_dir
            if not sources_dir.exists():
                return "No sources directory found."
            sources = sorted(f.name for f in sources_dir.iterdir() if f.is_file())
            return json.dumps(sources, ensure_ascii=False, indent=2)
        except Exception as e:
            return f"Error listing sources: {type(e).__name__}: {e}"

    # ------------------------------------------------------------------ #
    #  Register
    # ------------------------------------------------------------------ #

    registry.register(
        Skill(
            name="search_wiki",
            description=(
                "Search wiki pages by relevance to a query. "
                "Returns matching page paths with relevance scores and text snippets. "
                "Use this when you need to find information in the wiki before answering."
            ),
            handler=search_wiki,
        )
    )

    registry.register(
        Skill(
            name="read_page",
            description=(
                "Read the full markdown content of a specific wiki page. "
                "Use this after search_wiki to get detailed content from a relevant page."
            ),
            handler=read_page,
        )
    )

    registry.register(
        Skill(
            name="list_pages",
            description="List all pages in the current wiki.",
            handler=list_pages,
        )
    )

    registry.register(
        Skill(
            name="list_sources",
            description="List all un-ingested source files in the current wiki.",
            handler=list_sources,
        )
    )

    # ------------------------------------------------------------------ #
    #  Tools for ToolExecutor
    # ------------------------------------------------------------------ #

    bash_tool = BashTool(
        project_root=project_root or str(Path(__file__).resolve().parents[3]),
        allow_dangerous=allow_dangerous_bash,
    )
    skill_tool = SkillTool(registry)

    # ToolExecutor is assembled by the caller (main.py) because it needs
    # the LLM generate function.
    return registry, [bash_tool, skill_tool]


def build_agent_system_prompt(wiki_id: str | None) -> str:
    """Build the system prompt for agent-mode chat."""
    base = (
        "You are an intelligent wiki assistant with access to tools. "
        "You can search the wiki, read pages, list content, and execute shell commands.\n\n"
        "Guidelines:\n"
        "1. When the user asks a question, first use search_wiki to find relevant pages.\n"
        "2. If you need detailed content, use read_page on the most relevant result(s).\n"
        "3. You may use bash to inspect files, count lines, grep for patterns, etc.\n"
        "4. Always cite your sources using [[page-path]] format.\n"
        "5. If the wiki appears empty or no relevant pages are found, say so clearly.\n"
        "6. Think step by step. Use multiple tool calls if needed.\n"
    )
    if wiki_id:
        base += f"\nCurrent wiki: {wiki_id}\n"
    return base
