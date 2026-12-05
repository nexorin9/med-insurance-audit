"""内部结构字段齐全、source_row 可回指、错误分类枚举可用。"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from med_insurance_audit.adapters.base import AdapterError, ErrorCategory
from med_insurance_audit.models import (
    ChargeLine,
    Diagnosis,
    Procedure,
    SettlementList,
)


def test_internal_structures_complete():
    diagnosis = Diagnosis(seq_no="1", is_primary=True, name="肺炎", code="J18.9", source_row=4)
    procedure = Procedure(seq_no="1", is_primary=True, name="手术甲", code="81.01",
                          op_date=date(2026, 3, 3), source_row=5)
    listing = SettlementList(
        list_no="<EX-L-001>", diag_seq="1", visit_no="<EX-V-001>",
        diagnoses=(diagnosis,), procedures=(procedure,),
        admit_date=date(2026, 3, 1), discharge_date=date(2026, 3, 10),
        stay_days=9, discharge_type="1",
        fee_amounts={"化验费": Decimal("560.00")}, total_amount=Decimal("560.00"),
        patient_age=45, patient_gender="男", hospital_level="三级",
        source_row=3, source_file="结算清单.xlsx",
    )
    assert listing.primary_diagnosis == diagnosis
    assert listing.source_row == 3
    assert listing.patient_age == 45
    assert listing.hospital_level == "三级"
    assert procedure.op_date == date(2026, 3, 3)


def test_source_row_points_back():
    charge = ChargeLine(list_no="<EX-L-001>", charge_seq="2",
                        fee_category_code="0301", amount=Decimal("560.00"),
                        charge_date=date(2026, 3, 5), source_row=7,
                        source_file="费用明细.csv")
    assert charge.source_row == 7
    assert charge.charge_key == "<EX-L-001>|2|0301"


def test_error_categories_available():
    expected = {"字段缺失", "编码不可判定", "凭据缺失", "连接失败", "权限不足",
                "端点错误", "超时", "部分成功"}
    values = {e.value for e in ErrorCategory}
    assert expected.issubset(values)
    err = AdapterError("测试", source_kind="db_view", location="dsn",
                       category=ErrorCategory.CONNECTION_FAILED)
    assert err.exit_code == 2
    assert "连接失败" in str(err)
