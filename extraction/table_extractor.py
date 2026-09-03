"""
Table handling helpers.

Native table extraction itself happens in document_processor.py (CSV
native parsing, DOCX native tables). This module provides shared
formatting/export helpers and a deliberately honest PDF table attempt:
PDF tables are extracted only when text lines look tabular (consistent
column separators); otherwise DocuSense reports that no table could be
reliably extracted rather than pretending (spec section 55).
"""
from __future__ import annotations

import csv
import io
import re


def try_extract_pdf_like_tables(full_text: str) -> list[dict]:
    """Very conservative heuristic: looks for blocks of lines that share the
    same number of whitespace-separated columns (>=2) across >=3 consecutive
    lines. This intentionally under-triggers rather than fabricating a table
    from prose."""
    if not full_text:
        return []

    lines = full_text.split("\n")
    tables: list[dict] = []
    block: list[list[str]] = []
    table_num = 0

    def flush():
        nonlocal block, table_num
        if len(block) >= 3:
            table_num += 1
            headers = block[0]
            body = block[1:]
            tables.append({
                "table_number": table_num,
                "rows": len(body),
                "columns": len(headers),
                "headers": headers,
                "data": body,
                "method": "heuristic-column-alignment",
            })
        block = []

    col_count = None
    for line in lines:
        # split on 2+ spaces or tab as a column boundary heuristic
        cells = [c.strip() for c in re.split(r"\s{2,}|\t", line.strip()) if c.strip()]
        if len(cells) >= 2:
            if col_count is None or len(cells) == col_count:
                col_count = len(cells)
                block.append(cells)
                continue
        flush()
        col_count = None
    flush()

    return tables[:10]


def table_to_csv_string(headers: list[str], data: list[list[str]]) -> str:
    buf = io.StringIO()
    writer = csv.writer(buf)
    if headers:
        writer.writerow(headers)
    for row in data:
        writer.writerow(row)
    return buf.getvalue()
