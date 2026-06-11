"""
BM25 稀疏检索 — 精确术语匹配.

使用 rank-bm25 库，支持中英文分词。
"""

import logging
import re
from typing import List, Tuple

import numpy as np

log = logging.getLogger(__name__)


def _tokenize(text: str) -> List[str]:
    """中英文混合分词: 中文逐字二元组 + 英文空格分词."""
    tokens = []
    # 中文: 二元组 (bigram)
    chinese_chars = re.findall(r'[一-鿿]+', text)
    for segment in chinese_chars:
        for i in range(len(segment) - 1):
            tokens.append(segment[i:i + 2])
        if len(segment) == 1:
            tokens.append(segment)
    # 英文: 按空格和标点分词
    english_parts = re.sub(r'[一-鿿]+', ' ', text)
    for word in re.findall(r'[a-zA-Z0-9]{2,}', english_parts):
        tokens.append(word.lower())
    return tokens


class BM25Retriever:
    """BM25 稀疏检索器."""

    def __init__(self):
        self._corpus: List[str] = []
        self._documents: List[dict] = []
        self._model = None
        self._tokenized_corpus: List[List[str]] = []

    def index(self, documents: List[dict], text_field: str = "text"):
        """
        建 BM25 索引.

        Args:
            documents: [{"text": "...", "id": "...", ...}, ...]
            text_field: 文档文本的字段名
        """
        self._documents = documents
        self._corpus = [doc[text_field] for doc in documents]
        self._tokenized_corpus = [_tokenize(t) for t in self._corpus]

        try:
            from rank_bm25 import BM25Okapi
            self._model = BM25Okapi(self._tokenized_corpus)
            log.info("BM25 indexed: %d documents", len(documents))
        except ImportError:
            log.warning("rank-bm25 not installed. Run: pip install rank-bm25")
            self._model = None

    def search(self, query: str, top_k: int = 20) -> List[Tuple[int, float]]:
        """
        BM25 检索.

        Returns:
            [(doc_index, score), ...] 按分数降序
        """
        if self._model is None:
            return self._fallback_search(query, top_k)

        tokens = _tokenize(query)
        scores = self._model.get_scores(tokens)
        ranked = sorted(enumerate(scores), key=lambda x: -x[1])
        # 归一化分数到 [0, 1]
        max_score = max(scores) if len(scores) > 0 and max(scores) > 0 else 1.0
        return [(idx, round(s / max_score, 4)) for idx, s in ranked[:top_k] if s > 0]

    def _fallback_search(self, query: str, top_k: int = 20) -> List[Tuple[int, float]]:
        """无 rank-bm25 时的简易 TF-IDF 兜底."""
        query_tokens = set(_tokenize(query))
        if not query_tokens:
            return []

        # 计算文档频率
        N = len(self._tokenized_corpus)
        df = {}
        for tokens in self._tokenized_corpus:
            for t in set(tokens):
                df[t] = df.get(t, 0) + 1

        scores = []
        for idx, tokens in enumerate(self._tokenized_corpus):
            tf = {}
            for t in tokens:
                tf[t] = tf.get(t, 0) + 1
            score = 0.0
            for qt in query_tokens:
                if qt in tf and qt in df:
                    idf = np.log((N - df[qt] + 0.5) / (df[qt] + 0.5) + 1)
                    score += tf[qt] * idf
            if score > 0:
                scores.append((idx, score))

        scores.sort(key=lambda x: -x[1])
        max_s = max(s[1] for s in scores) if scores else 1.0
        return [(idx, round(s / max_s, 4)) for idx, s in scores[:top_k]]
