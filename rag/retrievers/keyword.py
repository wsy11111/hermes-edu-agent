"""
标签/关键词匹配检索 — 基于文档元数据的精确过滤.

三路匹配:
  1. topic 匹配 (scratch/python/ai)
  2. concept 名称精确匹配
  3. keywords 关键词重叠度打分
"""

import logging
from typing import List, Tuple

log = logging.getLogger(__name__)


class KeywordRetriever:
    """标签关键词检索器."""

    def __init__(self):
        self._documents: List[dict] = []
        # 字段映射 — 文档中的哪些字段参与匹配
        self._topic_field = "topic"
        self._concept_field = "concept"
        self._keywords_field = "keywords"

    def index(self, documents: List[dict]):
        """存储文档元数据索引."""
        self._documents = documents
        log.info("Keyword indexed: %d documents", len(documents))

    def search(self, query: str, topic: str = "", top_k: int = 20) -> List[Tuple[int, float]]:
        """
        关键词检索 — 多字段加权打分.

        Returns:
            [(doc_index, score), ...] 按分数降序
        """
        query_lower = query.lower()
        scores: List[Tuple[int, float]] = []

        for idx, doc in enumerate(self._documents):
            score = 0.0

            # 1. Topic 匹配 — 精确命中 +3
            doc_topic = doc.get(self._topic_field, "")
            if topic and doc_topic == topic:
                score += 3.0
            elif topic and topic in str(doc_topic):
                score += 1.5

            # 2. Concept 名称匹配 — 精确命中 +5, 部分命中 +2
            concept = doc.get(self._concept_field, "")
            if concept and concept in query:
                score += 5.0
            elif concept and query_lower in concept.lower():
                score += 2.0

            # 3. Keywords 重叠度 — 每命中一个 +1
            keywords = doc.get(self._keywords_field, [])
            if isinstance(keywords, str):
                keywords = [keywords]
            for kw in keywords:
                if kw.lower() in query_lower:
                    score += 1.0

            # 4. 文本内容中包含查询词 — 额外加分
            text = doc.get("text", doc.get("content", ""))
            if query_lower in text.lower():
                score += 2.0

            if score > 0:
                scores.append((idx, score))

        scores.sort(key=lambda x: -x[1])
        # 归一化
        max_s = max(s[1] for s in scores) if scores else 1.0
        return [(idx, round(s / max_s, 4)) for idx, s in scores[:top_k]]
