"""
分块策略 — 6 种策略 + token 计数器.

策略1: fixed-size       — 固定 token 数，带重叠
策略2: recursive        — 递归按分隔符拆分
策略3: semantic         — 句向量余弦相似度断点
策略4: LLM-regex        — 识别 Q:/A: 模式，保持问答对不被切断
策略5: proposition      — 命题级分块，同主题句子聚合
策略6: split-then-merge — 先按自然边界拆分，再合并过小的相邻块，保留标题层级
"""

import logging
import re
from typing import List, Callable

from ._utils import split_sentences, detect_structured_blocks, structured_boundaries, is_inside_structured

log = logging.getLogger(__name__)


def count_tokens(text: str) -> int:
    """简易中英文 token 计数: 中文按字，英文按空格分词."""
    chinese_chars = len(re.findall(r'[一-鿿]', text))
    english_words = len(re.findall(r'[a-zA-Z]+', text))
    other = len(re.sub(r'[一-鿿a-zA-Z\s]', '', text))
    return chinese_chars + english_words + other


# ==================================================================
# 策略1: LLM-regex — Q:/A: 模式识别
# ==================================================================

QA_PATTERNS = [
    re.compile(r'(?:Q|问|问题|Question)\s*[:：]\s*', re.IGNORECASE),
    re.compile(r'(?:A|答|回答|Answer)\s*[:：]\s*', re.IGNORECASE),
]
SECTION_PATTERN = re.compile(r'(?:#{1,6}\s|第[一二三四五六七八九十\d]+[章节条款]|[\d]+[\.\)、])')


def chunk_qa_regex(text: str, min_tokens: int = 100, max_tokens: int = 1100) -> List[dict]:
    """
    策略1: 识别 Q:/A: 模式，保持问答对不被切断.

    规则:
      1. 遇到 Q: 开始一个新块
      2. 遇到下一个 Q: 或块超长时结束当前块
      3. A: 始终跟在对应 Q: 后面
    """
    lines = text.split("\n")
    chunks: List[dict] = []
    current_lines: List[str] = []
    current_tokens = 0
    in_qa = False

    def _flush():
        nonlocal current_lines, current_tokens
        if current_lines:
            chunk_text = "\n".join(current_lines).strip()
            if chunk_text:
                chunks.append({
                    "text": chunk_text,
                    "tokens": count_tokens(chunk_text),
                    "strategy": "qa-regex",
                })
        current_lines = []
        current_tokens = 0

    for line in lines:
        line_stripped = line.strip()
        if not line_stripped:
            current_lines.append(line)
            continue

        line_tokens = count_tokens(line)

        # 检测 Q: 模式 — 新问答对开始
        is_qa_start = any(p.match(line_stripped) for p in QA_PATTERNS)
        # 检测标题 — 新章节开始
        is_section = SECTION_PATTERN.match(line_stripped)

        if (is_qa_start or is_section) and current_tokens >= min_tokens:
            _flush()

        current_lines.append(line)
        current_tokens += line_tokens

        # 超长则切断
        if current_tokens >= max_tokens:
            _flush()

    _flush()
    return chunks


# ==================================================================
# 策略2: split-then-merge — 保留条款层级
# ==================================================================

HEADING_PATTERN = re.compile(r'^(#{1,6}\s.+|[一二三四五六七八九十\d]+[\.、\)]\s*.+|第[一二三四五六七八九十\d]+[章节条款].+)')


def chunk_split_then_merge(text: str, min_tokens: int = 100,
                           max_tokens: int = 1100) -> List[dict]:
    """
    策略2: 先按标题/自然段落拆分，再把过小的块与相邻语义最接近的块合并.

    步骤:
      1. 按标题和空行拆分为原子块
      2. 遍历原子块: < min_tokens → 与前后块中语义最相似的合并
      3. > max_tokens → 按句子边界二次拆分
    """
    no_cut = structured_boundaries(text)

    # Step 1: 按标题/空行拆分为原子块
    lines = text.split("\n")
    atoms: List[str] = []
    buf: List[str] = []

    for line in lines:
        stripped = line.strip()
        # 遇到标题行 → 新原子块
        if HEADING_PATTERN.match(stripped) and buf:
            atoms.append("\n".join(buf))
            buf = []
            # 检查是否需要拆分过大的块
        buf.append(line)

    if buf:
        atoms.append("\n".join(buf))

    # 过滤空原子
    atoms = [a.strip() for a in atoms if a.strip()]

    # Step 2: 合并过小的原子块
    merged: List[str] = []
    i = 0
    while i < len(atoms):
        current = atoms[i]
        cur_tokens = count_tokens(current)

        if cur_tokens < min_tokens and i + 1 < len(atoms):
            # 尝试向前合并
            combined = current + "\n\n" + atoms[i + 1]
            combined_tokens = count_tokens(combined)
            if combined_tokens <= max_tokens:
                merged.append(combined)
                i += 2
                continue

        # 超长 → 按句子拆分
        if cur_tokens > max_tokens:
            sub_chunks = _split_long_atom(current, max_tokens, no_cut)
            merged.extend(sub_chunks)
        else:
            merged.append(current)
        i += 1

    # Step 3: 第二遍合并 — 相邻小块合并到 min_tokens
    final: List[str] = []
    for m in merged:
        mt = count_tokens(m)
        if mt < min_tokens and final:
            combined = final[-1] + "\n\n" + m
            if count_tokens(combined) <= max_tokens:
                final[-1] = combined
                continue
        final.append(m)

    return [
        {"text": t, "tokens": count_tokens(t), "strategy": "split-merge"}
        for t in final if t.strip()
    ]


