"""
EduRAG Context Engine — 编程教育知识库 RAG 引擎
===============================================
基于 Hermes Agent ContextEngine ABC 实现，
将三路检索(BM25+Dense+Keyword) + Cross-encoder 精排
接入 Hermes Agent 核心流程。

对应原 edu-agent 模块:
  archive/rag/engine.py    → EduRAGContextEngine
  archive/rag/knowledge.py  → 14条预置知识 (保留)
  archive/rag/triggers.py   → 38个触发词 (保留)
  archive/rag/retrievers/   → 三路检索器 (保留)
  archive/rag/knowledge_store.py → 统一知识库 (保留)

Hermes 扩展点:
  ContextEngine.get_tool_schemas()  → edu_search 工具
  ContextEngine.handle_tool_call()  → 检索派发
  pre_llm_call hook                → RAG 上下文注入
"""

import json
import logging
import time
from typing import Any, Dict, List, Optional

from agent.context_engine import ContextEngine

from .triggers import detect_edu_query, classify_query, extract_keywords
from .knowledge_store import KnowledgeStore, get_knowledge_store

log = logging.getLogger(__name__)

# 查询改写映射 (口语→术语)
QUERY_REWRITE_MAP = {
    "那个一直转": "循环 重复执行",
    "方块怎么搞": "变量和数据类型",
    "让游戏变好玩": "游戏设计 音效 关卡 得分",
    "蛇不会变长": "克隆 列表 角色复制",
}


