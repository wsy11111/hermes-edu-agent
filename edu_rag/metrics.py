"""
分块评估指标 — 5 个维度.

基于共享 _utils.py: split_sentences, embed_texts, cosine_similarity_matrix, detect_structured_blocks.
"""

import logging
import re
from collections import defaultdict
from typing import List

import numpy as np

from ._utils import split_sentences, embed_texts, cosine_similarity_matrix

log = logging.getLogger(__name__)

GOLDEN_MIN = 100
GOLDEN_MAX = 1100


# ==================================================================
# 指标1: 引用完整性 — Co-reference Chain Completeness
# ==================================================================

# 中文共指模式:
#   全称 → 简称/代词 → 继续指代
#   "出差申请" → "申请" → "它" → "该申请"
CO_REF_PATTERNS = [
    # 全称 + 指示词回指
    (re.compile(r'(.{2,8}(?:申请|报告|方案|系统|模块|函数|变量|列表|循环|条件|项目))'), "full"),
    # 简称回指 "该申请" "此报告"
    (re.compile(r'[该此其](.{1,6}(?:申请|报告|方案|系统|模块))'), "demonstrative"),
    # 代词回指 "它" "其"
    (re.compile(r'(它|其|之)'), "pronoun"),
    # 省略回指 — 零形回指（很难自动检测，简化处理）
]


def _detect_co_ref_chains(text: str) -> List[List[tuple]]:
    """
    Maverick 风格 span-pair 共指链检测（简化实现）。

    不使用神经网络，用规则检测:
      "实体A" → "简称" → "代词" → "指示词指代"

    返回多条共指链，每条链 = [(start_char, end_char, mention_text), ...]
    """
    chains: List[List[tuple]] = []
    # 找所有名词短语（中文: 连续的汉字2-8字）
    full_mentions = list(re.finditer(r'[一-鿿]{2,8}(?:申请|报告|方案|系统|模块|函数|变量|列表|循环|条件|项目|代码|程序)', text))
    pronoun_mentions = list(re.finditer(r'[该此其][一-鿿]{0,4}', text))
    it_mentions = list(re.finditer(r'(它|其|之)', text))

    # 简化: 每个全称创建一个链，收集后续的简称/代词
    seen_ranges = set()
    for fm in full_mentions:
        fstart, fend = fm.span()
        chain = [(fstart, fend, fm.group())]
        full_text = fm.group()

        # 找后续的指代
        for pm in pronoun_mentions:
            pstart, pend = pm.span()
            if pstart > fend and (pstart, pend) not in seen_ranges:
                ptext = pm.group()
                # 简单检查: 指代词的核心名词是否是全称的子串
                core = re.sub(r'^[该此其]', '', ptext)
                if core and (core in full_text or full_text in core):
                    chain.append((pstart, pend, ptext))
                    seen_ranges.add((pstart, pend))

        # 找"它"指代
        for im in it_mentions:
            istart, iend = im.span()
            if istart > fend and (istart, iend) not in seen_ranges:
                chain.append((istart, iend, im.group()))
                seen_ranges.add((istart, iend))
                break  # 每次全称最多跟一个"它"

        if len(chain) >= 3:  # 至少3个节点才算有效共指链
            chains.append(chain)

    return chains


def metric_co_ref_completeness(chunks: List[dict], original_text: str) -> dict:
    """
    指标1: 引用完整性 — "完整链比例".

    对每条共指链，检查其所有节点是否在同一个 chunk 内。
    完整链比例 = 完整链数 / 总链数
    """
    chains = _detect_co_ref_chains(original_text)
    if not chains:
        return {"score": 1.0, "complete": 0, "total": 0, "detail": "无共指链"}

    # 计算每个 chunk 覆盖的字符范围
    chunk_ranges: List[tuple] = []
    pos = 0
    for c in chunks:
        ctext = c["text"]
        start = pos
        # 在原文中找这个 chunk 的位置
        idx = original_text.find(ctext, pos)
        if idx >= 0:
            start = idx
            end = idx + len(ctext)
            pos = end
        else:
            end = start + len(ctext)
        chunk_ranges.append((start, end))

    complete = 0
    for chain in chains:
        # 检查这条链的所有节点是否在同一个 chunk 内
        chain_starts = [node[0] for node in chain]
        chain_ends = [node[1] for node in chain]
        chain_min = min(chain_starts)
        chain_max = max(chain_ends)

        # 找包含所有节点的 chunk
        in_one_chunk = any(
            cstart <= chain_min and chain_max <= cend
            for cstart, cend in chunk_ranges
        )
        if in_one_chunk:
            complete += 1

    return {
        "score": round(complete / len(chains), 4) if chains else 1.0,
        "complete": complete,
        "total": len(chains),
        "detail": f"{complete}/{len(chains)} 共指链完整保留",
    }


