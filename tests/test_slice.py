"""端到端竖切测试：真实形态输入 → 第一条带条款锚点的判定 → 落盘产物。

这一条守住本轮主干：读得进院内导出的原始形态，判得出带依据的结论，
并且结论能点回原始行。任何一环坏了，后面的规则集与判定内核都无从谈起。
"""

from __future__ import annotations

import csv
from pathlib import Path

import pytest

from med_insurance_audit.adapters.file_drop import (
    discover_inbox,
    read_charge_lines,
    read_settlement_list,
)
from med_insurance_audit.config import Settings
from med_insurance_audit.engine.findings import VERDICT_VIOLATION
from med_insurance_audit.runner import run_period

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SAMPLES = PROJECT_ROOT / "tests" / "samples"
RULESET = PROJECT_ROOT / "rulesets" / "nhsa-2026Q3"


@pytest.fixture()
def run_result(tmp_path):
    """跑一次竖切，返回运行结果与产物路径。"""
    settings = Settings(
        period="示例月",
        inbox_dir=SAMPLES,
        ruleset_dir=RULESET,
        out_dir=tmp_path / "out",
    )
    result = run_period(settings)
    return result, tmp_path / "out" / "示例月" / "verdicts.csv"


def test_verdicts_csv_is_written_with_at_least_one_row(run_result):
    """产物存在且至少 1 行结论。"""
    result, output_path = run_result
    assert output_path.is_file(), "结论明细 CSV 未生成"
    with output_path.open(encoding="utf-8-sig", newline="") as handle:
        rows = list(csv.DictReader(handle))
    assert len(rows) >= 1, "结论明细为空，竖切未跑通"
    assert result.findings


def test_every_finding_carries_basis_anchor(run_result):
    """每条结论都必须带条款锚点与原文摘录。"""
    result, _ = run_result
    for finding in result.findings:
        assert finding.basis_clause.strip(), "结论缺少条款号"
        assert finding.basis_quote.strip(), "结论缺少条款原文"
        assert finding.basis_file.strip(), "结论缺少依据文件"
        assert finding.has_basis()


def test_source_row_points_back_to_original_line(run_result):
    """结论的原始行号能点回样例原始行的同一条费用。"""
    result, output_path = run_result
    with output_path.open(encoding="utf-8-sig", newline="") as handle:
        rows = list(csv.DictReader(handle))

    source_lines = Path(SAMPLES / "费用明细-示例月.csv").read_text(
        encoding="gb18030"
    ).splitlines()

    for finding, row in zip(result.findings, rows):
        assert int(row["原始行号"]) == finding.source_row
        original = source_lines[finding.source_row - 1]
        assert finding.list_no in original, "原始行号指不到同一条费用"
        assert finding.charge_seq in original, "原始行号指不到同一条费用"
        assert row["条款锚点"], "导出的行没有条款锚点"


def test_charge_date_outside_stay_is_flagged(run_result):
    """住院期间外的费用被判明确违规，越界天数写进结论。"""
    result, _ = run_result
    violating = [item for item in result.findings if item.verdict == VERDICT_VIOLATION]
    assert violating, "费用日期越界的费用行没有被判出"
    finding = violating[0]
    assert finding.rule_id == "NEG-4.6-CHARGE-DATE"
    assert finding.evidence_fields["越界天数"] == "5"
    assert finding.evidence_fields["费用发生日期"] == "2026-03-15"
    assert "§4.6" in finding.basis_anchor


def test_in_stay_charges_are_not_flagged(run_result):
    """住院期间内的费用不出结论（避免误伤院内正常费用）。"""
    result, _ = run_result
    flagged_rows = {item.source_row for item in result.findings}
    assert 2 not in flagged_rows, "住院期间内的费用被误判"
    assert 4 not in flagged_rows, "住院期间内的费用被误判"


def test_settlement_list_merged_cells_are_backfilled():
    """清单号跨诊断序号合并时按左上角值回填。"""
    lists, issues = read_settlement_list(SAMPLES / "结算清单-示例月.xlsx")
    assert len(lists) == 3, "合并单元格回填后清单条数不对"
    assert [item.list_no for item in lists].count("<EXAMPLE-LIST-2026-03-001>") == 2
    assert not issues


def test_charge_detail_gb18030_rare_characters_survive():
    """GB18030 生僻字读回来不乱码、不丢字。"""
    lines, issues = read_charge_lines(SAMPLES / "费用明细-示例月.csv")
    names = [item.fee_category_name for item in lines]
    assert any(name and "𠮷" in name for name in names), "生僻字丢失"
    assert any(name and "鿫" in name for name in names), "生僻字丢失"


def test_dirty_rows_are_reported_not_silently_dropped():
    """脏行进问题清单，不静默丢弃。"""
    lines, issues = read_charge_lines(SAMPLES / "费用明细-示例月.csv")
    assert len(lines) == 7, "可用费用行数不对"
    assert issues, "脏行没有被记成问题"
    assert issues[0].source_row == 9, "问题行行号不对"
    assert "清单号" in issues[0].reason


def test_inbox_discovery_finds_all_three_inputs():
    """投递目录按文件名识别三类输入。"""
    inbox = discover_inbox(SAMPLES)
    assert inbox.settlement_path is not None
    assert inbox.charge_path is not None
    assert inbox.catalog_path is not None
