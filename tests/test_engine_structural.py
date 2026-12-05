"""结构层测试：主诊断唯一 / 离院方式联动 / 主手术唯一 三条各一正一反 + 字段缺失应判不出。"""

from __future__ import annotations

from datetime import date

from med_insurance_audit.engine.findings import (
    VERDICT_UNDECIDABLE, VERDICT_VIOLATION,
)
from med_insurance_audit.engine.structural import (
    check_discharge_type_link, check_primary_diagnosis_unique, check_primary_procedure_unique,
)
from med_insurance_audit.models import Diagnosis, Procedure, SettlementList


def _listing(**over):
    data = dict(
        list_no="<EX-L>", diag_seq="1", visit_no="<EX-V>",
        diagnoses=(Diagnosis("1", True, "肺炎", "J18.9", 5),),
        procedures=(),
        admit_date=date(2026, 3, 1), discharge_date=date(2026, 3, 10),
    )
    data.update(over)
    return SettlementList(**data)


def test_primary_diagnosis_unique_violation():
    listing = _listing(diagnoses=(
        Diagnosis("1", True, "肺炎", "J18.9", 5),
        Diagnosis("2", True, "支气管炎", "J20.9", 6),
    ))
    r = check_primary_diagnosis_unique(listing)
    assert r.verdict == VERDICT_VIOLATION
    assert "主诊断序号" in r.evidence


def test_primary_diagnosis_unique_ok():
    assert check_primary_diagnosis_unique(_listing()) is None


def test_primary_diagnosis_missing_undecidable():
    r = check_primary_diagnosis_unique(_listing(diagnoses=()))
    assert r.verdict == VERDICT_UNDECIDABLE


def test_discharge_link_violation():
    listing = _listing(discharge_type="2")
    r = check_discharge_type_link(listing)
    assert r.verdict == VERDICT_VIOLATION
    assert "拟接收机构名称" in r.evidence["缺"]


def test_discharge_link_ok():
    listing = _listing(discharge_type="2", receiving_org_name="某院", receiving_org_code="H001")
    assert check_discharge_type_link(listing) is None


def test_discharge_link_na():
    assert check_discharge_type_link(_listing(discharge_type="1")) is None


def test_discharge_link_missing_undecidable():
    assert check_discharge_type_link(_listing(discharge_type=None)).verdict == VERDICT_UNDECIDABLE


def test_primary_procedure_violation():
    listing = _listing(procedures=(
        Procedure("1", True, "手术甲", "81.01", date(2026, 3, 3), 7),
        Procedure("2", True, "手术乙", "81.02", date(2026, 3, 4), 8),
    ))
    r = check_primary_procedure_unique(listing)
    assert r.verdict == VERDICT_VIOLATION


def test_primary_procedure_ok():
    listing = _listing(procedures=(Procedure("1", True, "手术甲", "81.01", date(2026, 3, 3), 7),))
    assert check_primary_procedure_unique(listing) is None


def test_primary_procedure_empty_na():
    assert check_primary_procedure_unique(_listing()) is None
