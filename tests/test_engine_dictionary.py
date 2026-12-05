"""字典层目录限定测试：四类规则正反例各一 + 三类应判不出 + 负例不误判。"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from med_insurance_audit.engine.dictionary import op_catalog_limit
from med_insurance_audit.engine.findings import (
    VERDICT_COMPLIANT, VERDICT_UNDECIDABLE, VERDICT_VIOLATION,
)
from med_insurance_audit.engine.operators import RuleContext
from med_insurance_audit.models import ChargeLine, SettlementList
from med_insurance_audit.ruleset.loader import Rule


def _ctx(note, *, level="三级", age=45, gender="男", version="2026Q1", registered=None, indication=None):
    listing = SettlementList(
        list_no="<EX-L>", diag_seq="1", visit_no="<EX-V>",
        admit_date=date(2026, 3, 1), discharge_date=date(2026, 3, 10),
        hospital_level=level, patient_age=age, patient_gender=gender,
    )
    charge = ChargeLine(list_no="<EX-L>", charge_seq="1", fee_category_code="0301")
    rule = Rule(id="T", title="t", basis_file="f", basis_clause="§4", basis_quote="q",
                operator="catalog_limit", required_fields=("x",), verdict=VERDICT_VIOLATION)
    return RuleContext(
        charge_line=charge, settlement_list=listing, lists_by_no={},
        catalog=({"code": "0301", "limit_note": note, "version": version},),
        catalog_version=version,
        registered_catalog_versions=registered or frozenset({"2026Q1"}),
        context={"indication": indication} if indication else {},
    )


def _verdict(note, **kw):
    return op_catalog_limit(_ctx(note, **kw), None)[0].verdict


def test_hospital_level_violation_and_negative():
    assert _verdict("限二级及以上医疗机构", level="一级") == VERDICT_VIOLATION
    assert _verdict("限二级及以上医疗机构", level="三级") == VERDICT_COMPLIANT  # fraud-009 负例


def test_pediatric_violation_and_negative():
    assert _verdict("限儿童", age=45) == VERDICT_VIOLATION
    assert _verdict("限儿童", age=5) == VERDICT_COMPLIANT


def test_gender_violation_and_negative():
    assert _verdict("限女性", gender="男") == VERDICT_VIOLATION
    assert _verdict("限女性", gender="女") == VERDICT_COMPLIANT


def test_indication_violation_and_negative():
    assert _verdict("限适应症:恶性肿瘤", indication="肺炎") == VERDICT_VIOLATION
    assert _verdict("限适应症:恶性肿瘤", indication="恶性肿瘤") == VERDICT_COMPLIANT


def test_three_undecidable_cases():
    # 目录版本未登记
    assert _verdict("限女性", version="2099Q4") == VERDICT_UNDECIDABLE
    # 本院级别码缺失
    assert _verdict("限二级及以上医疗机构", level=None) == VERDICT_UNDECIDABLE
    # 限定备注解析不出
    assert _verdict("按统筹区另行规定") == VERDICT_UNDECIDABLE
