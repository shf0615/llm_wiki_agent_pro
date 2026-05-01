"""Chat 意图识别 + 参数提取.

参照架构文档 §3.2 IntentRouter 职责 + §10.1.5 WebSocket 契约 + §6.5 成本控制.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass

from llm_wiki.llm_gateway import LLMGateway
from llm_wiki.models import IntentResult


# ---------------------------------------------------------------------------
# 规则匹配常量
# ---------------------------------------------------------------------------

INTENT_PATTERNS: list[tuple[str, re.Pattern]] = [
    ("switch_wiki", re.compile(r"^/switch\s+(.+)$", re.IGNORECASE)),
    ("switch_wiki", re.compile(r"^切换到\s*(.+)$", re.IGNORECASE)),
    ("query", re.compile(r"^/query\s+(.+)$", re.IGNORECASE)),
    ("ingest", re.compile(r"^/ingest(?:\s+(.+))?$", re.IGNORECASE)),
    ("ingest", re.compile(r"^(?:ingest|处理|帮我处理)\s*(.+)$", re.IGNORECASE)),
    ("lint", re.compile(r"^/lint$", re.IGNORECASE)),
    ("lint", re.compile(r"^(?:lint|运行lint|检查wiki健康|健康检查)$", re.IGNORECASE)),
    ("edit", re.compile(r"^/edit\s+\[\[(.+?)\]\]$", re.IGNORECASE)),
    ("edit", re.compile(r"^(?:编辑|edit)\s+\[\[(.+?)\]\]$", re.IGNORECASE)),
    ("archive", re.compile(r"^/archive$", re.IGNORECASE)),
    ("archive", re.compile(r"^(?:归档|保存这个回答|归档到wiki)$", re.IGNORECASE)),
]

# 问句模式（用于默认意图判断）
QUESTION_PATTERNS: list[re.Pattern] = [
    re.compile(r"^[什么|怎么|为什么|如何|哪些|谁|哪里|是否|能否|请问|解释|说明|介绍|描述|分析|比较|对比|总结|概述].*"),
    re.compile(r".*[？?]$"),
    re.compile(r"^(?:解释|说明|介绍|描述|分析|比较|对比|总结|概述|谈谈|聊聊|说说|讲讲|评价|判断|推荐|建议)\s+"),
]


# ---------------------------------------------------------------------------
# LLM 意图识别 Prompt
# ---------------------------------------------------------------------------

INTENT_SYSTEM_PROMPT = """You are an intent classifier for a knowledge wiki system.

Available intents:
- chat: User is having a multi-turn conversation with memory (default for questions)
- query: User wants a one-time wiki-based search answer (explicit /query only)
- ingest: User wants to process/ingest a source document into the wiki
- lint: User wants to run a health check on the wiki
- edit: User wants to edit a specific wiki page
- switch_wiki: User wants to switch to a different wiki
- archive: User wants to archive/save a previous answer to the wiki
- unknown: Cannot determine intent

Respond ONLY with a JSON object in this exact format:
{
  "intent": "chat|query|ingest|lint|edit|switch_wiki|archive|unknown",
  "params": {},
  "confidence": 0.95
}

