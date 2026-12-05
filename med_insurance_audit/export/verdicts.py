"""结论明细 CSV 写出。

CSV 用 UTF-8 BOM 落盘 —— 审核员在 Excel 里双击直接打开不乱码，是院内
最常见的打开方式。金额右对齐由 Excel 自行处理，这里只保证数值原样输出。
"""

from __future__ import annotations

import csv
from pathlib import Path
from typing import Iterable, Optional

from ..engine.findings import Finding

VERDICT_COLUMNS = [
    "清单号",
    "收费序号",
    "费用类别码",
    "费用类别名称",
    "金额",
    "规则id",
    "结论等级",
    "条款锚点",
    "条款原文",
    "依据文件",
    "结论说明",
    "原始行号",
    "原始文件",
]


def _row(finding: Finding) -> list[str]:
    return [
        finding.list_no,
        finding.charge_seq,
        finding.fee_category_code or "",
        finding.fee_category_name or "",
        finding.amount or "",
        finding.rule_id,
        finding.verdict,
        finding.basis_anchor,
        finding.basis_quote,
        finding.basis_file,
        finding.summary,
        str(finding.source_row),
        finding.source_file,
    ]


def write_verdicts_csv(findings: Iterable[Finding], path: Path) -> int:
    """写出结论明细 CSV，返回写出的行数。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    rows = list(findings)
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(VERDICT_COLUMNS)
        for finding in rows:
            writer.writerow(_row(finding))
    return len(rows)
