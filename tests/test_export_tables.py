"""CSV 表测试：字段齐全、行数与结论集一致、复核表默认空、Excel 可读编码。"""

from __future__ import annotations

import csv
from pathlib import Path

from med_insurance_audit.engine.findings import Finding
from med_insurance_audit.export.tables import (
    REVIEW_COLUMNS, VERDICT_COLUMNS, write_review_table, write_verdict_table,
)


def _findings(n):
    return [
        Finding(
            rule_id="R1", verdict="明确违规", basis_clause="§4.6", basis_quote="原文",
            basis_file="domain/rules/医保违规负面清单.md",
            list_no=f"<EX-L-{i}>", charge_seq="1", charge_key=f"<EX-L-{i}>|1|0301",
        )
        for i in range(n)
    ]


def test_verdict_table_fields_and_rows(tmp_path):
    path = write_verdict_table(_findings(3), tmp_path / "结论明细.csv")
    raw = path.read_bytes()
    assert raw.startswith(b"\xef\xbb\xbf"), "须写 UTF-8 BOM"
    with path.open(encoding="utf-8-sig") as fh:
        rows = list(csv.reader(fh))
    assert rows[0] == VERDICT_COLUMNS
    assert len(rows) - 1 == 3


def test_review_table_default_empty(tmp_path):
    path = write_review_table(_findings(2), tmp_path / "复核表.csv")
    with path.open(encoding="utf-8-sig") as fh:
        rows = list(csv.reader(fh))
    assert rows[0] == REVIEW_COLUMNS
    assert len(rows) - 1 == 2
    for row in rows[1:]:
        assert row[3] == "" and row[4] == ""  # 审核结论与驳回原因留空