Params guidelines:
- chat: {"question": "the user's question or message"}
- query: {"question": "the user's explicit query"}
- ingest: {"source_hint": "optional description of what to ingest"}
- lint: {}
- edit: {"page_path": "path to the page"}
- switch_wiki: {"wiki_name": "name of the wiki to switch to"}
- archive: {"answer_id": "optional answer id to archive"}
- unknown: {}
"""


class IntentRouter:
    """Chat 意图识别 + 参数提取.

    识别流程：
    1. 基于规则的快速检测（无需 LLM）
    2. 规则未命中时，使用 budget_model 轻量 LLM 调用
    3. LLM 失败时回退到 query 意图
    """

    def __init__(self, llm_gateway: LLMGateway) -> None:
        self.llm_gateway = llm_gateway

    # ------------------------------------------------------------------ #
    #  公共 API
    # ------------------------------------------------------------------ #

    async def detect_intent(
        self,
        message: str,
        current_wiki_id: str | None = None,
    ) -> IntentResult:
        """识别用户意图.

        优先使用规则匹配，规则未命中时调用 LLM（budget_model）。
        LLM 失败时回退到 query 意图。

        Args:
            message: 用户输入消息
            current_wiki_id: 当前 wiki ID（用于上下文）

        Returns:
            IntentResult
        """
        # 1. 规则匹配（快速路径，无需 LLM）
        rule_result = self.detect_intent_rule_based(message)
        if rule_result is not None:
            return rule_result

        # 2. LLM 意图识别（轻量调用）
        try:
            return await self._detect_intent_llm(message, current_wiki_id)
        except Exception:
            # 3. 回退到 query 意图
            return IntentResult(
                intent="query",
                params={"question": message},
                confidence=0.5,
            )

    def detect_intent_rule_based(self, message: str) -> IntentResult | None:
        """基于规则的快速意图检测（无需 LLM）.

        Returns:
            IntentResult 如果规则匹配，否则 None
        """
        text = message.strip()

        # 检查各意图模式
        for intent_name, pattern in INTENT_PATTERNS:
            match = pattern.match(text)
            if match:
                params = self._extract_params(intent_name, match, text)
                return IntentResult(
                    intent=intent_name,
                    params=params,
                    confidence=1.0,
                )

        # 问句默认归类为 query
        if self._is_question(text):
            return IntentResult(
                intent="query",
                params={"question": text},
                confidence=0.9,
            )

        # 规则未命中
        return None

    # ------------------------------------------------------------------ #
    #  LLM 意图识别
    # ------------------------------------------------------------------ #

    async def _detect_intent_llm(
        self,
        message: str,
        current_wiki_id: str | None,
    ) -> IntentResult:
        """使用 budget_model 进行 LLM 意图识别."""
        response = await self.llm_gateway.generate(
            messages=[
                {"role": "user", "content": f"Classify the intent of this message: '{message}'"},
            ],
            system=INTENT_SYSTEM_PROMPT,
            model=self.llm_gateway.budget_model,
            max_tokens=256,
            temperature=0.1,
            operation_type="intent",
            wiki_id=current_wiki_id,
        )

        return self._parse_llm_intent_response(response.content, message)

    def _parse_llm_intent_response(self, content: str, original_message: str) -> IntentResult:
        """解析 LLM 返回的 JSON 意图结果."""
        # 尝试从代码块中提取 JSON
        json_text = content.strip()
        if "```json" in json_text:
            start = json_text.find("```json") + 7
            end = json_text.find("```", start)
            if end > start:
                json_text = json_text[start:end].strip()
        elif "```" in json_text:
            start = json_text.find("```") + 3
            end = json_text.find("```", start)
            if end > start:
                json_text = json_text[start:end].strip()

        try:
            data = json.loads(json_text)
        except json.JSONDecodeError:
            # JSON 解析失败，回退到 query
            return IntentResult(
                intent="query",
                params={"question": original_message},
                confidence=0.5,
            )

        intent = data.get("intent", "unknown")
        params = data.get("params", {})
        confidence = float(data.get("confidence", 0.8))

        # 验证意图合法性
        valid_intents = {"ingest", "query", "lint", "edit", "switch_wiki", "archive", "unknown"}
        if intent not in valid_intents:
            intent = "query"
            params = {"question": original_message}
            confidence = 0.5

        # 确保 query 意图有 question 参数
        if intent == "query" and "question" not in params:
            params["question"] = original_message

        return IntentResult(
            intent=intent,
            params=params,
            confidence=confidence,
        )

    # ------------------------------------------------------------------ #
    #  辅助方法
    # ------------------------------------------------------------------ #

    def _extract_params(self, intent: str, match: re.Match, text: str) -> dict:
        """从正则匹配中提取参数."""
        params: dict = {}
        groups = match.groups()

        if intent == "switch_wiki" and groups:
            params["wiki_name"] = groups[0].strip()
        elif intent == "ingest":
            if groups and groups[0]:
                params["source_hint"] = groups[0].strip()
            else:
                params["source_hint"] = ""
        elif intent == "edit" and groups:
            params["page_path"] = groups[0].strip()
        elif intent in ("chat", "query"):
            if groups and groups[0]:
                params["question"] = groups[0].strip()
            else:
                params["question"] = text

        return params

    def _is_question(self, text: str) -> bool:
        """判断文本是否为问句."""
        for pattern in QUESTION_PATTERNS:
            if pattern.match(text):
                return True
        return False
