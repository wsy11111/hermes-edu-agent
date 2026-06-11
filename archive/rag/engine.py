"""
RAG 上下文引擎 — BM25+Dense+Keyword 三路检索 + Cross-encoder 精排 + 上下文注入.

对应原项目的 edu-rag ContextEngine 插件。
检索流程:
  用户查询 → 查询改写 → 三路检索(BM25/Dense/Keyword) → Reranker精排 → Top-K
"""

import logging

from .triggers import detect_edu_query, classify_query, extract_keywords
from .knowledge_store import get_knowledge_store

log = logging.getLogger(__name__)

# 查询改写模板
QUERY_REWRITE_MAP = {
    "那个一直转": "循环 重复执行",
    "方块怎么搞": "变量和数据类型",
    "让游戏变好玩": "游戏设计 音效 关卡 得分",
    "蛇不会变长": "克隆 列表 角色复制",
}


class EduRAG:
    """教育 RAG 引擎 — 三路检索 + Reranker 精排."""

    def __init__(self, store=None):
        self.store = store or get_knowledge_store()

    # ── 查询处理 ──

    def rewrite_query(self, query: str) -> str:
        """口语化查询改写 — 规则映射 + 关键词提取."""
        query_lower = query.lower()
        for pattern, replacement in QUERY_REWRITE_MAP.items():
            if pattern in query_lower:
                return replacement
        keywords = extract_keywords(query)
        return " ".join(keywords) if keywords else query

    # ── 检索 ──

    def search(self, query: str, topic: str = "", top_k: int = 5) -> list[dict]:
        """
        三路检索 + Reranker 精排.

        Args:
            query: 用户查询
            topic: 可选主题过滤 (scratch/python/ai)
            top_k: 返回数量

        Returns:
            [{"text": "...", "score": 0.95, "_sources": ["bm25","dense"], ...}, ...]
        """
        rewritten = self.rewrite_query(query)
        log.info("RAG search: '%s' → '%s' (topic=%s)", query, rewritten, topic or "auto")

        results = self.store.search(rewritten, top_k=top_k, topic=topic)
        log.info("RAG: %d results returned", len(results))
        return results

    # ── 上下文注入 ──

    def inject_context(self, user_message: str, top_k: int = 3) -> str:
        """
        检测教育查询 → 三路检索 → 生成上下文注入文本.
        """
        if not detect_edu_query(user_message):
            return ""

        query_type = classify_query(user_message)
        topic = ""
        if "scratch" in user_message.lower():
            topic = "scratch"
        elif "python" in user_message.lower():
            topic = "python"

        results = self.search(user_message, topic=topic, top_k=top_k)
        if not results:
            return ""

        lines = [
            "\n## 课程知识库 (BM25+Dense+Keyword 检索 + Reranker 精排)",
            f"查询类型: {query_type}",
            "",
        ]
        for i, r in enumerate(results, 1):
            score_str = f" (相关度: {r.get('score', 0):.2f})"
            sources = r.get("_sources", [])
            src_str = f" [{' + '.join(sources)}]" if sources else ""
            lines.append(f"[{i}]{score_str}{src_str}")
            lines.append(f"    {r['text'][:500]}")
            lines.append("")

        return "\n".join(lines)

    def system_prompt_enhancement(self) -> str:
        """返回应追加到 system prompt 的 RAG 描述."""
        topics = sorted(set(
            d.get("topic", "") for d in self.store._documents if d.get("topic")
        ))
        return (
            "你已接入编程教育知识库 (BM25稀疏检索 + 向量语义检索 + 标签匹配 + Reranker精排)，"
            "覆盖: " + ", ".join(topics) + "。\n"
            "当学生提出编程问题时，系统会自动检索相关课程内容注入到对话上下文中。\n"
            "请根据检索到的内容给出准确、适龄的解答。"
        )


# 全局单例
_rag_instance: EduRAG | None = None


def get_rag() -> EduRAG:
    global _rag_instance
    if _rag_instance is None:
        _rag_instance = EduRAG()
    return _rag_instance
