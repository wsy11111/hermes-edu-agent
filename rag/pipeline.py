"""
统一评估管道 — PDF 解析 → 分块 → 评估 → Benchmark.

用法:
    from rag.pipeline import run_pipeline
    report = run_pipeline("docs/example.pdf")
    print_report(report["metrics"])

CLI:
    python -m rag.pipeline docs/example.pdf
    python -m rag.pipeline docs/example.pdf --strategy both --compare
"""

import logging
import sys
import time
from pathlib import Path
from typing import List

from .pdf_parser import PDFParser
from .chunking import chunk_document
from .metrics import evaluate, print_report

log = logging.getLogger(__name__)


def run_pipeline(pdf_path: str, strategy: str = "split-merge",
                 min_tokens: int = 100, max_tokens: int = 1100,
                 engine: str = "pdfplumber") -> dict:
    """
    完整管道: PDF → Markdown → 分块 → 评估.

    Returns:
        {
            "source": pdf_path,
            "engine": "pdfplumber",
            "strategy": "split-merge",
            "text_length": chars,
            "chunks": [...],
            "num_chunks": N,
            "metrics": {...},
            "time": seconds,
        }
    """
    t0 = time.time()

    # 1. PDF 解析
    parser = PDFParser(engine)
    text = parser.parse(pdf_path)
    if not text.strip():
        raise ValueError(f"PDF 解析失败或文档为空: {pdf_path}")
    log.info("PDF parsed: %d chars", len(text))

    # 2. 分块
    chunks = chunk_document(text, strategy=strategy,
                            min_tokens=min_tokens, max_tokens=max_tokens)
    log.info("Chunked: %d chunks (strategy=%s)", len(chunks), strategy)

    # 3. 评估
    metrics = evaluate(chunks, text)

    elapsed = round(time.time() - t0, 2)
    log.info("Pipeline done in %.2fs, overall=%.4f", elapsed, metrics["overall"])

    return {
        "source": pdf_path,
        "engine": engine,
        "strategy": strategy,
        "text_length": len(text),
        "chunks": chunks,
        "num_chunks": len(chunks),
        "metrics": metrics,
        "time": elapsed,
    }


def run_benchmark(pdf_path: str, min_tokens: int = 100,
                  max_tokens: int = 1100) -> dict:
    """
    对比两种策略的评估结果.
    """
    results = {}
    for strategy in ["qa-regex", "split-merge"]:
        log.info("Benchmark: %s...", strategy)
        report = run_pipeline(pdf_path, strategy=strategy,
                              min_tokens=min_tokens, max_tokens=max_tokens)
        results[strategy] = report["metrics"]

    # 对比摘要
    print("\n" + "=" * 60)
    print("  Strategy Benchmark Comparison")
    print("=" * 60)
    header = f"  {'Metric':<35} {'qa-regex':>10} {'split-merge':>10}"
    print(header)
    print("  " + "-" * 55)

    metrics_keys = [
        ("co_ref_completeness", "1. 引用完整性"),
        ("context_coherence", "2. 上下文连贯性"),
        ("block_integrity", "3. 块完整性"),
        ("intra_chunk_consistency", "4. 块内一致性 ICC"),
        ("length_distribution", "5. 块长度分布"),
    ]

    for key, name in metrics_keys:
        qa = results["qa-regex"][key]["score"]
        sm = results["split-merge"][key]["score"]
        winner = "←" if qa > sm else ("→" if sm > qa else " ")
        print(f"  {name:<35} {qa:>10.4f} {sm:>10.4f}  {winner}")

    qa_ov = results["qa-regex"]["overall"]
    sm_ov = results["split-merge"]["overall"]
    winner = "qa-regex" if qa_ov > sm_ov else "split-merge"
    print("  " + "-" * 55)
    print(f"  {'综合得分':<35} {qa_ov:>10.4f} {sm_ov:>10.4f}")
    print(f"  最优策略: {winner}")
    print("=" * 60 + "\n")

    return results


# ==================================================================
# CLI
# ==================================================================

if __name__ == "__main__":
    import argparse

    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")

    ap = argparse.ArgumentParser(description="PDF Chunking Pipeline")
    ap.add_argument("pdf", help="PDF file path")
    ap.add_argument("--strategy", default="split-merge",
                    choices=["qa-regex", "split-merge", "both"])
    ap.add_argument("--engine", default="pdfplumber",
                    choices=["pdfplumber", "pymupdf", "auto"])
    ap.add_argument("--min-tokens", type=int, default=100)
    ap.add_argument("--max-tokens", type=int, default=1100)
    ap.add_argument("--compare", action="store_true",
                    help="Run benchmark comparing both strategies")
    args = ap.parse_args()

    if not Path(args.pdf).exists():
        print(f"File not found: {args.pdf}")
        sys.exit(1)

    if args.compare or args.strategy == "both":
        run_benchmark(args.pdf, min_tokens=args.min_tokens,
                      max_tokens=args.max_tokens)
    else:
        report = run_pipeline(
            args.pdf, strategy=args.strategy,
            min_tokens=args.min_tokens, max_tokens=args.max_tokens,
            engine=args.engine)
        print_report(report["metrics"])
        print(f"  Chunks: {report['num_chunks']} | Time: {report['time']}s | Engine: {report['engine']}")
