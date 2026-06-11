"""
统一知识库 — PDF 加载 → 分块 → 三路建索引 → 多路检索 → reranker 精排.

用法:
    store = KnowledgeStore()
    store.add_pdf("docs/example.pdf")               # 加载 PDF
    store.add_text("Python 循环教程", text="...")    # 或直接加文本
    results = store.search("Scratch 循环怎么用")     # 检索
"""

import logging
import uuid
from pathlib import Path
from typing import List

from .pdf_parser import PDFParser
from .chunking import chunk_document, count_tokens
from .retrievers import BM25Retriever, DenseRetriever, KeywordRetriever, CrossEncoderReranker

log = logging.getLogger(__name__)

# 默认分块参数
DEFAULT_MIN_TOKENS = 100
DEFAULT_MAX_TOKENS = 1100


class KnowledgeStore:
    """统一知识库 — 支持 PDF 导入和文本导入，三路检索 + reranker."""

    def __init__(self, embedding_model: str = None, reranker_model: str = None):
        """
        Args:
            embedding_model: Dense 检索的 embedding 模型名
            reranker_model: Cross-encoder reranker 模型名
        """
        self._documents: List[dict] = []
        self._sources: List[str] = []

        # 三路检索器
        self.bm25 = BM25Retriever()
        self.dense = DenseRetriever(model_name=embedding_model)
        self.keyword = KeywordRetriever()

        # Cross-encoder 精排
        self.reranker = CrossEncoderReranker(model_name=reranker_model)

        self._indexed = False

    # ── 数据导入 ──

    def add_pdf(self, pdf_path: str, strategy: str = "split-merge",
                engine: str = "pdfplumber", **chunk_kwargs) -> List[dict]:
        """
        导入 PDF: 解析 → 分块 → 加入知识库.

        Returns:
            新增的 chunks 列表
        """
        parser = PDFParser(engine)
        text = parser.parse(pdf_path)
        if not text.strip():
            log.warning("PDF empty: %s", pdf_path)
            return []

        return self.add_text(
            text,
            source=Path(pdf_path).name,
            strategy=strategy,
            **chunk_kwargs,
        )

    def add_text(self, text: str, source: str = "manual",
                 strategy: str = "split-merge",
                 min_tokens: int = DEFAULT_MIN_TOKENS,
                 max_tokens: int = DEFAULT_MAX_TOKENS) -> List[dict]:
        """
        导入文本: 分块 → 加入知识库.

        Returns:
            新增的 chunks 列表
        """
        chunks = chunk_document(
            text, strategy=strategy,
            min_tokens=min_tokens, max_tokens=max_tokens,
        )

        for c in chunks:
            doc = {
                "id": uuid.uuid4().hex[:12],
                "text": c["text"],
                "tokens": c.get("tokens", count_tokens(c["text"])),
                "source": source,
                "chunk_strategy": c.get("strategy", strategy),
            }
            self._documents.append(doc)

        self._sources.append(source)
        self._indexed = False  # 需要重建索引
        log.info("Added %d chunks from '%s' (strategy=%s, total=%d docs)",
                 len(chunks), source, strategy, len(self._documents))

        return self._documents[-len(chunks):]

    def add_documents(self, documents: List[dict]):
        """直接导入已分块的文档列表."""
        for doc in documents:
            if "id" not in doc:
                doc["id"] = uuid.uuid4().hex[:12]
            if "tokens" not in doc:
                doc["tokens"] = count_tokens(doc.get("text", ""))
            self._documents.append(doc)
        self._indexed = False
        log.info("Added %d documents (total=%d)", len(documents), len(self._documents))

    # ── 建索引 ──

    def build_index(self):
        """为所有已导入文档建三路索引."""
        if not self._documents:
            log.warning("No documents to index")
            return

        self.bm25.index(self._documents, text_field="text")
        try:
            self.dense.index(self._documents, text_field="text")
        except Exception as e:
            log.warning("Dense indexing failed (will skip dense): %s", e)

        self.keyword.index(self._documents)
        self._indexed = True
        log.info("Index built: %d documents (BM25 + Dense + Keyword)", len(self._documents))

    # ── 检索 ──

    def search(self, query: str, top_k: int = 10,
               topic: str = "", use_reranker: bool = True) -> List[dict]:
        """
        三路检索 + reranker 精排.

        Args:
            query: 用户查询
            top_k: 返回数量
            topic: 可选的主题过滤 (scratch/python/ai)
            use_reranker: 是否启用 Cross-encoder 精排

        Returns:
            [{"text": "...", "score": 0.95, "_sources": ["bm25","dense"], ...}, ...]
        """
        if not self._indexed:
            self.build_index()

        if not self._documents:
            return []

        # 三路检索
        sparse_results = self.bm25.search(query, top_k=20)
        try:
            dense_results = self.dense.search(query, top_k=20)
        except Exception:
            dense_results = []
        keyword_results = self.keyword.search(query, topic=topic, top_k=20)

        log.debug("Search: bm25=%d, dense=%d, keyword=%d",
                  len(sparse_results), len(dense_results), len(keyword_results))

        # 合并 + reranker 精排
        if use_reranker and (sparse_results or dense_results or keyword_results):
            return self.reranker.merge_and_rerank(
                query,
                sparse_results=sparse_results,
                dense_results=dense_results,
                keyword_results=keyword_results,
                all_documents=self._documents,
                text_field="text",
                top_k=top_k,
            )

        # 不启用 reranker: 加权合并直接返回
        merged = self._merge_simple(
            sparse_results, dense_results, keyword_results, top_k
        )
        return [dict(self._documents[idx], score=s) for idx, s in merged[:top_k]]

    def _merge_simple(self, sparse: list, dense: list, keyword: list,
                      top_k: int) -> list:
        """无 reranker 时的简单加权合并."""
        scores: dict[int, float] = {}
        for idx, s in sparse:
            scores[idx] = scores.get(idx, 0) + s * 0.3
        for idx, s in dense:
            scores[idx] = scores.get(idx, 0) + s * 0.5
        for idx, s in keyword:
            scores[idx] = scores.get(idx, 0) + s * 0.2
        return sorted(scores.items(), key=lambda x: -x[1])[:top_k]

    # ── 统计 ──

    def stats(self) -> dict:
        return {
            "total_documents": len(self._documents),
            "total_sources": len(set(self._sources)),
            "sources": list(set(self._sources)),
            "indexed": self._indexed,
            "total_tokens": sum(d.get("tokens", 0) for d in self._documents),
        }

    def clear(self):
        """清空知识库."""
        self._documents.clear()
        self._sources.clear()
        self.bm25 = BM25Retriever()
        self.dense = DenseRetriever()
        self.keyword = KeywordRetriever()
        self._indexed = False


# 全局单例
_store: KnowledgeStore | None = None


def get_knowledge_store() -> KnowledgeStore:
    global _store
    if _store is None:
        _store = KnowledgeStore()
        # 导入预置知识
        from .knowledge import KNOWLEDGE_ITEMS
        docs = []
        for item in KNOWLEDGE_ITEMS:
            docs.append({
                "id": item["id"],
                "text": f"[{item['concept']}] {item['content']}",
                "topic": item["topic"],
                "concept": item["concept"],
                "keywords": item["keywords"],
                "difficulty": item["difficulty"],
                "source": "builtin",
            })
        _store.add_documents(docs)
        _store.build_index()
    return _store
