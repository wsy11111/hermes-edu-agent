"""
Dense 向量检索 — 使用共享 _utils.embed_texts 做向量化.
"""

import logging
from typing import List, Tuple

import numpy as np

from .._utils import get_embedder

log = logging.getLogger(__name__)


class DenseRetriever:
    """向量语义检索器 — 预计算 norms 避免每查询重算."""

    def __init__(self, model_name: str = None):
        self._embeddings: np.ndarray | None = None
        self._norms: np.ndarray | None = None
        self._documents: List[dict] = []
        self._model = None

    def index(self, documents: List[dict], text_field: str = "text"):
        self._documents = documents
        self._model = get_embedder()
        texts = [doc[text_field] for doc in documents]
        from .._utils import embed_texts
        self._embeddings = embed_texts(texts)
        # 预计算 norms
        self._norms = np.linalg.norm(self._embeddings, axis=1) + 1e-8
        log.info("Dense indexed: %d documents, dim=%d", len(documents), self._embeddings.shape[1])

    def search(self, query: str, top_k: int = 20) -> List[Tuple[int, float]]:
        if self._embeddings is None:
            return []
        from .._utils import embed_texts
        query_vec = embed_texts([query]).flatten()
        q_norm = np.linalg.norm(query_vec) + 1e-8
        scores = (self._embeddings @ query_vec) / (self._norms * q_norm)
        ranked = sorted(enumerate(scores), key=lambda x: -x[1])
        return [(idx, round(float(s), 4)) for idx, s in ranked[:top_k] if s > 0]
