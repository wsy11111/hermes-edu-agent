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
        """
        Args:
            model_name: Cross-encoder 模型名.
                        默认尝试 BGE-Reranker → MiniLM → TF-IDF 兜底
        """
        self.model_name = model_name
        self._model = None
        self._fallback = False

    def _load_model(self):
        if self._model is not None:
            return
        models_to_try = [
            self.model_name,
            "BAAI/bge-reranker-v2-m3",
            "cross-encoder/ms-marco-MiniLM-L-6-v2",
        ]
        for name in models_to_try:
            if name is None:
                continue
            try:
                from sentence_transformers import CrossEncoder
                self._model = CrossEncoder(name)
                log.info("Reranker: loaded %s", name)
                return
            except Exception:
                continue

        log.warning("No cross-encoder available, using TF-IDF fallback reranker")
        self._fallback = True

    def rerank(self, query: str, candidates: List[dict],
               text_field: str = "text", top_k: int = 10) -> List[Tuple[int, float]]:
        """
        Cross-encoder 精排.

        Args:
            query: 用户查询
            candidates: 候选文档列表 [{"text": "...", ...}, ...]
            text_field: 文档文本字段
            top_k: 返回数量

        Returns:
            [(candidate_index_in_original_list, score), ...] 按分数降序
        """
        if not candidates:
            return []

        if self._fallback or self._model is None:
            return self._fallback_rerank(query, candidates, text_field, top_k)

        self._load_model()

        # 构造 (query, doc_text) 对
        pairs = [(query, doc[text_field][:1000]) for doc in candidates]
        scores = self._model.predict(pairs, show_progress_bar=False)

        # 归一并排序
        scores = np.array(scores).flatten()
        # sigmoid 映射到 [0, 1]
        scores = 1.0 / (1.0 + np.exp(-scores))
        ranked = sorted(enumerate(scores), key=lambda x: -x[1])
        return [(idx, round(float(s), 4)) for idx, s in ranked[:top_k]]

    def _fallback_rerank(self, query: str, candidates: List[dict],
                         text_field: str = "text", top_k: int = 10) -> List[Tuple[int, float]]:
        """
        TF-IDF 兜底重排序 — 纯本地，不依赖模型下载.

        计算 query 与每个 doc 的 TF-IDF 余弦相似度作为排序分数。
        """
        from sklearn.feature_extraction.text import TfidfVectorizer

        docs = [doc[text_field][:1000] for doc in candidates]
        all_texts = [query] + docs
        vectorizer = TfidfVectorizer(max_features=512)
        tfidf = vectorizer.fit_transform(all_texts).toarray()
        query_vec = tfidf[0]
        doc_vecs = tfidf[1:]

        # 余弦相似度
        q_norm = np.linalg.norm(query_vec) or 1.0
        scores = (doc_vecs @ query_vec) / (np.linalg.norm(doc_vecs, axis=1) * q_norm + 1e-8)
        ranked = sorted(enumerate(scores), key=lambda x: -x[1])
        return [(idx, round(float(s), 4)) for idx, s in ranked[:top_k] if s > 0]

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
        candidate_indices = []
        for idx, info in ranked[:n_candidates]:
            doc = dict(all_documents[idx])
            doc["_merge_score"] = info["score"]
            doc["_sources"] = info["sources"]
            candidates.append(doc)
            candidate_indices.append(idx)

        # Step 3: Cross-encoder 精排
        reranked = self.rerank(query, candidates, text_field=text_field, top_k=top_k)

        # Step 4: 组装最终结果
        results = []
        for cand_idx, rerank_score in reranked:
            doc = candidates[cand_idx]
            doc["score"] = rerank_score
            doc["_rerank_score"] = rerank_score
            results.append(doc)

        return results
