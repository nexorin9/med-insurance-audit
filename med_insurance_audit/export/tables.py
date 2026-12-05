"""交付面 · 结论明细 CSV + 离线复核表 CSV（id40）。

结论明细.csv：逐条结论与依据锚点；复核表.csv：待确认行四列
（审核结论 / 驳回原因 / 审核人 / 审核日期），审核结论留空表示未审。
两者都写 UTF-8 BOM —— Excel 双击直接打开不乱码。
"""

from __future__ import annotations

import csv
from pathlib import Path
from typing import Iterable

from ..engine.findings import Finding

VERDICT_COLUMNS = [
    "结论id", "清单号", "收费序号", "费用类别码", "金额", "规则id",
    "结论等级", "条款锚点", "原文摘录", "原始行号", "是否需人工复核",
]

REVIEW_COLUMNS = [
    "结论id", "结论等级", "依据摘要", "审核结论", "驳回原因", "审核人", "审核日期",
]


def verdict_id(finding: Finding) -> str:
    return f"{finding.list_no}|{finding.charge_seq}|{finding.rule_id}"


def write_verdict_table(findings: Iterable[Finding], path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    rows = list(findings)
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(VERDICT_COLUMNS)
        for f in rows:
            writer.writerow([
                verdict_id(f), f.list_no, f.charge_seq, f.fee_category_code or "",
                f.amount or "", f.rule_id, f.verdict, f.basis_anchor,
                f.basis_quote, str(f.source_row), "是" if f.need_human_review else "否",
            ])
    return path


def write_review_table(findings: Iterable[Finding], path: Path) -> Path:
    """复核表默认审核结论为空（未审）。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    rows = list(findings)
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(REVIEW_COLUMNS)
        for f in rows:
            writer.writerow([
                verdict_id(f), f.verdict, f.basis_anchor,
                "", "", "", "",  # 未审：审核结论/原因/人/日期留空
            ])
    return path
