"""LLM Wiki FastAPI 应用入口.

组装所有 API router、注入 ChatService、挂载前端静态文件.
"""

from __future__ import annotations

import os
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from llm_wiki.api.chat import router as chat_router, set_chat_service
from llm_wiki.api.cost import router as cost_router
from llm_wiki.api.ingest import router as ingest_router
from llm_wiki.api.lint import router as lint_router, set_index_service as set_lint_index_service, set_wiki_fs as set_lint_wiki_fs
from llm_wiki.api.page import router as page_router, set_index_service
from llm_wiki.api.pending import router as pending_router
from llm_wiki.api.source import router as source_router
from llm_wiki.api.wiki import router as wiki_router
from llm_wiki.agent.skills import build_agent_system_prompt, build_agent_tools
from llm_wiki.chat_service import ChatService
from llm_wiki.config import ConfigManager
from llm_wiki.cost_service import CostService
from llm_wiki.fs import WikiFS
from llm_wiki.intent_router import IntentRouter
from llm_wiki.llm import LLMGateway
from llm_wiki.llm_client import LLMClient
from llm_wiki.llm.models import LLMResponse
from llm_wiki.llm.tools.executor import ToolExecutor
from llm_wiki.memory_index import IndexService
from llm_wiki.page_service import PageService
from llm_wiki.pending_service import PendingService
from llm_wiki.schema_loader import SchemaLoader
from llm_wiki.text_extractor import TextExtractor
from llm_wiki.workflow.engine import WorkflowEngine
from llm_wiki.workflow.ingest import IngestWorkflow
from llm_wiki.workflow.lint import LintWorkflow
from llm_wiki.workflow.query import QueryWorkflow


def _get_data_dir() -> Path:
    # 默认使用项目根目录下的 data/，支持环境变量覆盖
    project_root = Path(__file__).resolve().parents[2]
    default_data_dir = str(project_root / "data")
    raw = os.environ.get("LLM_WIKI_DATA_DIR", default_data_dir)
    path = Path(raw).expanduser()
    path.mkdir(parents=True, exist_ok=True)
    return path


def _ensure_config(data_dir: Path) -> None:
    """确保 config.yaml 存在（不存在则创建默认配置）."""
    ConfigManager(data_dir).ensure_default()


def _build_app() -> FastAPI:
    data_dir = _get_data_dir()
    _ensure_config(data_dir)

    # 配置与 LLM Gateway
    config = ConfigManager(data_dir).load()
    cost_service = CostService(data_dir)

    gateway = LLMGateway(
        api_key=config.anthropic_api_key or "",
        default_model=config.anthropic_default_model,
        base_url=config.anthropic_base_url,
    )
    llm_client = LLMClient(
        gateway=gateway,
        cost_service=cost_service,
        budget_model=config.llm.budget_model,
    )

    # 核心服务
    wiki_fs = WikiFS(data_dir)
    index_service = IndexService()
    # 启动时扫描所有 wiki 构建内存索引
    for wiki in wiki_fs.list_wikis():
        index_service.build_from_wiki(wiki.base_path, wiki.slug)
    page_service = PageService(wiki_fs, index_service)
    pending_service = PendingService(wiki_fs, index_service)
    intent_router = IntentRouter(llm_client)
    workflow_engine = WorkflowEngine(str(data_dir))
    schema_loader = SchemaLoader()
    text_extractor = TextExtractor()

    # 工作流
    ingest_workflow = IngestWorkflow(
        llm_client=llm_client,
        text_extractor=text_extractor,
        schema_loader=schema_loader,
        page_service=page_service,
        pending_service=pending_service,
        wiki_fs=wiki_fs,
    )
    query_workflow = QueryWorkflow(
        llm_client=llm_client,
        memory_index=index_service,
        schema_loader=schema_loader,
        wiki_fs=wiki_fs,
    )
    lint_workflow = LintWorkflow(
        llm_client=llm_client,
        memory_index=index_service,
        schema_loader=schema_loader,
        pending_service=pending_service,
        wiki_fs=wiki_fs,
        batch_size=50,
    )

    # Agent tool-use setup
    registry, agent_tools = build_agent_tools(
        wiki_fs=wiki_fs,
        memory_index=index_service,
        project_root=str(data_dir.parent),
        allow_dangerous_bash=False,
    )

    # Wrap LLMClient.generate so it matches the signature ToolExecutor expects
    # (drops stream/business-context args, forces non-streaming)
    async def _agent_generate(
        messages,
        model=None,
        system=None,
        max_tokens=4096,
        temperature=0.7,
        tools=None,
    ) -> LLMResponse:
        response = await llm_client.generate(
            messages=messages,
            model=model,
            system=system,
            stream=False,
            max_tokens=max_tokens,
            temperature=temperature,
            tools=tools,
            operation_type="agent",
        )
        # LLMClient.generate returns LLMResponse | AsyncIterator[str];
        # agent mode is always non-streaming.
        if isinstance(response, LLMResponse):
            return response
        raise RuntimeError("Agent mode requires non-streaming LLM response")

    tool_executor = ToolExecutor(
        llm_generate=_agent_generate,
        tools=agent_tools,
    )

    # ChatService 注入
    chat_service = ChatService(
        wiki_fs=wiki_fs,
        intent_router=intent_router,
        llm_client=llm_client,
        workflow_engine=workflow_engine,
        ingest_workflow=ingest_workflow,
        query_workflow=query_workflow,
        lint_workflow=lint_workflow,
        tool_executor=tool_executor,
    )
    set_chat_service(chat_service)
    set_index_service(index_service)
    set_lint_index_service(index_service)
    set_lint_wiki_fs(wiki_fs)

    # FastAPI App
    app = FastAPI(
        title="LLM Wiki",
        description="A knowledge compiler powered by LLM and human curation",
        version="0.1.0",
    )

    # CORS
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # Routers
    app.include_router(wiki_router)
    app.include_router(source_router)
    app.include_router(page_router)
    app.include_router(pending_router)
    app.include_router(ingest_router)
    app.include_router(lint_router)
    app.include_router(cost_router)
    app.include_router(chat_router)

    # 前端静态文件（SPA fallback）
    # 支持多种目录结构：开发环境、Docker、自定义路径
    frontend_candidates = [
        Path(os.environ.get("LLM_WIKI_FRONTEND_DIST", "")).expanduser(),
        Path(__file__).resolve().parents[2] / "frontend" / "dist",
        Path(__file__).resolve().parents[3] / "frontend" / "dist",
    ]
    frontend_dist = next(
        (p for p in frontend_candidates if p and str(p) != "." and p.exists()),
        None,
    )
    if frontend_dist:
        from fastapi.responses import FileResponse

        # Serve static assets (JS/CSS) — no SPA fallback here
        app.mount(
            "/assets",
            StaticFiles(directory=str(frontend_dist / "assets"), check_dir=False),
            name="assets",
        )

        # SPA fallback: serve index.html for root and all non-API routes
        @app.get("/")
        async def spa_root() -> FileResponse:
            return FileResponse(frontend_dist / "index.html")

        @app.get("/{path:path}")
        async def spa_fallback(path: str) -> FileResponse:
            if path.startswith("api/"):
                raise HTTPException(status_code=404, detail="Not found")
            return FileResponse(frontend_dist / "index.html")

    return app


app: FastAPI = _build_app()
