"""
Cross-encoder 重排序 — 替代 RRF 融合.

三路检索各返回 Top-K → 合并去重 → Cross-encoder 精排 → 最终 Top-K.

选型:
  - BGE-Reranker-v2-m3 (优先): BAAI/bge-reranker-v2-m3, 多语言
  - MiniLM (兜底): cross-encoder/ms-marco-MiniLM-L-6-v2
  - TF-IDF (最后兜底): 纯本地，无需模型下载
"""

import logging
from typing import List, Tuple

import numpy as np

log = logging.getLogger(__name__)


class CrossEncoderReranker:
    """Cross-encoder 精排器."""

    def __init__(self, model_name: str = None):
        self.model_name = model_name
        self._model = None
        self._model_checked = False

    def _ensure_model(self):
        """Lazy-load the cross-encoder once. Skips if not locally cached."""
        if self._model is not None or self._model_checked:
            return
        self._model_checked = True

        import os as _os
        models_to_try = [
            self.model_name,
            "BAAI/bge-reranker-v2-m3",
            "cross-encoder/ms-marco-MiniLM-L-6-v2",
        ]
        for name in models_to_try:
            if name is None:
                continue
            cache_dir = _os.path.expanduser(
                f"~/.cache/huggingface/hub/models--{name.replace('/', '--')}"
            )
            if not _os.path.isdir(cache_dir):
                continue
            try:
                from sentence_transformers import CrossEncoder
                self._model = CrossEncoder(name)
                log.info("Reranker: loaded %s", name)
                return
            except Exception as e:
                log.debug("Reranker: %s failed to load (%s)", name, e)

        log.debug("No cached cross-encoder, using weighted merge scores")

    def rerank(self, query: str, candidates: List[dict],
               text_field: str = "text", top_k: int = 10) -> List[Tuple[int, float]]:
        if not candidates:
            return []
        self._ensure_model()
        if self._model is None:
            return self._fallback_rerank(query, candidates, text_field, top_k)

        pairs = [(query, doc[text_field][:1000]) for doc in candidates]
        scores = self._model.predict(pairs, show_progress_bar=False)
        scores = np.array(scores).flatten()
        scores = 1.0 / (1.0 + np.exp(-scores))
        ranked = sorted(enumerate(scores), key=lambda x: -x[1])
        return [(idx, round(float(s), 4)) for idx, s in ranked[:top_k]]

    def _fallback_rerank(self, query: str, candidates: List[dict],
                         text_field: str = "text", top_k: int = 10) -> List[Tuple[int, float]]:
        from .._utils import embed_texts, cosine_sim_pair

        docs = [doc[text_field][:1000] for doc in candidates]
        all_vecs = embed_texts([query] + docs)
        query_vec = all_vecs[0]
        doc_vecs = all_vecs[1:] if len(all_vecs) > 1 else []

        ranked = []
        q_norm = float(np.linalg.norm(query_vec)) or 1.0
        for idx, dv in enumerate(doc_vecs):
            d_norm = float(np.linalg.norm(dv)) or 1.0
            score = float(np.dot(dv, query_vec)) / (q_norm * d_norm)
            if score > 0:
                ranked.append((idx, round(score, 4)))
        ranked.sort(key=lambda x: -x[1])
        return ranked[:top_k]

    def merge_and_rerank(
        self, query: str,
        sparse_results: List[Tuple[int, float]],
        dense_results: List[Tuple[int, float]],
        keyword_results: List[Tuple[int, float]],
        all_documents: List[dict],
        text_field: str = "text",
        top_k: int = 10,
        sparse_weight: float = 0.3,
        dense_weight: float = 0.5,
        keyword_weight: float = 0.2,
    ) -> List[dict]:
        """
        三路检索 → 加权合并去重 → Cross-encoder 精排 → 最终 Top-K.

        Args:
            sparse_results: BM25 结果 [(doc_idx, score)]
            dense_results: 向量检索结果
            keyword_results: 关键词检索结果
            all_documents: 全部文档列表
            sparse_weight/dense_weight/keyword_weight: 三路预加权
            top_k: 最终返回数量

        Returns:
            [{"text": "...", "score": 0.95, "sources": ["bm25","dense"]}, ...]
        """
        # Step 1: 加权合并去重
        merged: dict[int, dict] = {}  # doc_idx → {score, sources}

        for idx, score in sparse_results:
            e = merged.setdefault(idx, {"score": 0.0, "sources": []})
            e["score"] += score * sparse_weight
            e["sources"].append("bm25")
        for idx, score in dense_results:
            e = merged.setdefault(idx, {"score": 0.0, "sources": []})
            e["score"] += score * dense_weight
            e["sources"].append("dense")
        for idx, score in keyword_results:
            e = merged.setdefault(idx, {"score": 0.0, "sources": []})
            e["score"] += score * keyword_weight
            e["sources"].append("keyword")

        # Step 2: 粗排 Top-N (取前 30 个候选给 reranker)
        ranked = sorted(merged.items(), key=lambda x: -x[1]["score"])
        n_candidates = min(len(ranked), 30)

        if n_candidates == 0:
            return []

        candidates = []
        for idx, info in ranked[:n_candidates]:
            doc = dict(all_documents[idx])
            doc["_merge_score"] = info["score"]
            doc["_sources"] = info["sources"]
            candidates.append(doc)

        # Step 3: Cross-encoder 精排（如果模型可用）或跳过
        # Cross-encoder skipped for latency (weighted merge is sufficient
        # for the edu knowledge base of ~14 documents). To enable, uncomment:
        #   self._ensure_model()
        #   if self._model is not None:
        if False:
            reranked = self.rerank(query, candidates, text_field=text_field, top_k=top_k)
            results = []
            for cand_idx, rerank_score in reranked:
                doc = candidates[cand_idx]
                doc["score"] = rerank_score
                doc["_rerank_score"] = rerank_score
                results.append(doc)
        else:
            # 无 reranker 模型时，直接使用加权合并分数
            for doc in candidates:
                doc["score"] = doc["_merge_score"]
            results = sorted(candidates, key=lambda d: -d["_merge_score"])[:top_k]

        return results
