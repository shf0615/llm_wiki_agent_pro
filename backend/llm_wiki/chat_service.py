"""ChatService —— WebSocket 连接管理、对话历史持久化、工作流触发.

参照架构文档 §3.2 ChatService 职责 + §10.1.5 WebSocket 契约 +
§4.1/4.2/4.3 时序图 + §6.5 成本控制 + §10.2.1 chat-history.yaml 格式.
"""

from __future__ import annotations

import asyncio
import json
import uuid
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import yaml

from llm_wiki.fs import WikiFS, WikiNotFoundError
from llm_wiki.intent_router import IntentRouter
from llm_wiki.llm_client import LLMClient
from llm_wiki.llm.tools.executor import ToolExecutor
from llm_wiki.models import ChatMessage, IntentResult
from llm_wiki.workflow.engine import WorkflowEngine
from llm_wiki.workflow.ingest import IngestWorkflow
from llm_wiki.workflow.lint import LintWorkflow
from llm_wiki.workflow.query import QueryWorkflow


# ---------------------------------------------------------------------------
# 数据类
# ---------------------------------------------------------------------------


@dataclass
class SessionState:
    """WebSocket 会话状态."""

    session_id: str
    wiki_id: str | None
    websocket: Any  # FastAPI WebSocket 对象
    last_activity: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    connected: bool = True


@dataclass
class ChatHistory:
    """单个会话的对话历史."""

    session_id: str
    current_wiki_id: str | None
    messages: list[ChatMessage] = field(default_factory=list)


# ---------------------------------------------------------------------------
# ChatService
# ---------------------------------------------------------------------------