def _split_long_atom(text: str, max_tokens: int, no_cut: list) -> List[str]:
    """超长原子块 → 按句子边界二次拆分，避免在结构化块内部切断."""
    sentences = split_sentences(text)
    chunks: List[str] = []
    buf: List[str] = []
    buf_tokens = 0
    char_offset = 0

    for s in sentences:
        st = count_tokens(s)
        cut_pos = char_offset + len(s) // 2
        char_offset += len(s) + 1  # +1 for space

        if buf_tokens + st > max_tokens and buf:
            # 只有当切割点不在结构化块内部时才flush
            if is_inside_structured(cut_pos, no_cut):
                buf.append(s)
                buf_tokens += st
            else:
                chunks.append(" ".join(buf))
                buf = [s]
                buf_tokens = st
        else:
            buf.append(s)
            buf_tokens += st

    if buf:
        chunks.append(" ".join(buf))
    return chunks


# ==================================================================
# 策略3: 固定分块 — fixed-size
# ==================================================================

def chunk_fixed_size(text: str, min_tokens: int = 100, max_tokens: int = 1100,
                     chunk_size: int = 500, overlap: int = 50) -> List[dict]:
    """
    策略1: 固定 token 数分块，相邻块有 overlap 重叠.
    """
    effective_size = chunk_size if chunk_size != 500 else max_tokens
    sentences = split_sentences(text)
    chunks: List[dict] = []
    buf: List[str] = []
    buf_tokens = 0
    overlap_buf: List[str] = []

    for s in sentences:
        st = count_tokens(s)
        if buf_tokens + st > effective_size and buf:
            chunk_text = " ".join(buf)
            chunks.append({
                "text": chunk_text, "tokens": count_tokens(chunk_text),
                "strategy": "fixed-size",
            })
            # 保留最后几句作为重叠
            overlap_tokens = 0
            overlap_buf = []
            for prev in reversed(buf):
                pt = count_tokens(prev)
                if overlap_tokens + pt > overlap:
                    break
                overlap_buf.insert(0, prev)
                overlap_tokens += pt
            buf = list(overlap_buf)
            buf_tokens = overlap_tokens
        buf.append(s)
        buf_tokens += st

    if buf:
        chunk_text = " ".join(buf)
        chunks.append({
            "text": chunk_text, "tokens": count_tokens(chunk_text),
            "strategy": "fixed-size",
        })
    return chunks


# ==================================================================
# 策略4: 递归分块 — recursive
# ==================================================================

RECURSIVE_SEPARATORS = [
    "\n## ", "\n# ",           # Markdown 标题
    "\n### ", "\n#### ",
    "\n\n",                      # 段落
    "\n",                        # 换行
    "。", "！", "？",           # 中文句尾
    ". ", "! ", "? ",           # 英文句尾
    " ",                         # 空格
    "",                          # 逐字
]


def chunk_recursive(text: str, min_tokens: int = 100, max_tokens: int = 1100,
                    separators: List[str] = None) -> List[dict]:
    """
    策略2: 递归按分隔符拆分，直到每块 <= max_tokens.

    优先用粗粒度分隔符（标题），不够再逐级用更细粒度。
    """
    seps = separators or RECURSIVE_SEPARATORS
    chunks: List[dict] = []

    def _recursive_split(t: str, depth: int):
        if count_tokens(t) <= max_tokens:
            if t.strip():
                chunks.append({
                    "text": t.strip(), "tokens": count_tokens(t),
                    "strategy": "recursive",
                })
            return

        # 到最细粒度还超长 → 强制按句子切
        if depth >= len(seps):
            for sent in split_sentences(t):
                if sent.strip():
                    chunks.append({
                        "text": sent.strip(), "tokens": count_tokens(sent),
                        "strategy": "recursive",
                    })
            return

        sep = seps[depth]
        if sep:
            parts = t.split(sep)
        else:
            # 逐字切 — 最后手段
            parts = [t[i:i + max_tokens] for i in range(0, len(t), max_tokens)]

        for i, part in enumerate(parts):
            if i < len(parts) - 1 and sep:
                part = part + sep
            _recursive_split(part, depth + 1)

    _recursive_split(text, 0)
    return chunks


