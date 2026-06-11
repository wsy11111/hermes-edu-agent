"""
分块策略 Benchmark — 对 PDF 跑全部 6 种策略 × 5 个指标，选最优.

用法:
    from rag.benchmark import benchmark_pdf, print_leaderboard
    result = benchmark_pdf("docs/example.pdf")
    print_leaderboard(result)

CLI:
    python -m rag.benchmark docs/example.pdf
    python -m rag.benchmark docs/example.pdf --compare
"""

import logging
import sys
import time
from pathlib import Path
from typing import List

import numpy as np

from .pdf_parser import PDFParser
from .chunking import chunk_document
from .metrics import evaluate

log = logging.getLogger(__name__)

ALL_STRATEGIES = ["fixed-size", "recursive", "semantic", "qa-regex", "proposition", "split-merge"]

STRATEGY_NAMES = {
    "fixed-size": "固定分块",
    "recursive": "递归分块",
    "semantic": "语义分块",
    "qa-regex": "LLM-regex",
    "proposition": "命题级分块",
    "split-merge": "拆分合并",
}

METRIC_NAMES = {
    "co_ref_completeness": "引用完整性",
    "context_coherence": "上下文连贯性",
    "block_integrity": "块完整性",
    "intra_chunk_consistency": "块内一致性",
    "length_distribution": "块长度分布",
}


def benchmark_pdf(pdf_path: str, engine: str = "pdfplumber",
                  min_tokens: int = 100, max_tokens: int = 1100) -> dict:
    """
    对单个 PDF 跑全部 6 种策略 × 5 个指标.

    Returns:
        {
            "source": pdf_path,
            "text_length": N,
            "num_strategies": 6,
            "results": {
                "fixed-size": {"chunks": [...], "num_chunks": N, "metrics": {...}},
                ...
            },
            "leaderboard": [("split-merge", 0.8521), ...],  # 按总分降序
            "best": {"strategy": "split-merge", "score": 0.8521},
            "time": seconds,
        }
    """
    t0 = time.time()

    # 1. PDF 解析
    parser = PDFParser(engine)
    text = parser.parse(pdf_path)
    if not text.strip():
        raise ValueError(f"PDF 解析失败: {pdf_path}")
    log.info("PDF parsed: %d chars, benchmarking %d strategies...",
             len(text), len(ALL_STRATEGIES))

    # 2. 逐策略测试
    results = {}
    for strategy in ALL_STRATEGIES:
        t1 = time.time()
        chunks = chunk_document(text, strategy=strategy,
                                min_tokens=min_tokens, max_tokens=max_tokens)
        metrics = evaluate(chunks, text)
        elapsed = round(time.time() - t1, 2)
        results[strategy] = {
            "chunks": chunks,
            "num_chunks": len(chunks),
            "metrics": metrics,
            "time": elapsed,
        }
        log.info("  %-15s %4d chunks | overall=%.4f | %.2fs",
                 strategy, len(chunks), metrics["overall"], elapsed)

    # 3. 排行榜
    leaderboard = sorted(
        [(s, results[s]["metrics"]["overall"]) for s in ALL_STRATEGIES],
        key=lambda x: -x[1],
    )

    best = leaderboard[0]
    total_time = round(time.time() - t0, 2)
    log.info("Best: %s (overall=%.4f) | total: %.2fs", best[0], best[1], total_time)

    return {
        "source": pdf_path,
        "text_length": len(text),
        "num_strategies": len(ALL_STRATEGIES),
        "results": results,
        "leaderboard": leaderboard,
        "best": {"strategy": best[0], "score": best[1]},
        "time": total_time,
    }


def print_leaderboard(result: dict):
    """打印策略排行榜."""
    print("\n" + "=" * 90)
    print(f"  Chunking Strategy Benchmark — {Path(result['source']).name}")
    print(f"  {result['text_length']} chars | {result['num_strategies']} strategies | {result['time']}s")
    print("=" * 90)

    # 表头
    header = f"  {'Rank':<5} {'Strategy':<18} {'Chunks':>6}"
    for key in ["co_ref_completeness", "context_coherence", "block_integrity",
                "intra_chunk_consistency", "length_distribution"]:
        header += f" {METRIC_NAMES[key]:>10}"
    header += f" {'Overall':>10}"
    print(header)
    print("  " + "-" * 88)

    # 每行
    for rank, (strategy, overall) in enumerate(result["leaderboard"], 1):
        m = result["results"][strategy]["metrics"]
        name = STRATEGY_NAMES.get(strategy, strategy)
        marker = " ★" if rank == 1 else ""
        line = f"  {rank:<5} {name:<18} {result['results'][strategy]['num_chunks']:>6}"
        for key in ["co_ref_completeness", "context_coherence", "block_integrity",
                    "intra_chunk_consistency", "length_distribution"]:
            line += f" {m[key]['score']:>10.4f}"
        line += f" {overall:>10.4f}{marker}"
        print(line)

    print("=" * 90)

    # 推荐
    print(f"\n  推荐策略: {STRATEGY_NAMES.get(result['best']['strategy'], result['best']['strategy'])}"
          f" (综合得分 {result['best']['score']:.4f})")
    print()


def print_detail_comparison(result: dict):
    """打印逐指标对比表."""
    strategies = [s for s, _ in result["leaderboard"]]
    metrics_keys = [
        "co_ref_completeness", "context_coherence", "block_integrity",
        "intra_chunk_consistency", "length_distribution",
    ]

    print("\n" + "=" * 90)
    print("  Per-Metric Comparison")
    print("=" * 90)

    for key in metrics_keys:
        name = METRIC_NAMES[key]
        print(f"\n  {name}:")
        ranked = sorted(strategies, key=lambda s: result["results"][s]["metrics"][key]["score"], reverse=True)
        for rank, s in enumerate(ranked, 1):
            score = result["results"][s]["metrics"][key]["score"]
            detail = result["results"][s]["metrics"][key].get("detail", "")
            marker = " ← best" if rank == 1 else ""
            print(f"    {rank}. {STRATEGY_NAMES[s]:<15} {score:.4f}{marker}  {detail}")
    print()


def auto_chunk(pdf_path: str, engine: str = "pdfplumber") -> List[dict]:
    """
    自动选最优策略并返回分块结果.

    Returns:
        最优策略的 chunks 列表
    """
    result = benchmark_pdf(pdf_path, engine=engine)
    best_strategy = result["best"]["strategy"]
    log.info("Auto-selected: %s (score=%.4f)", best_strategy, result["best"]["score"])
    return result["results"][best_strategy]["chunks"]


# ==================================================================
# CLI
# ==================================================================

if __name__ == "__main__":
    import argparse

    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")

    ap = argparse.ArgumentParser(description="Chunking Strategy Benchmark")
    ap.add_argument("pdf", help="PDF file path")
    ap.add_argument("--engine", default="pdfplumber", choices=["pdfplumber", "pymupdf", "auto"])
    ap.add_argument("--min-tokens", type=int, default=100)
    ap.add_argument("--max-tokens", type=int, default=1100)
    ap.add_argument("--compare", action="store_true", help="Show per-metric comparison")
    args = ap.parse_args()

    if not Path(args.pdf).exists():
        print(f"File not found: {args.pdf}")
        sys.exit(1)

    result = benchmark_pdf(args.pdf, engine=args.engine,
                           min_tokens=args.min_tokens, max_tokens=args.max_tokens)
    print_leaderboard(result)

    if args.compare:
        print_detail_comparison(result)
