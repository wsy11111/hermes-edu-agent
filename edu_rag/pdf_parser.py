"""
PDF 解析器 — pdfplumber + PyMuPDF 双引擎.

默认: pdfplumber (表格/中文优)
高速: pymupdf (电子PDF 100-1000x 加速)
"""

import logging
import re
from pathlib import Path
from typing import List

log = logging.getLogger(__name__)


class PDFParser:
    """双引擎 PDF → Markdown 解析."""

    def __init__(self, engine: str = "pdfplumber"):
        self.engine = engine  # "pdfplumber" | "pymupdf" | "auto"

    def parse(self, pdf_path: str) -> str:
        """解析 PDF 文件，返回 Markdown 文本."""
        path = Path(pdf_path)
        if not path.exists():
            raise FileNotFoundError(f"PDF not found: {pdf_path}")

        if self.engine == "auto":
            return self._parse_pymupdf(pdf_path) or self._parse_pdfplumber(pdf_path)
        elif self.engine == "pymupdf":
            return self._parse_pymupdf(pdf_path) or self._parse_pdfplumber(pdf_path)
        else:
            return self._parse_pdfplumber(pdf_path)

    def _parse_pdfplumber(self, pdf_path: str) -> str:
        """pdfplumber — 表格 + CJK 最佳."""
        try:
            import pdfplumber
        except ImportError:
            log.warning("pdfplumber not installed. Run: pip install pdfplumber")
            return ""

        md_parts: List[str] = []
        with pdfplumber.open(pdf_path) as pdf:
            for i, page in enumerate(pdf.pages):
                # 提取表格 → Markdown table
                tables = page.extract_tables()
                table_texts = set()
                if tables:
                    for table in tables:
                        if table and any(any(cell for cell in row) for row in table):
                            md = self._table_to_markdown(table)
                            table_texts.add(md)

                # 提取文本
                text = page.extract_text()
                if text:
                    # 把表格文本从正文中移除（避免重复），再在页尾追加 Markdown 表格
                    for tt in table_texts:
                        # 移除表格在文本中的纯文本表示
                        lines = tt.split("\n")
                        for line in lines:
                            if len(line) > 10:
                                text = text.replace(line, "")
                    text = text.strip()
                    if text:
                        md_parts.append(text)
                    for tt in sorted(table_texts):
                        md_parts.append("")
                        md_parts.append(tt)
                elif table_texts:
                    for tt in sorted(table_texts):
                        md_parts.append(tt)
        return "\n\n".join(md_parts)

    def _parse_pymupdf(self, pdf_path: str) -> str:
        """PyMuPDF4LLM — 高速 Markdown 导出."""
        try:
            import pymupdf4llm
        except ImportError:
            log.warning("pymupdf4llm not installed. Run: pip install pymupdf4llm")
            return ""
        try:
            return pymupdf4llm.to_markdown(pdf_path)
        except Exception as e:
            log.warning("PyMuPDF parse failed: %s", e)
            return ""

    def _table_to_markdown(self, table: list) -> str:
        """二维列表 → Markdown 表格."""
        if not table or not table[0]:
            return ""
        # 过滤全空行
        rows = [row for row in table if row and any(c for c in row if c)]
        if not rows:
            return ""

        n_cols = max(len(row) for row in rows)
        # 补齐
        padded = [list(row) + [""] * (n_cols - len(row)) for row in rows]
        # 清理单元格内换行
        cleaned = [[(cell or "").replace("\n", " ") for cell in row] for row in padded]

        lines = []
        lines.append("| " + " | ".join(cleaned[0]) + " |")
        lines.append("| " + " | ".join(["---"] * n_cols) + " |")
        for row in cleaned[1:]:
            lines.append("| " + " | ".join(row) + " |")
        return "\n".join(lines)

    def parse_pages(self, pdf_path: str) -> List[str]:
        """逐页解析，返回每页的 Markdown 文本列表."""
        import pdfplumber
        pages = []
        with pdfplumber.open(pdf_path) as pdf:
            for page in pdf.pages:
                text = page.extract_text()
                pages.append(text or "")
        return pages


def pdf_to_markdown(pdf_path: str, engine: str = "pdfplumber") -> str:
    """便捷函数: PDF → Markdown."""
    parser = PDFParser(engine)
    return parser.parse(pdf_path)
