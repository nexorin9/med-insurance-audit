"""字段裁剪测试：三类角色放行集、默认拒、患者标识全角色拦截、裁剪说明逐字段齐全 + 导出包全文扫描。"""

from __future__ import annotations

from med_insurance_audit.delivery.authorize import Authorizer
from med_insurance_audit.delivery.redaction import (
    PATIENT_IDENTIFIER_FIELDS, project_verdict_fields,
)
from med_insurance_audit.ruleset.authorization import AuthorizationTree
from med_insurance_audit.export.pack import verify_pack


def _authorizer():
    t = AuthorizationTree()
    t.add_rule("审核员", "结论", True, "A-ALL")
    t.add_rule("第三方", "结论.结论等级", True, "A-VERDICT")
    return Authorizer(t)


def test_three_role_allow_sets():
    a = _authorizer()
    row = {"清单号": "<EX-L>", "收费序号": "1", "结论等级": "明确违规", "金额": "100"}
    proj_review, _ = project_verdict_fields(a, "审核员", row)
    proj_third, _ = project_verdict_fields(a, "第三方", row)
    assert "清单号" in proj_review
    assert "清单号" not in proj_third and "结论等级" in proj_third


def test_patient_identifier_all_roles_denied():
    a = _authorizer()
    for role in ("医保办", "审核员", "第三方"):
        _, decisions = project_verdict_fields(a, role, {"姓名": "张三", "住院号": "V1", "结论等级": "可疑"})
        phi = [d for d in decisions if d.field in PATIENT_IDENTIFIER_FIELDS]
        assert all(d.allowed is False and d.rule_id == "GLOBAL-DENY-PHI" for d in phi)


def test_default_deny():
    a = AuthorizationTree()
    a.add_rule("审核员", "结论.清单号", True)
    from med_insurance_audit.delivery.authorize import Authorizer
    _, decisions = project_verdict_fields(Authorizer(a), "审核员", {"金额": "100"})
    assert decisions[0].allowed is False


def test_decisions_complete():
    _, decisions = project_verdict_fields(_authorizer(), "审核员", {"清单号": "x", "结论等级": "y"})
    for d in decisions:
        assert d.field and isinstance(d.allowed, bool)
        assert d.reason


def test_export_pack_no_phi(tmp_path):
    """导出包全文扫描无患者标识列。"""
    import csv
    pack = tmp_path / "结论包"
    pack.mkdir()
    with (pack / "结论明细.csv").open("w", encoding="utf-8-sig", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["清单号", "收费序号", "结论等级"])
        w.writerow(["<EX-L>", "1", "明确违规"])
    for name in ("结论明细.html", "复核表.csv", "回执.json", "未判定项.csv", "model_calls.jsonl", "规则集指纹.json"):
        (pack / name).write_text("", encoding="utf-8")
    ok, problems = verify_pack(pack)
    assert ok, problems