class ChatService:
    """Chat 服务 —— WebSocket 管理、对话历史、工作流触发.

    职责：
    - 管理客户端 WebSocket 连接（session_id -> 状态映射）
    - 心跳保活
    - 对话历史持久化到 .wiki-meta/chat-history.yaml
    - 根据意图触发对应工作流（ingest/query/lint）
    - 空 wiki 检测与提示
    """

    HEARTBEAT_INTERVAL_SECONDS = 30
    HEARTBEAT_TIMEOUT_SECONDS = 1800

    def __init__(
        self,
        wiki_fs: WikiFS,
        intent_router: IntentRouter,
        llm_client: LLMClient,
        workflow_engine: WorkflowEngine,
        ingest_workflow: IngestWorkflow,
        query_workflow: QueryWorkflow,
        lint_workflow: LintWorkflow,
        tool_executor: ToolExecutor | None = None,
    ) -> None:
        self.wiki_fs = wiki_fs
        self.intent_router = intent_router
        self.llm_client = llm_client
        self.workflow_engine = workflow_engine
        self.ingest_workflow = ingest_workflow
        self.query_workflow = query_workflow
        self.lint_workflow = lint_workflow
        self.tool_executor = tool_executor

        # 会话管理
        self._sessions: dict[str, SessionState] = {}
        self._lock = asyncio.Lock()
        self._heartbeat_task: asyncio.Task | None = None

    # ------------------------------------------------------------------ #
    #  WebSocket 连接管理
    # ------------------------------------------------------------------ #

    async def connect(self, websocket: Any, session_id: str, wiki_id: str | None = None) -> None:
        """接受 WebSocket 连接并初始化会话."""
        await websocket.accept()

        async with self._lock:
            # 加载历史会话状态
            history = self._load_history(session_id)
            effective_wiki_id = wiki_id or history.current_wiki_id

            session = SessionState(
                session_id=session_id,
                wiki_id=effective_wiki_id,
                websocket=websocket,
                last_activity=datetime.now(timezone.utc),
                connected=True,
            )
            self._sessions[session_id] = session

        # 启动心跳任务（全局一个）
        if self._heartbeat_task is None or self._heartbeat_task.done():
            self._heartbeat_task = asyncio.create_task(self._heartbeat_loop())

        # 发送会话恢复信息
        await self._send_message(session_id, {
            "type": "session_ready",
            "session_id": session_id,
            "wiki_id": effective_wiki_id,
            "history_loaded": len(history.messages) if history else 0,
        })

    async def disconnect(self, session_id: str) -> None:
        """断开 WebSocket 连接，保存会话状态."""
        async with self._lock:
            session = self._sessions.pop(session_id, None)
            if session:
                session.connected = False
                # 保存会话状态到历史
                self._save_session_state(session)

    async def handle_message(self, session_id: str, data: dict) -> None:
        """处理客户端消息.

        Args:
            session_id: 会话 ID
            data: 客户端消息字典
        """
        session = self._sessions.get(session_id)
        if not session:
            return

        session.last_activity = datetime.now(timezone.utc)
        msg_type = data.get("type", "message")

        try:
            if msg_type == "message":
                await self._handle_text_message(session_id, data)
            elif msg_type == "intent":
                await self._handle_explicit_intent(session_id, data)
            elif msg_type == "archive":
                await self._handle_archive(session_id, data)
            elif msg_type == "ping":
                await self._send_message(session_id, {"type": "pong"})
            else:
                await self._send_error(session_id, "UNKNOWN_TYPE", f"Unknown message type: {msg_type}")
        except Exception as exc:
            await self._send_error(session_id, "INTERNAL_ERROR", str(exc))

    # ------------------------------------------------------------------ #
    #  消息处理
    # ------------------------------------------------------------------ #

    async def _handle_text_message(self, session_id: str, data: dict) -> None:
        """处理普通文本消息 —— 意图识别 + 路由."""
        content = data.get("content", "").strip()
        wiki_id = data.get("wiki_id") or self._sessions[session_id].wiki_id

        if not content:
            await self._send_error(session_id, "EMPTY_MESSAGE", "Message content is empty")
            return

        # 保存用户消息
        user_msg = ChatMessage(
            role="user",
            content=content,
            wiki_id=wiki_id,
            timestamp=datetime.now(timezone.utc),
        )
        await self._append_message(session_id, user_msg)

        # 意图识别
        intent_result = await self.intent_router.detect_intent(content, wiki_id)

        # 发送意图识别结果
        await self._send_message(session_id, {
            "type": "intent_detected",
            "intent": intent_result.intent,
            "params": intent_result.params,
            "confidence": intent_result.confidence,
        })

        # 根据 use_memory 开关决定走 chat（带记忆）还是 query（无记忆）
        use_memory = data.get("use_memory", True)
        if use_memory and intent_result.intent in ("query", "chat"):
            intent_result = IntentResult(
                intent="chat",
                params=intent_result.params,
                confidence=intent_result.confidence,
            )
        elif not use_memory and intent_result.intent in ("query", "chat"):
            intent_result = IntentResult(
                intent="query",
                params=intent_result.params,
                confidence=intent_result.confidence,
            )

        # 路由到对应处理
        await self._route_intent(session_id, intent_result, wiki_id, content)

    async def _handle_explicit_intent(self, session_id: str, data: dict) -> None:
        """处理客户端直接指定的意图（跳过意图识别）."""
        intent_name = data.get("intent", "unknown")
        params = data.get("params", {})
        wiki_id = data.get("wiki_id") or self._sessions[session_id].wiki_id

        intent_result = IntentResult(
            intent=intent_name,
            params=params,
            confidence=1.0,
        )

        await self._route_intent(session_id, intent_result, wiki_id, "")

    async def _route_intent(
        self,
        session_id: str,
        intent: IntentResult,
        wiki_id: str | None,
        original_message: str,
    ) -> None:
        """根据意图路由到对应处理逻辑."""
        if intent.intent == "chat":
            await self._handle_chat(session_id, intent, wiki_id)
        elif intent.intent == "query":
            await self._handle_query(session_id, intent, wiki_id)
        elif intent.intent == "ingest":
            await self._handle_ingest(session_id, intent, wiki_id)
        elif intent.intent == "lint":
            await self._handle_lint(session_id, intent, wiki_id)
        elif intent.intent == "switch_wiki":
            await self._handle_switch_wiki(session_id, intent)
        elif intent.intent == "edit":
            await self._handle_edit(session_id, intent, wiki_id)
        elif intent.intent == "archive":
            await self._handle_archive(session_id, intent.params)
        elif intent.intent == "unknown":
            await self._send_message(session_id, {
                "type": "done",
                "content": (
                    "我不理解这个指令。您可以尝试以下操作：\n"
                    "- 提问：直接输入问题（如\"什么是 Transformer？\"）\n"
                    "- Ingest：/ingest 或\"帮我处理这篇论文\"\n"
                    "- Lint：/lint 或\"检查 wiki 健康\"\n"
                    "- 切换 Wiki：/switch <wiki名称>\n"
                    "- 编辑页面：/edit [[页面名称]]"
                ),
                "answer_id": str(uuid.uuid4()),
                "citations": [],
            })
        else:
            # 默认回退到 chat（带记忆的多轮对话）
            await self._handle_chat(session_id, intent, wiki_id)

    # ------------------------------------------------------------------ #
    #  各意图处理
    # ------------------------------------------------------------------ #

    async def _handle_query(
        self,
        session_id: str,
        intent: IntentResult,
        wiki_id: str | None,
    ) -> None:
        """处理 query 意图 —— 启动 QueryWorkflow，流式输出."""
        if not wiki_id:
            await self._send_message(session_id, {
                "type": "done",
                "content": "请先选择一个 wiki，或创建一个新的 wiki。",
                "answer_id": str(uuid.uuid4()),
                "citations": [],
            })
            return

        # 空 wiki 检测
        if self._is_wiki_empty(wiki_id):
            await self._send_message(session_id, {
                "type": "done",
                "content": (
                    "当前 wiki 为空，请先 Ingest 一些来源。\n\n"
                    "您可以：\n"
                    "1. 点击上传按钮添加 source\n"
                    "2. 或在 Chat 中发送\"/ingest\"开始处理"
                ),
                "answer_id": str(uuid.uuid4()),
                "citations": [],
            })
            return

        question = intent.params.get("question", "")
        if not question:
            question = intent.params.get("source_hint", "")

        answer_id = str(uuid.uuid4())

        try:
            # 启动流式 Query
            stream_iter = await self.query_workflow.query(
                wiki_id=wiki_id,
                question=question,
                stream=True,
            )

            # 流式输出到 WebSocket
            full_answer = ""
            async for chunk in stream_iter:
                full_answer += chunk
                await self._send_message(session_id, {
                    "type": "chunk",
                    "content": chunk,
                })

            # 提取引用（从完整回答中解析）
            citations = self._extract_citations_from_answer(full_answer)

            # 发送完成消息
            await self._send_message(session_id, {
                "type": "done",
                "content": full_answer,
                "answer_id": answer_id,
                "citations": citations,
            })

            # 保存助手消息
            assistant_msg = ChatMessage(
                role="assistant",
                content=full_answer,
                wiki_id=wiki_id,
                citations=citations,
                timestamp=datetime.now(timezone.utc),
            )
            await self._append_message(session_id, assistant_msg)

        except Exception as exc:
            await self._send_error(session_id, "QUERY_ERROR", f"Query failed: {exc}")

    async def _handle_chat(
        self,
        session_id: str,
        intent: IntentResult,
        wiki_id: str | None,
    ) -> None:
        """处理 chat 意图 —— 带历史上下文的多轮对话（支持 agent 工具模式）."""
        if not wiki_id:
            await self._send_message(session_id, {
                "type": "done",
                "content": "请先选择一个 wiki，或创建一个新的 wiki。",
                "answer_id": str(uuid.uuid4()),
                "citations": [],
            })
            return

        # 空 wiki 检测
        if self._is_wiki_empty(wiki_id):
            await self._send_message(session_id, {
                "type": "done",
                "content": (
                    "当前 wiki 为空，请先 Ingest 一些来源。\n\n"
                    "您可以：\n"
                    "1. 点击上传按钮添加 source\n"
                    "2. 或在 Chat 中发送\"/ingest\"开始处理"
                ),
                "answer_id": str(uuid.uuid4()),
                "citations": [],
            })
            return

        question = intent.params.get("question", "")
        if not question:
            question = intent.params.get("source_hint", "")

        answer_id = str(uuid.uuid4())

        # 加载历史记录（供 LLM 上下文使用）
        history_obj = self._load_history(session_id)
        chat_history: list[dict] = []
        for msg in history_obj.messages:
            if msg.role in ("user", "assistant"):
                chat_history.append({
                    "role": msg.role,
                    "content": msg.content,
                })

        # Agent 模式：使用 ToolExecutor（如果可用）
        if self.tool_executor is not None:
            await self._handle_agent_chat(
                session_id, wiki_id, question, chat_history, answer_id
            )
            return

        # 传统模式：流式 QueryWorkflow
        try:
            stream_iter = await self.query_workflow.query(
                wiki_id=wiki_id,
                question=question,
                stream=True,
                history=chat_history,
            )

            full_answer = ""
            async for chunk in stream_iter:
                full_answer += chunk
                await self._send_message(session_id, {
                    "type": "chunk",
                    "content": chunk,
                })

            citations = self._extract_citations_from_answer(full_answer)

            await self._send_message(session_id, {
                "type": "done",
                "content": full_answer,
                "answer_id": answer_id,
                "citations": citations,
            })

            assistant_msg = ChatMessage(
                role="assistant",
                content=full_answer,
                wiki_id=wiki_id,
                citations=citations,
                timestamp=datetime.now(timezone.utc),
            )
            await self._append_message(session_id, assistant_msg)

        except Exception as exc:
            await self._send_error(session_id, "CHAT_ERROR", f"Chat failed: {exc}")

    async def _handle_agent_chat(
        self,
        session_id: str,
        wiki_id: str,
        question: str,
        chat_history: list[dict],
        answer_id: str,
    ) -> None:
        """Agent 模式：使用 ToolExecutor 让 LLM 自主调用工具."""
        from llm_wiki.agent.skills import build_agent_system_prompt

        messages: list[dict] = []
        for msg in chat_history:
            messages.append({"role": msg["role"], "content": msg["content"]})
        messages.append({"role": "user", "content": question})

        system = build_agent_system_prompt(wiki_id)

        # 构造 tool-call 状态回调，通过 WebSocket 通知用户
        async def _on_tool_call(tool_name: str, arguments: dict) -> None:
            args_summary = json.dumps(arguments, ensure_ascii=False)[:200]
            await self._send_message(session_id, {
                "type": "agent_step",
                "step": "tool_call",
                "tool_name": tool_name,
                "arguments": args_summary,
                "content": f"正在使用 {tool_name}...",
            })

        try:
            # 临时替换 callback（原 executor 在初始化时绑定了空 callback）
            original_cb = self.tool_executor.on_tool_call
            self.tool_executor.on_tool_call = _on_tool_call

            response = await self.tool_executor.run(
                messages=messages,
                system=system,
                max_tokens=4096,
                temperature=0.7,
                max_rounds=10,
            )

            self.tool_executor.on_tool_call = original_cb

            full_answer = response.content or ""
            citations = self._extract_citations_from_answer(full_answer)

            await self._send_message(session_id, {
                "type": "done",
                "content": full_answer,
                "answer_id": answer_id,
                "citations": citations,
            })

            assistant_msg = ChatMessage(
                role="assistant",
                content=full_answer,
                wiki_id=wiki_id,
                citations=citations,
                timestamp=datetime.now(timezone.utc),
            )
            await self._append_message(session_id, assistant_msg)

        except Exception as exc:
            # 恢复 callback
            if hasattr(self, "tool_executor") and self.tool_executor:
                self.tool_executor.on_tool_call = original_cb
            await self._send_error(session_id, "AGENT_ERROR", f"Agent failed: {exc}")

    async def _handle_ingest(
        self,
        session_id: str,
        intent: IntentResult,
        wiki_id: str | None,
    ) -> None:
        """处理 ingest 意图 —— 启动 IngestWorkflow."""
        if not wiki_id:
            await self._send_message(session_id, {
                "type": "done",
                "content": "请先选择一个 wiki 再进行 Ingest。",
                "answer_id": str(uuid.uuid4()),
                "citations": [],
            })
            return

        source_hint = intent.params.get("source_hint", "")

        # 查找待 ingest 的 source
        # 策略：如果用户指定了 source，使用指定的；否则使用最近上传的未 ingest source
        source_ids = await self._resolve_source_ids(wiki_id, source_hint)

        if not source_ids:
            await self._send_message(session_id, {
                "type": "done",
                "content": (
                    "未找到可 Ingest 的 source。\n\n"
                    "请先上传 source 文件，或指定要处理的 source。"
                ),
                "answer_id": str(uuid.uuid4()),
                "citations": [],
            })
            return

        try:
            await self._send_message(session_id, {
                "type": "chunk",
                "content": f"正在启动 Ingest 任务，处理 {len(source_ids)} 个 source...",
            })

            job_result = await self.ingest_workflow.run(
                wiki_id=wiki_id,
                source_ids=source_ids,
                engine=self.workflow_engine,
            )

            await self._send_message(session_id, {
                "type": "job_started",
                "job_id": job_result.job_id,
                "job_type": "ingest",
            })

            # 发送任务状态摘要
            if job_result.status == "done":
                pending_count = 0
                for sr in job_result.step_results:
                    result = sr.get("result", {})
                    if "pending_count" in result:
                        pending_count = result["pending_count"]

                await self._send_message(session_id, {
                    "type": "done",
                    "content": (
                        f"Ingest 任务已完成（ID: {job_result.job_id}）。\n"
                        f"生成了 {pending_count} 个待确认变更，请前往待确认审查面板查看。"
                    ),
                    "answer_id": str(uuid.uuid4()),
                    "citations": [],
                })
            else:
                await self._send_message(session_id, {
                    "type": "error",
                    "code": "INGEST_FAILED",
                    "message": f"Ingest 任务失败: {job_result.error or 'Unknown error'}",
                })

        except Exception as exc:
            await self._send_error(session_id, "INGEST_ERROR", f"Ingest failed: {exc}")

    async def _handle_lint(
        self,
        session_id: str,
        intent: IntentResult,
        wiki_id: str | None,
    ) -> None:
        """处理 lint 意图 —— 启动 LintWorkflow."""
        if not wiki_id:
            await self._send_message(session_id, {
                "type": "done",
                "content": "请先选择一个 wiki 再进行 Lint。",
                "answer_id": str(uuid.uuid4()),
                "citations": [],
            })
            return

        # 空 wiki 检测
        if self._is_wiki_empty(wiki_id):
            await self._send_message(session_id, {
                "type": "done",
                "content": "当前 wiki 为空，无需 Lint 检查。",
                "answer_id": str(uuid.uuid4()),
                "citations": [],
            })
            return

        try:
            await self._send_message(session_id, {
                "type": "chunk",
                "content": "正在扫描 wiki 页面并分析健康状况...",
            })

            job_result = await self.lint_workflow.run(
                wiki_id=wiki_id,
                engine=self.workflow_engine,
            )

            await self._send_message(session_id, {
                "type": "job_started",
                "job_id": job_result.job_id,
                "job_type": "lint",
            })

            # 发送任务状态摘要
            if job_result.status == "done":
                issue_count = 0
                pending_count = 0
                total_pages = 0
                for sr in job_result.step_results:
                    result = sr.get("result", {})
                    if "issue_count" in result:
                        issue_count = result["issue_count"]
                    if "pending_count" in result:
                        pending_count = result["pending_count"]
                    if "total_pages" in result:
                        total_pages = result["total_pages"]

                if issue_count == 0:
                    content = (
                        f"Lint 检查完成（ID: {job_result.job_id}）。\n"
                        f"已检查 {total_pages} 个页面，未发现问题。Wiki 健康状态良好。"
                    )
                else:
                    content = (
                        f"Lint 检查完成（ID: {job_result.job_id}）。\n"
                        f"已检查 {total_pages} 个页面，发现问题: {issue_count} 个，"
                        f"生成修复建议: {pending_count} 个。\n"
                        f"请前往**待确认审查面板**查看并处理。"
                    )

                await self._send_message(session_id, {
                    "type": "done",
                    "content": content,
                    "answer_id": str(uuid.uuid4()),
                    "citations": [],
                })
            else:
                await self._send_message(session_id, {
                    "type": "error",
                    "code": "LINT_FAILED",
                    "message": f"Lint 任务失败: {job_result.error or 'Unknown error'}",
                })

        except Exception as exc:
            await self._send_error(session_id, "LINT_ERROR", f"Lint failed: {exc}")

    async def _handle_switch_wiki(self, session_id: str, intent: IntentResult) -> None:
        """处理 switch_wiki 意图."""
        wiki_name = intent.params.get("wiki_name", "")
        if not wiki_name:
            await self._send_error(session_id, "MISSING_PARAM", "请指定要切换到的 wiki 名称")
            return

        # 查找 wiki
        found_wiki_id = None
        for wiki in self.wiki_fs.list_wikis():
            if wiki.slug.lower() == wiki_name.lower() or wiki.slug.lower().replace("-", " ") == wiki_name.lower():
                found_wiki_id = wiki.slug
                break

        if not found_wiki_id:
            await self._send_message(session_id, {
                "type": "done",
                "content": f"未找到 wiki: {wiki_name}。请检查名称是否正确。",
                "answer_id": str(uuid.uuid4()),
                "citations": [],
            })
            return

        # 更新会话 wiki
        async with self._lock:
            session = self._sessions.get(session_id)
            if session:
                old_wiki_id = session.wiki_id
                session.wiki_id = found_wiki_id

        # 保存历史状态
        history = self._load_history(session_id)
        history.current_wiki_id = found_wiki_id
        self._save_history(history)

        await self._send_message(session_id, {
            "type": "done",
            "content": f"已切换到 wiki: {found_wiki_id}",
            "answer_id": str(uuid.uuid4()),
            "citations": [],
        })

    async def _handle_edit(
        self,
        session_id: str,
        intent: IntentResult,
        wiki_id: str | None,
    ) -> None:
        """处理 edit 意图 —— 返回页面编辑指引."""
        page_path = intent.params.get("page_path", "")
        if not wiki_id:
            await self._send_message(session_id, {
                "type": "done",
                "content": "请先选择一个 wiki。",
                "answer_id": str(uuid.uuid4()),
                "citations": [],
            })
            return

        await self._send_message(session_id, {
            "type": "done",
            "content": (
                f"请前往 Wiki 浏览器编辑页面: {page_path}\n"
                f"或直接访问: /api/wikis/{wiki_id}/pages/{page_path}"
            ),
            "answer_id": str(uuid.uuid4()),
            "citations": [page_path] if page_path else [],
        })

    async def _handle_archive(self, session_id: str, data: dict) -> None:
        """处理 archive 意图 —— 将回答归档为 wiki 页面."""
        wiki_id = data.get("wiki_id") or self._sessions[session_id].wiki_id
        answer_id = data.get("answer_id", "")
        page_type = data.get("page_type", "synthesis")
        title = data.get("title")
        content = data.get("content")

        if not wiki_id:
            await self._send_error(session_id, "MISSING_WIKI", "请先选择一个 wiki")
            return

        # 优先使用用户编辑后的内容；若前端未传，回退到历史记录中的原始回答
        history = self._load_history(session_id)
        citations: list[str] = []
        for msg in reversed(history.messages):
            if msg.role == "assistant":
                citations = msg.citations
                break

        answer_content = content if content else ""
        if not answer_content:
            await self._send_error(session_id, "NO_ANSWER", "未找到可归档的回答")
            return

        try:
            pending = await self.query_workflow.archive_answer(
                wiki_id=wiki_id,
                answer=answer_content,
                citations=citations,
                title=title,
                page_type=page_type,
            )

            await self._send_message(session_id, {
                "type": "done",
                "content": (
                    f"回答已归档为待确认页面（ID: {pending.id}）。\n"
                    f"目标路径: {pending.target_path}\n"
                    f"请前往待确认审查面板查看并确认。"
                ),
                "answer_id": answer_id,
                "citations": citations,
            })

        except Exception as exc:
            await self._send_error(session_id, "ARCHIVE_ERROR", f"归档失败: {exc}")

    # ------------------------------------------------------------------ #
    #  对话历史持久化
    # ------------------------------------------------------------------ #

    async def _append_message(self, session_id: str, message: ChatMessage) -> None:
        """追加消息到历史并持久化."""
        history = self._load_history(session_id)
        history.messages.append(message)
        self._save_history(history)

    def _load_history(self, session_id: str) -> ChatHistory:
        """从文件系统加载对话历史."""
        # 历史文件存储在 data_dir/.wiki-meta/chat-history.yaml
        # 实际上每个 wiki 有自己的 .wiki-meta/，但全局 Chat 历史需要统一存储
        # 策略：存储在 data_dir/chat-history/{session_id}.yaml
        history_dir = self.wiki_fs.data_dir / "chat-history"
        history_file = history_dir / f"{session_id}.yaml"

        if not history_file.exists():
            return ChatHistory(
                session_id=session_id,
                current_wiki_id=None,
                messages=[],
            )

        try:
            data = yaml.safe_load(history_file.read_text(encoding="utf-8")) or {}
        except Exception:
            return ChatHistory(
                session_id=session_id,
                current_wiki_id=None,
                messages=[],
            )

        messages: list[ChatMessage] = []
        for msg_data in data.get("messages", []):
            try:
                messages.append(ChatMessage(
                    role=msg_data.get("role", "user"),
                    content=msg_data.get("content", ""),
                    wiki_id=msg_data.get("wiki_id"),
                    citations=msg_data.get("citations", []),
                    timestamp=_parse_iso(msg_data.get("timestamp")),
                ))
            except Exception:
                continue

        return ChatHistory(
            session_id=session_id,
            current_wiki_id=data.get("current_wiki_id"),
            messages=messages,
        )

    def _save_history(self, history: ChatHistory) -> None:
        """保存对话历史到文件系统."""
        history_dir = self.wiki_fs.data_dir / "chat-history"
        history_dir.mkdir(parents=True, exist_ok=True)
        history_file = history_dir / f"{history.session_id}.yaml"

        messages_data = []
        for msg in history.messages:
            messages_data.append({
                "role": msg.role,
                "content": msg.content,
                "wiki_id": msg.wiki_id,
                "citations": msg.citations,
                "timestamp": msg.timestamp.isoformat() if msg.timestamp else None,
            })

        data = {
            "session_id": history.session_id,
            "current_wiki_id": history.current_wiki_id,
            "messages": messages_data,
            "updated_at": datetime.now(timezone.utc).isoformat(),
        }

        self.wiki_fs.safe_write(history_file, yaml.safe_dump(data, allow_unicode=True, sort_keys=False))

    def _save_session_state(self, session: SessionState) -> None:
        """保存会话状态到历史（更新 current_wiki_id）."""
        history = self._load_history(session.session_id)
        history.current_wiki_id = session.wiki_id
        self._save_history(history)

    # ------------------------------------------------------------------ #
    #  心跳保活
    # ------------------------------------------------------------------ #

    async def _heartbeat_loop(self) -> None:
        """全局心跳循环 —— 定期发送 ping 并检测超时连接."""
        while True:
            await asyncio.sleep(self.HEARTBEAT_INTERVAL_SECONDS)

            now = datetime.now(timezone.utc)
            disconnected_sessions: list[str] = []

            async with self._lock:
                for session_id, session in list(self._sessions.items()):
                    if not session.connected:
                        disconnected_sessions.append(session_id)
                        continue

                    # 检测超时
                    inactive_seconds = (now - session.last_activity).total_seconds()
                    if inactive_seconds > self.HEARTBEAT_TIMEOUT_SECONDS:
                        disconnected_sessions.append(session_id)
                        session.connected = False
                        continue

                    # 发送 ping
                    try:
                        asyncio.create_task(self._send_message(session_id, {"type": "ping"}))
                    except Exception:
                        disconnected_sessions.append(session_id)
                        session.connected = False

            # 清理已断开的会话
            for sid in disconnected_sessions:
                await self.disconnect(sid)

            # 如果没有活跃连接，退出心跳循环
            async with self._lock:
                if not self._sessions:
                    break

    # ------------------------------------------------------------------ #
    #  WebSocket 消息发送
    # ------------------------------------------------------------------ #

    async def _send_message(self, session_id: str, data: dict) -> None:
        """向客户端发送 WebSocket 消息."""
        session = self._sessions.get(session_id)
        if not session or not session.connected:
            return

        try:
            await session.websocket.send_json(data)
        except Exception:
            # 发送失败，标记为断开
            session.connected = False

    async def _send_error(self, session_id: str, code: str, message: str) -> None:
        """发送错误消息."""
        await self._send_message(session_id, {
            "type": "error",
            "code": code,
            "message": message,
        })

    # ------------------------------------------------------------------ #
    #  辅助方法
    # ------------------------------------------------------------------ #

    def _is_wiki_empty(self, wiki_id: str) -> bool:
        """检查 wiki 是否为空（0 页面、0 source）."""
        try:
            wiki_paths = self.wiki_fs.get_wiki(wiki_id)
            pages_dir = wiki_paths.pages_dir
            sources_dir = wiki_paths.sources_dir

            page_count = sum(1 for _ in pages_dir.rglob("*.md"))
            source_count = sum(1 for _ in sources_dir.iterdir() if _.is_file())

            return page_count == 0 and source_count == 0
        except Exception:
            return True

    async def _resolve_source_ids(self, wiki_id: str, source_hint: str) -> list[str]:
        """解析要 ingest 的 source IDs."""
        try:
            wiki_paths = self.wiki_fs.get_wiki(wiki_id)
            sources_dir = wiki_paths.sources_dir

            if not sources_dir.exists():
                return []

            all_sources = [f.name for f in sources_dir.iterdir() if f.is_file()]

            # 如果用户指定了 hint，尝试匹配
            if source_hint:
                matched = [
                    name for name in all_sources
                    if source_hint.lower() in name.lower()
                ]
                if matched:
                    return matched[:1]  # 返回第一个匹配

            # 默认返回所有未 ingest 的 source（简化：返回所有 source）
            return all_sources[:1] if all_sources else []

        except Exception:
            return []

    def _extract_citations_from_answer(self, answer: str) -> list[str]:
        """从回答中提取引用页面路径."""
        citations: set[str] = set()
        import re

        # [[page-path]] 格式
        wiki_link_pattern = re.compile(r"\[\[([^|\]]+)(?:\|[^\]]*)?\]\]")
        for match in wiki_link_pattern.finditer(answer):
            page_path = match.group(1).strip()
            page_path = page_path.replace("\\", "/")
            if not page_path.endswith(".md"):
                page_path += ".md"
            citations.add(page_path)

        # `page-path.md` 格式
        backtick_pattern = re.compile(r"`([^`]+\.md)`")
        for match in backtick_pattern.finditer(answer):
            citations.add(match.group(1).strip())

        return list(citations)

    # ------------------------------------------------------------------ #
    #  会话查询 API
    # ------------------------------------------------------------------ #

    def get_session_wiki_id(self, session_id: str) -> str | None:
        """获取会话当前绑定的 wiki_id."""
        session = self._sessions.get(session_id)
        return session.wiki_id if session else None

    def get_session_history(self, session_id: str) -> ChatHistory:
        """获取会话对话历史."""
        return self._load_history(session_id)

    def list_active_sessions(self) -> list[str]:
        """列出所有活跃会话 ID."""
        return [sid for sid, s in self._sessions.items() if s.connected]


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
