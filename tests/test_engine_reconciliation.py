"""勾稽层测试：两类勾稽各一正一反 + 缺类应判不出 + 浮点容差用例。"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from med_insurance_audit.engine.findings import VERDICT_UNDECIDABLE, VERDICT_VIOLATION
from med_insurance_audit.engine.reconciliation import (
    check_14_fee_sum, check_class_sum,
)
from med_insurance_audit.models import FEE_CATEGORIES, SettlementList


def _listing(**over):
    fees = {name: Decimal("0") for name in FEE_CATEGORIES}
    fees["化验费"] = Decimal("1000.00")
    data = dict(
        list_no="<EX-L>", diag_seq="1", visit_no="<EX-V>",
        fee_amounts=fees, total_amount=Decimal("1000.00"),
        class_a_amount=Decimal("400.00"), class_b_amount=Decimal("400.00"),
        self_pay_amount=Decimal("200.00"), other_amount=Decimal("0.00"),
    )
    data.update(over)
    return SettlementList(**data)


def test_14_fee_sum_ok():
    assert check_14_fee_sum(_listing()) is None


def test_14_fee_sum_violation():
    r = check_14_fee_sum(_listing(fee_amounts={**{n: Decimal("0") for n in FEE_CATEGORIES},
                                              "化验费": Decimal("1100.00")}))
    assert r.verdict == VERDICT_VIOLATION
    assert "差额" in r.evidence


def test_14_fee_missing_undecidable():
    partial = {n: Decimal("0") for n in FEE_CATEGORIES}
    del partial["床位费"]
    r = check_14_fee_sum(_listing(fee_amounts=partial))
    assert r.verdict == VERDICT_UNDECIDABLE
    assert "床位费" in r.evidence["缺失费用类"]


def test_class_sum_ok():
    assert check_class_sum(_listing()) is None


def test_class_sum_violation():
    r = check_class_sum(_listing(class_b_amount=Decimal("300.00")))
    assert r.verdict == VERDICT_VIOLATION


def test_class_sum_missing_undecidable():
    assert check_class_sum(_listing(other_amount=None)).verdict == VERDICT_UNDECIDABLE


def test_money_tolerance():
    # 1 分以内视为平
    assert check_14_fee_sum(_listing(total_amount=Decimal("1000.01"))) is None
