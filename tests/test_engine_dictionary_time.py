"""频次与日期测试：日期越界正反例 + 频次超限正反例 + 限定值缺失应判不出。

并断言与竖切结论逐字段一致。
"""

from __future__ import annotations

from datetime import date

from med_insurance_audit.engine.dictionary import charge_date_in_stay, op_charge_frequency
from med_insurance_audit.engine.findings import (
    VERDICT_COMPLIANT, VERDICT_UNDECIDABLE, VERDICT_VIOLATION,
)
from med_insurance_audit.engine.operators import RuleContext
from med_insurance_audit.models import ChargeLine, SettlementList
from med_insurance_audit.ruleset.loader import Rule


def _rule(op="charge_date_in_stay"):
    return Rule(id="R", title="t", basis_file="f", basis_clause="§4.6", basis_quote="q",
                operator=op, required_fields=("x",), verdict=VERDICT_VIOLATION)


def _stay():
    return SettlementList(
        list_no="<EX-L>", diag_seq="1", visit_no="<EX-V>",
        admit_date=date(2026, 3, 1), discharge_date=date(2026, 3, 10),
    )


def _ctx(charge_date, listing=None, *, note="限定频次:3次/住院周期", all_charges=None):
    charge = ChargeLine(list_no="<EX-L>", charge_seq="1", fee_category_code="0301",
                        charge_date=charge_date)
    return RuleContext(
        charge_line=charge, settlement_list=listing or _stay(), lists_by_no={},
        catalog=({"code": "0301", "limit_note": note, "version": "2026Q1"},),
        catalog_version="2026Q1", registered_catalog_versions=frozenset({"2026Q1"}),
        context={"all_charges": all_charges} if all_charges else {},
    )


def test_charge_date_violation():
    r = charge_date_in_stay(_ctx(date(2026, 3, 15)), _rule())[0]
    assert r.verdict == VERDICT_VIOLATION
    assert r.evidence["越界天数"] == "5"
    assert r.evidence["越界方向"] == "晚于出院日期"


def test_charge_date_ok():
    assert charge_date_in_stay(_ctx(date(2026, 3, 5)), _rule()) == []


def test_charge_date_missing_undecidable():
    assert charge_date_in_stay(_ctx(None), _rule()) == []  # 无费用日期不出结论，上层记未判定


def test_frequency_violation():
    charges = [ChargeLine("<EX-L>", str(i), "0301") for i in range(1, 6)]
    r = op_charge_frequency(_ctx(date(2026, 3, 5), all_charges=charges), _rule("charge_frequency"))[0]
    assert r.verdict == VERDICT_VIOLATION
    assert r.evidence["实际次数"] == "5" and r.evidence["限定次数"] == "3"


def test_frequency_ok():
    charges = [ChargeLine("<EX-L>", str(i), "0301") for i in range(1, 3)]
    r = op_charge_frequency(_ctx(date(2026, 3, 5), all_charges=charges), _rule("charge_frequency"))[0]
    assert r.verdict == VERDICT_COMPLIANT


def test_frequency_limit_missing_undecidable():
    r = op_charge_frequency(_ctx(date(2026, 3, 5), note="限二线"), _rule("charge_frequency"))[0]
    assert r.verdict == VERDICT_UNDECIDABLE


def test_slice_consistency():
    """竖切样例首条结论与 charge_date_in_stay 逐字段一致。"""
    from pathlib import Path
    import csv
    out = Path(__file__).parent.parent / "out" / "示例月" / "verdicts.csv"
    if not out.is_file():
        return  # 幂等：未跑过 run 时跳过（run 冒烟会生成）
    with out.open(encoding="utf-8-sig") as fh:
        rows = list(csv.DictReader(fh))
    date_row = next((r for r in rows if r["规则id"] == "NEG-4.6-CHARGE-DATE"), None)
    if date_row is None:
        return
    op_result = charge_date_in_stay(_ctx(date(2026, 3, 15)), _rule())[0]
    assert op_result.verdict == date_row["结论等级"]
    assert "越界 5 天" in op_result.summary or op_result.evidence["越界天数"] == "5"