class EduRAGContextEngine(ContextEngine):
    """教育 RAG 上下文引擎 — 三路检索 + Reranker 精排 + 上下文注入."""

    # ── Identity ──────────────────────────────────────────────────

    @property
    def name(self) -> str:
        return "edu-rag"

    # ── Constructor ───────────────────────────────────────────────

    def __init__(self, store: KnowledgeStore = None):
        super().__init__()
        self._store = store

    @property
    def store(self) -> KnowledgeStore:
        if self._store is None:
            self._store = get_knowledge_store()
        return self._store

    # ── ContextEngine: Token Tracking ─────────────────────────────

    def update_from_response(self, usage: Dict[str, Any]) -> None:
        """从 API 响应更新 token 使用量."""
        self.last_prompt_tokens = usage.get("prompt_tokens", 0)
        self.last_completion_tokens = usage.get("completion_tokens", 0)
        self.last_total_tokens = usage.get("total_tokens", 0)
        self.context_length = usage.get("context_length",
                                         self.context_length or 128000)
        self.threshold_tokens = int(self.context_length * self.threshold_percent)

    def should_compress(self, prompt_tokens: int = None) -> bool:
        """判断是否需要压缩 — 默认行为."""
        if prompt_tokens is None:
            prompt_tokens = self.last_prompt_tokens
        if not self.threshold_tokens:
            return False
        return prompt_tokens > self.threshold_tokens

    def compress(
        self,
        messages: List[Dict[str, Any]],
        current_tokens: int = None,
        focus_topic: str = None,
    ) -> List[Dict[str, Any]]:
        """压缩消息列表 — 使用默认行为 (保留最近消息)."""
        if not messages:
            return messages

        # 默认策略: 保留 system prompt + 最后 protect_last_n 条消息
        head = messages[:self.protect_first_n]
        tail = messages[-self.protect_last_n:] if len(messages) > self.protect_last_n else []
        self.compression_count += 1

        log.info("edu-rag compress: %d → %d messages (count=%d)",
                 len(messages), len(head) + len(tail), self.compression_count)
        return head + tail

    # ── ContextEngine: Session Lifecycle ──────────────────────────

    def on_session_start(self, session_id: str, **kwargs) -> None:
        """会话启动 — 确保知识库索引就绪."""
        log.info("edu-rag session start: %s", session_id)
        self.store.build_index()
        log.info("edu-rag: %d documents indexed", self.store.stats()["total_documents"])

    def on_session_end(self, session_id: str, messages: List[Dict[str, Any]]) -> None:
        """会话结束 — 统计信息."""
        log.info("edu-rag session end: %s (searches performed, compression_count=%d)",
                 session_id, self.compression_count)

    # ── ContextEngine: Tool Schemas ───────────────────────────────

    def get_tool_schemas(self) -> List[Dict[str, Any]]:
        """提供 edu_search 工具的 OpenAI function calling schema."""
        return [
            {
                "type": "function",
                "function": {
                    "name": "edu_search",
                    "description": (
                        "搜索编程教育知识库，获取知识点解释、课程内容和教学方法。"
                        "覆盖 Scratch (图形化编程)、Python (代码编程) 和 AI 通识。"
                        "当你需要解答学生关于编程概念、语法、项目设计的问题时使用此工具。"
                    ),
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "query": {
                                "type": "string",
                                "description": "搜索关键词或学生的问题，支持中文和英文",
                            },
                            "topic": {
                                "type": "string",
                                "enum": ["scratch", "python", "ai", ""],
                                "description": "限定知识主题范围，留空则搜索全部",
                            },
                            "top_k": {
                                "type": "integer",
                                "minimum": 1,
                                "maximum": 10,
                                "description": "返回结果数量，默认3",
                            },
                        },
                        "required": ["query"],
                    },
                },
            },
        ]

    def handle_tool_call(self, name: str, args: Dict[str, Any], **kwargs) -> str:
        """处理 edu_search 工具调用 — 执行三路检索."""
        if name != "edu_search":
            return json.dumps({"error": f"Unknown tool: {name}"})

        query = str(args.get("query", "")).strip()
        topic = str(args.get("topic", ""))
        top_k = min(int(args.get("top_k", 3)), 10)

        if not query:
            return json.dumps({"error": "搜索关键词不能为空"}, ensure_ascii=False)

        log.info("edu_search: query='%s', topic='%s', top_k=%d", query, topic, top_k)

        results = self._search(query, topic=topic, top_k=top_k)

        if not results:
            return json.dumps({
                "query": query,
                "results": [],
                "hint": f"知识库中未找到「{query}」的精确匹配。建议尝试: for循环、变量、列表(python)；循环、克隆(scratch)",
            }, ensure_ascii=False)

        formatted = []
        for i, r in enumerate(results, 1):
            formatted.append({
                "rank": i,
                "concept": r.get("concept", ""),
                "topic": r.get("topic", ""),
                "content": r.get("text", ""),
                "relevance": round(r.get("score", 0), 4),
                "sources": r.get("_sources", []),
            })

        return json.dumps({
            "query": query,
            "topic": topic or "all",
            "results": formatted,
        }, ensure_ascii=False)

    # ── Public API: Search ────────────────────────────────────────

    def _search(self, query: str, topic: str = "", top_k: int = 5) -> List[dict]:
        """执行三路检索 — 查询改写 + 检索 + Reranker 精排."""
        rewritten = self._rewrite_query(query)
        log.debug("edu-rag: '%s' → '%s'", query, rewritten)
        return self.store.search(rewritten, topic=topic, top_k=top_k)

    def _rewrite_query(self, query: str) -> str:
        """口语化查询改写 — 规则映射 + 关键词提取."""
        query_lower = query.lower()
        for pattern, replacement in QUERY_REWRITE_MAP.items():
            if pattern in query_lower:
                return replacement
        keywords = extract_keywords(query)
        return " ".join(keywords) if keywords else query

    # ── Public API: Context Injection ─────────────────────────────

    def inject_context(self, user_message: str, top_k: int = 3) -> str:
        """
        检测教育查询 → 三路检索 → 生成上下文注入文本。

        由 pre_llm_call hook 调用，将检索结果注入到用户消息中。
        """
        if not detect_edu_query(user_message):
            return ""

        topic = ""
        msg_lower = user_message.lower()
        if "scratch" in msg_lower:
            topic = "scratch"
        elif "python" in msg_lower:
            topic = "python"

        results = self._search(user_message, topic=topic, top_k=top_k)
        if not results:
            return ""

        query_type = classify_query(user_message)
        lines = [
            "",
            "## 课程知识库参考 (自动检索)",
            f"查询类型: {query_type}",
            "",
        ]
        for i, r in enumerate(results, 1):
            score_str = f" (相关度: {r.get('score', 0):.2f})"
            sources = r.get("_sources", [])
            src_str = f" [{' + '.join(sources)}]" if sources else ""
            text = r.get("text", "")[:500]
            lines.append(f"[{i}]{score_str}{src_str}")
            lines.append(f"    {text}")
            lines.append("")

        return "\n".join(lines)

    def system_prompt_enhancement(self) -> str:
        """返回追加到 system prompt 的 RAG 能力描述."""
        topics = sorted(set(
            d.get("topic", "") for d in self.store._documents if d.get("topic")
        ))
        return (
            "\n## 知识库能力\n"
            "你已接入编程教育知识库 (BM25稀疏检索 + 向量语义检索 + 标签匹配 + Cross-encoder精排)，"
            "覆盖: " + ", ".join(topics) + "。\n"
            "当学生提出编程问题时，使用 edu_search 工具检索相关课程内容。\n"
            "请根据检索到的内容给出准确、适龄的解答。"
        )

    # ── Public API: Admin ─────────────────────────────────────────

    def stats(self) -> dict:
        """返回知识库统计信息."""
        return {
            "engine": self.name,
            **self.store.stats(),
            "context_length": self.context_length,
            "compression_count": self.compression_count,
        }
