"""规则集自检测试：全绿规则集、未 bump、字典未登记、规则不可编译 四类。"""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import yaml

from med_insurance_audit.ruleset.doctor import check_ruleset, assert_healthy
from med_insurance_audit.errors import RulesetError
from med_insurance_audit.ruleset.loader import load_ruleset

RULESET_DIR = Path(__file__).parent.parent / "rulesets" / "nhsa-2026Q3"


def _copy_ruleset(tmp_path: Path, doc: dict) -> Path:
    (tmp_path / "ruleset.yaml").write_text(yaml.safe_dump(doc, allow_unicode=True), encoding="utf-8")
    (tmp_path / "catalog.csv").write_text(
        "项目或药品码,限定备注,目录版本,有效期起,有效期\n0301,限二级及以上医疗机构,2026Q1,2026-01-01,2026-12-31\n",
        encoding="utf-8",
    )
    return tmp_path


def _doc():
    return yaml.safe_load((RULESET_DIR / "ruleset.yaml").read_text(encoding="utf-8"))


def test_healthy_ruleset():
    result = check_ruleset(RULESET_DIR)
    assert result.passed is True
    assert result.rule_count >= 3
    assert_healthy(RULESET_DIR)


def test_no_bump_detected(tmp_path):
    doc = _doc()
    doc["meta"]["version"] = "NOBUMP.1"
    d = _copy_ruleset(tmp_path, doc)
    # 首次自检会写入指纹；第二次改内容但版本不变 → 失败
    from med_insurance_audit.ruleset.fingerprint import save_record, FingerprintRecord
    rs = load_ruleset(d)
    from med_insurance_audit.ruleset.fingerprint import compute_fingerprint
    save_record(d, FingerprintRecord("NOBUMP.1", "0" * 64, len(rs.rules)))
    result = check_ruleset(d)
    assert result.passed is False
    assert any("bump" in item.detail or "版本" in item.name for item in result.failures)


def test_catalog_unregistered_detected(tmp_path):
    doc = _doc()
    doc["meta"]["catalog_version"] = "2099Q4"
    d = _copy_ruleset(tmp_path, doc)
    result = check_ruleset(d)
    assert any("目录字典版本登记" == item.name and not item.passed for item in result.items)


def test_uncompilable_rule_detected(tmp_path):
    doc = _doc()
    # 非法 verdict 在装载期即失败，自检应报告装载失败
    doc["rules"][0]["verdict"] = "非法等级"
    d = _copy_ruleset(tmp_path, doc)
    result = check_ruleset(d)
    assert result.passed is False