# ==================================================================
# 指标2: 上下文连贯性 — Context Coherence
# ==================================================================

def metric_context_coherence(chunks: List[dict]) -> dict:
    """
    指标2: 文档上下文连贯性.

    每个 chunk 与前后邻居的语义相似度的平均值。
    """
    n = len(chunks)
    if n <= 2:
        return {"score": 1.0, "detail": "块太少，无法评估"}

    texts = [c["text"] for c in chunks]
    embeddings = embed_texts(texts)
    sim_matrix = cosine_similarity_matrix(embeddings)

    similarities: List[float] = []
    for i in range(1, n - 1):
        similarities.append((sim_matrix[i, i - 1] + sim_matrix[i, i + 1]) / 2)

    avg_sim = float(np.mean(similarities)) if similarities else 0.0
    return {
        "score": round(avg_sim, 4),
        "detail": f"平均邻居相似度: {avg_sim:.3f}",
        "per_chunk": [round(s, 4) for s in similarities],
    }


# ==================================================================
# 指标3: 块完整性 — Block Integrity
# ==================================================================

STRUCTURED_PATTERNS = {
    "table": re.compile(r'(\|.+\|\s*\n)+'),
    "code": re.compile(r'```[\s\S]*?```'),
    "numbered_list": re.compile(r'((?:\d+[\.\)]\s+.+\n)+)'),
    "bullet_list": re.compile(r'((?:[-*]\s+.+\n)+)'),
}


def metric_block_integrity(chunks: List[dict], original_text: str) -> dict:
    """
    指标3: 块完整性 — 结构化单元是否被拦腰切断.

    检查列表、表格、代码块是否跨 chunk 边界。
    完整单元数 ÷ 总单元数。
    """
    # 找到所有结构化单元
    all_blocks = []
    for block_type, pattern in STRUCTURED_PATTERNS.items():
        for m in pattern.finditer(original_text):
            all_blocks.append({
                "type": block_type,
                "start": m.start(),
                "end": m.end(),
            })

    if not all_blocks:
        return {"score": 1.0, "detail": "无结构化单元"}

    # 找每个 chunk 的原文位置范围
    chunk_ranges = []
    pos = 0
    for c in chunks:
        ctext = c["text"]
        idx = original_text.find(ctext, pos)
        if idx >= 0:
            chunk_ranges.append((idx, idx + len(ctext)))
            pos = idx + len(ctext)
        else:
            chunk_ranges.append((pos, pos + len(ctext)))

    # 检查每个结构化单元是否完整在一个 chunk 内
    intact = 0
    broken_details = []
    for block in all_blocks:
        b_start, b_end = block["start"], block["end"]
        containing = [
            i for i, (cs, ce) in enumerate(chunk_ranges)
            if cs <= b_start and b_end <= ce
        ]
        if len(containing) == 1:
            intact += 1
        else:
            broken_details.append(f"  {block['type']} [{b_start}:{b_end}] 被切到 {len(containing)+1} 个块")

    return {
        "score": round(intact / len(all_blocks), 4),
        "intact": intact,
        "total": len(all_blocks),
        "detail": f"{intact}/{len(all_blocks)} 结构化单元完整保留",
        "broken": broken_details[:5],
    }


# ==================================================================
# 指标4: 块内一致性 — Intra-Chunk Consistency (ICC)
# ==================================================================

