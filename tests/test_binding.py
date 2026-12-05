"""实体绑定测试：一对一命中、多对一拒绝、零匹配拒绝、编码不一致。"""

from __future__ import annotations

from datetime import date

from med_insurance_audit.engine.binding import (
    bind_charge, charge_key, settlement_key,
)
from med_insurance_audit.models import ChargeLine, Diagnosis, SettlementList


def _charge(**over):
    data = dict(list_no="<EX-L>", charge_seq="1", fee_category_code="0301",
                amount=None, charge_date=None, dept_code=None, source_row=3, source_file="f")
    data.update(over)
    return ChargeLine(**data)


def _listing():
    return SettlementList(
        list_no="<EX-L>", diag_seq="1", visit_no="<EX-V>",
        diagnoses=(Diagnosis("1", True, "肺炎", "J18.9", 5),),
        admit_date=date(2026, 3, 1), discharge_date=date(2026, 3, 10),
    )


def test_keys():
    assert settlement_key(_listing()) == "<EX-L>|1"
    assert charge_key(_charge()) == "<EX-L>|1|0301"


def test_one_to_one():
    result = bind_charge(_charge(), {"<EX-L>|1|0301": ["<EX-V-1>"]})
    assert result.status == "unique"
    assert result.visit_no == "<EX-V-1>"
    assert not result.is_ambiguous


def test_many_to_one_rejected():
    result = bind_charge(_charge(), {"<EX-L>|1|0301": ["<EX-V-1>", "<EX-V-2>"]})
    assert result.status == "ambiguous"
    assert result.is_ambiguous
    assert len(result.candidates) == 2


def test_zero_match_rejected():
    result = bind_charge(_charge(), {})
    assert result.status == "none"
    assert result.is_ambiguous


def test_code_mismatch_zero_match():
    """费用类别码不一致 → 映射键不同 → 零匹配拒绝。"""
    result = bind_charge(_charge(fee_category_code="9999"), {"<EX-L>|1|0301": ["<EX-V-1>"]})
    assert result.status == "none"
