"""
RAG 模块共享工具 — 消除跨文件重复.
"""

import logging
import re
from typing import List, Tuple

import numpy as np

log = logging.getLogger(__name__)

# ── 文本处理 ──

_SENTENCE_SPLIT = re.compile(r'(?<=[。！？?!\.\n])\s*')


def split_sentences(text: str) -> List[str]:
    """中英文分句 (chunking.py + metrics.py 共用)."""
    parts = _SENTENCE_SPLIT.split(text)
    return [p.strip() for p in parts if p.strip() and len(p.strip()) > 1]


# ── 结构化块检测 ──

_STRUCTURED_PATTERNS = {
    "table": re.compile(r'(\|.+\|\s*\n)+'),
    "code": re.compile(r'```[\s\S]*?```'),
    "list": re.compile(r'((?:\d+[\.\)]\s+.+\n)|(?:[-*]\s+.+\n))+'),
}


def detect_structured_blocks(text: str) -> list:
    """检测结构化块: 表格、代码、列表 (chunking.py + metrics.py 共用)."""
    blocks = []
    for block_type, pattern in _STRUCTURED_PATTERNS.items():
        for m in pattern.finditer(text):
            blocks.append({"type": block_type, "span": m.span(), "text": m.group()})
    return sorted(blocks, key=lambda b: b["span"][0])


def structured_boundaries(text: str) -> List[Tuple[int, int]]:
    """返回不可切割的区间范围列表 [(start, end), ...]."""
    boundaries = []
    for p in _STRUCTURED_PATTERNS.values():
        for m in p.finditer(text):
            boundaries.append((m.start(), m.end()))
    return sorted(set(boundaries))


def is_inside_structured(pos: int, boundaries: List[Tuple[int, int]]) -> bool:
    """检查 pos 是否在结构化块内部."""
    return any(start < pos < end for start, end in boundaries)


# ── Embedding 统一接口 ──

_embedding_model = None
_embedding_initialized = False


def get_embedder(model_name: str = "paraphrase-multilingual-MiniLM-L12-v2",
                 tfidf_features: int = 512):
    """
    统一 embedding 获取 — sentence-transformers 优先, sklearn TF-IDF 兜底.
    所有 retriever/metrics 共用此函数.
    """
    global _embedding_model, _embedding_initialized
    if _embedding_initialized:
        return _embedding_model

    # 1. sentence-transformers
    try:
        from sentence_transformers import SentenceTransformer
        _embedding_model = SentenceTransformer(model_name)
        _embedding_model._is_sklearn = False
        log.info("Embedder: loaded %s", model_name)
    except Exception:
        # 2. sklearn TF-IDF 兜底
        from sklearn.feature_extraction.text import TfidfVectorizer
        _embedding_model = TfidfVectorizer(max_features=tfidf_features)
        _embedding_model._is_sklearn = True
        log.info("Embedder: using sklearn TF-IDF fallback")

    _embedding_initialized = True
    return _embedding_model


def embed_texts(texts: List[str]) -> np.ndarray:
    """批量文本 → 向量矩阵 (metrics.py + retrievers 共用)."""
    model = get_embedder()
    if getattr(model, '_is_sklearn', False):
        # 首次调用时 fit，后续 predict
        if not hasattr(model, '_fitted'):
            vecs = model.fit_transform(texts).toarray()
            model._fitted = True
            return vecs
        return model.transform(texts).toarray()
    return np.array(model.encode(texts, show_progress_bar=False, normalize_embeddings=True))


# ── 向量计算 ──

def cosine_similarity_matrix(embeddings: np.ndarray) -> np.ndarray:
    """批量余弦相似度矩阵 — 替代逐对计算."""
    norms = np.linalg.norm(embeddings, axis=1, keepdims=True) + 1e-8
    normalized = embeddings / norms
    return normalized @ normalized.T


def cosine_sim_pair(a: np.ndarray, b: np.ndarray) -> float:
    """两个向量的余弦相似度 (保留给单对场景)."""
    return float(np.dot(a, b) / (np.linalg.norm(a) * np.linalg.norm(b) + 1e-8))
