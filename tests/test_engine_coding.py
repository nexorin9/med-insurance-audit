"""名称代码成对 + 禁止互校测试：成对正反例各一 + 禁止互校反例（零违规条目）。"""

from __future__ import annotations

from datetime import date

from med_insurance_audit.engine.findings import VERDICT_COMPLIANT, VERDICT_VIOLATION
from med_insurance_audit.engine.structural import check_name_code_pair, check_no_cross_check
from med_insurance_audit.models import Diagnosis, SettlementList


def _listing(**over):
    data = dict(
        list_no="<EX-L>", diag_seq="1", visit_no="<EX-V>",
        diagnoses=(Diagnosis("1", True, "肺炎", "J18.9", 5),),
        procedures=(),
        admit_date=date(2026, 3, 1), discharge_date=date(2026, 3, 10),
    )
    data.update(over)
    return SettlementList(**data)


def test_name_code_pair_violation_missing_code():
    listing = _listing(diagnoses=(Diagnosis("1", True, "肺炎", None, 5),))
    r = check_name_code_pair(listing)
    assert r.verdict == VERDICT_VIOLATION
    assert r.evidence["缺"] == "代码"


def test_name_code_pair_violation_missing_name():
    listing = _listing(diagnoses=(Diagnosis("1", True, None, "J18.9", 5),))
    r = check_name_code_pair(listing)
    assert r.verdict == VERDICT_VIOLATION
    assert r.evidence["缺"] == "名称"


def test_name_code_pair_ok():
    assert check_name_code_pair(_listing()) is None


def test_no_cross_check_reverse_case():
    """清单主诊断与首页主诊断不同 → 判合规，零违规条目。"""
    listing = _listing(homepage_primary_diagnosis="另编码")
    r = check_no_cross_check(listing)
    assert r.verdict == VERDICT_COMPLIANT
    # 禁止互校规则本身不产生任何违规条目
    assert "不据此报违规" in r.summary


def test_no_cross_check_has_independent_rule():
    from med_insurance_audit.engine.operators import registered_operators
    assert "no_cross_check" in registered_operators()