def metric_intra_chunk_consistency(chunks: List[dict]) -> dict:
    """
    指标4: 块内一致性 ICC.

    1. 分句 → 句向量
    2. 计算块内平均向量
    3. 每句话与平均向量的余弦相似度 → 取平均
    4. ICC = 所有 chunk 一致性分数的平均值
    """
    chunk_scores: List[float] = []

    for c in chunks:
        sentences = _split_sentences(c["text"])
        if len(sentences) <= 1:
            chunk_scores.append(1.0)
            continue

        sent_embeddings = embed_texts(sentences)
        mean_vec = np.mean(sent_embeddings, axis=0)
        mean_norm = np.linalg.norm(mean_vec) + 1e-8
        sent_norms = np.linalg.norm(sent_embeddings, axis=1) + 1e-8
        sims = (sent_embeddings @ mean_vec) / (sent_norms * mean_norm)
        chunk_scores.append(float(np.mean(sims)))

    icc = float(np.mean(chunk_scores)) if chunk_scores else 0.0
    return {
        "score": round(icc, 4),
        "detail": f"ICC: {icc:.3f}",
        "per_chunk": [round(s, 4) for s in chunk_scores],
    }


# ==================================================================
# 指标5: 块长度分布 — Length Distribution
# ==================================================================

def metric_length_distribution(chunks: List[dict]) -> dict:
    """
    指标5: 块长度分布 — 落在黄金区间 [100, 1100] 的比例.
    """
    n = len(chunks)
    if n == 0:
        return {"score": 0.0, "detail": "无块"}

    tokens = [c.get("tokens", 0) for c in chunks]
    in_range = sum(1 for t in tokens if GOLDEN_MIN <= t <= GOLDEN_MAX)
    too_short = sum(1 for t in tokens if t < GOLDEN_MIN)
    too_long = sum(1 for t in tokens if t > GOLDEN_MAX)

    return {
        "score": round(in_range / n, 4),
        "in_range": in_range,
        "total": n,
        "too_short": too_short,
        "too_long": too_long,
        "min_len": min(tokens) if tokens else 0,
        "max_len": max(tokens) if tokens else 0,
        "detail": f"{in_range}/{n} 块在 [{GOLDEN_MIN}, {GOLDEN_MAX}] 区间",
    }


# ==================================================================
# 综合评估
# ==================================================================

def evaluate(chunks: List[dict], original_text: str) -> dict:
    """
    运行全部 5 个评估指标，返回综合报告.
    """
    results = {
        "co_ref_completeness": metric_co_ref_completeness(chunks, original_text),
        "context_coherence": metric_context_coherence(chunks),
        "block_integrity": metric_block_integrity(chunks, original_text),
        "intra_chunk_consistency": metric_intra_chunk_consistency(chunks),
        "length_distribution": metric_length_distribution(chunks),
    }

    # 加权总分
    weights = {
        "co_ref_completeness": 0.25,
        "context_coherence": 0.15,
        "block_integrity": 0.25,
        "intra_chunk_consistency": 0.10,
        "length_distribution": 0.25,
    }
    weighted = sum(results[k]["score"] * w for k, w in weights.items())
    results["overall"] = round(weighted, 4)

    return results


def print_report(results: dict):
    """打印格式化的评估报告."""
    print("\n" + "=" * 60)
    print("  Chunking Quality Report")
    print("=" * 60)
    for key, res in results.items():
        if key == "overall":
            continue
        name = {
            "co_ref_completeness": "1. 引用完整性 (Co-ref Chain)",
            "context_coherence": "2. 上下文连贯性 (Context Coherence)",
            "block_integrity": "3. 块完整性 (Block Integrity)",
            "intra_chunk_consistency": "4. 块内一致性 (ICC)",
            "length_distribution": "5. 块长度分布 (Length Dist)",
        }.get(key, key)
        print(f"  {name}: {res['score']:.4f}  — {res.get('detail', '')}")
    print(f"  {'─' * 50}")
    print(f"  综合得分: {results['overall']:.4f}")
    print("=" * 60 + "\n")
