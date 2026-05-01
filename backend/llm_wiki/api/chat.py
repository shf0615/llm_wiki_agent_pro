"""Chat API —— FastAPI WebSocket 端点.

参照架构文档 §10.1.5 WebSocket 契约 + §3.2 ChatService 职责.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import yaml
from fastapi import APIRouter, HTTPException, WebSocket, WebSocketDisconnect

router = APIRouter()

# ChatService 实例（由应用启动时注入）
_chat_service: Any | None = None


def set_chat_service(service: Any) -> None:
    """注入 ChatService 实例."""
    global _chat_service
    _chat_service = service


@router.websocket("/ws/chat")
async def chat_websocket(websocket: WebSocket, session_id: str) -> None:
    """Chat WebSocket 端点.

    客户端消息格式:
      { type: 'message', content: string, wiki_id?: string }
      { type: 'intent', intent: string, params: object, wiki_id?: string }
      { type: 'archive', answer_id: string, wiki_id: string, page_type?: string }

    服务端消息格式:
      { type: 'chunk', content: string }
      { type: 'done', content: string, answer_id: string, citations: string[] }
      { type: 'intent_detected', intent: string, params: object, confidence: number }
      { type: 'error', code: string, message: string }
      { type: 'job_started', job_id: string, job_type: 'ingest' | 'lint' }
      { type: 'session_ready', session_id: string, wiki_id: string | null, history_loaded: number }
      { type: 'ping' } / { type: 'pong' }
    """
    if _chat_service is None:
        await websocket.close(code=1011, reason="Chat service not initialized")
        return

    await _chat_service.connect(websocket, session_id)

    try:
        while True:
            # 接收客户端消息
            raw_data = await websocket.receive_text()

            try:
                data = json.loads(raw_data)
            except json.JSONDecodeError:
                await _chat_service._send_error(session_id, "INVALID_JSON", "Message is not valid JSON")
                continue

            # 处理消息
            await _chat_service.handle_message(session_id, data)

    except WebSocketDisconnect:
        # 客户端断开连接
        await _chat_service.disconnect(session_id)
    except Exception as exc:
        # 异常断开
        import traceback
        traceback.print_exc()
        await _chat_service.disconnect(session_id)


@router.get("/api/wikis/{wiki_id}/chat/history")
async def get_chat_history(wiki_id: str) -> list[dict]:
    """获取 Wiki 的 Chat 历史记录.

    扫描所有 chat-history YAML 文件，返回 current_wiki_id 匹配的消息列表.
    """
    if _chat_service is None:
        raise HTTPException(status_code=503, detail="Chat service not initialized")

    history_dir = _chat_service.wiki_fs.data_dir / "chat-history"
    if not history_dir.exists():
        return []

    messages: list[dict] = []
    for history_file in history_dir.glob("*.yaml"):
        try:
            data = yaml.safe_load(history_file.read_text(encoding="utf-8")) or {}
            if data.get("current_wiki_id") == wiki_id:
                for msg in data.get("messages", []):
                    messages.append({
                        "role": msg.get("role"),
                        "content": msg.get("content"),
                        "wiki_id": msg.get("wiki_id"),
                        "citations": msg.get("citations", []),
                        "timestamp": msg.get("timestamp"),
                    })
        except Exception:
            continue

    messages.sort(key=lambda m: m.get("timestamp", ""))
    return messages