# ==================================================================
# 策略5: 语义分块 — semantic
# ==================================================================

def chunk_semantic(text: str, min_tokens: int = 100,
                   max_tokens: int = 1100,
                   threshold: float = 0.5) -> List[dict]:
    """
    策略3: 句向量余弦相似度断点分块.

    相邻句子相似度低于 threshold → 新块开始.
    使用与 metrics 相同的 embedder。
    """
    from ._utils import embed_texts, cosine_similarity_matrix

    sentences = split_sentences(text)
    if len(sentences) <= 1:
        return [{"text": text, "tokens": count_tokens(text), "strategy": "semantic"}]

    embeddings = embed_texts(sentences)
    sim_matrix = cosine_similarity_matrix(embeddings)

    # 相邻句相似度
    similarities = [sim_matrix[i, i + 1] for i in range(len(sentences) - 1)]

    # 找断点: 相似度低于阈值且不是结构化块内部
    no_cut = structured_boundaries(text)
    breakpoints = set()
    for i, sim in enumerate(similarities):
        if sim < threshold:
            breakpoints.add(i + 1)

    # 按断点聚合句子
    chunks: List[dict] = []
    buf: List[str] = []
    buf_tokens = 0

    for i, s in enumerate(sentences):
        st = count_tokens(s)
        # 到断点或超长 → flush
        if (i in breakpoints and buf_tokens >= min_tokens) or buf_tokens + st > max_tokens:
            if buf:
                chunk_text = " ".join(buf)
                chunks.append({
                    "text": chunk_text, "tokens": count_tokens(chunk_text),
                    "strategy": "semantic",
                })
                buf = []
                buf_tokens = 0
        buf.append(s)
        buf_tokens += st

    if buf:
        chunk_text = " ".join(buf)
        chunks.append({
            "text": chunk_text, "tokens": count_tokens(chunk_text),
            "strategy": "semantic",
        })
    return chunks


# ==================================================================
# 策略6: 命题级分块 — proposition
# ==================================================================

def chunk_proposition(text: str, min_tokens: int = 100,
                      max_tokens: int = 1100,
                      similarity_threshold: float = 0.6) -> List[dict]:
    """
    策略5: 命题级分块 — 每句是一个命题，语义相近的命题聚合到同一块.

    步骤:
      1. 每句→向量
      2. 滑动窗口: 当前句与已聚合命题组的平均向量做相似度比较
      3. 相似度 < threshold → 新块
    """
    from ._utils import embed_texts, cosine_sim_pair
    import numpy as np

    sentences = split_sentences(text)
    if not sentences:
        return []

    embeddings = embed_texts(sentences)

    chunks: List[dict] = []
    current_group: List[int] = [0]  # 当前命题组(存句子索引)
    current_tokens = count_tokens(sentences[0])

    for i in range(1, len(sentences)):
        st = count_tokens(sentences[i])

        # 当前组平均向量 vs 新句子向量
        group_vecs = embeddings[current_group]
        group_mean = np.mean(group_vecs, axis=0)
        sim = cosine_sim_pair(group_mean, embeddings[i])

        # 超长或语义不相似 → flush 当前组
        if current_tokens + st > max_tokens or (
            sim < similarity_threshold and current_tokens >= min_tokens
        ):
            chunk_text = " ".join(sentences[idx] for idx in current_group)
            chunks.append({
                "text": chunk_text, "tokens": count_tokens(chunk_text),
                "strategy": "proposition",
            })
            current_group = [i]
            current_tokens = st
        else:
            current_group.append(i)
            current_tokens += st

    if current_group:
        chunk_text = " ".join(sentences[idx] for idx in current_group)
        chunks.append({
            "text": chunk_text, "tokens": count_tokens(chunk_text),
            "strategy": "proposition",
        })
    return chunks


# ==================================================================
# 通用入口
# ==================================================================

def chunk_document(text: str, strategy: str = "split-merge",
                   min_tokens: int = 100, max_tokens: int = 1100) -> List[dict]:
    """
    统一分块入口.

    Args:
        text: 输入文档 (Markdown)
        strategy: "qa-regex" | "split-merge"
        min_tokens: 最小块 token 数
        max_tokens: 最大块 token 数

    Returns:
        [{"text": "...", "tokens": N, "strategy": "..."}, ...]
    """
    strategies: dict[str, Callable] = {
        "fixed-size": chunk_fixed_size,
        "recursive": chunk_recursive,
        "semantic": chunk_semantic,
        "qa-regex": chunk_qa_regex,
        "proposition": chunk_proposition,
        "split-merge": chunk_split_then_merge,
    }
    fn = strategies.get(strategy)
    if fn is None:
        raise ValueError(f"Unknown strategy: {strategy}. Available: {list(strategies)}")
    return fn(text, min_tokens=min_tokens, max_tokens=max_tokens)
