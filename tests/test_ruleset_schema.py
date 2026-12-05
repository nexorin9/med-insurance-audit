"""规则集 schema 与装载：合法载入、缺字段、非法等级、缺依据 四类。"""

from __future__ import annotations

import pytest

from med_insurance_audit.errors import RulesetError
from med_insurance_audit.ruleset.loader import load_ruleset
from med_insurance_audit.ruleset.schema import (
    REQUIRED_RULE_FIELDS, VALID_LEVELS, VALID_VERDICTS, validate_level, validate_verdict,
)
from pathlib import Path

RULESET = Path(__file__).parent.parent / "rulesets" / "nhsa-2026Q3"


def _yaml(tmp_path, rule: dict, meta: dict | None = None) -> Path:
    import yaml
    doc = {
        "meta": meta or {"version": "T.1", "effective_period": "2026-01-01",
                         "catalog_version": "2026Q1", "settlement_list_spec_version": "2024.1"},
        "rules": [rule],
    }
    path = tmp_path / "ruleset.yaml"
    path.write_text(yaml.safe_dump(doc, allow_unicode=True), encoding="utf-8")
    return path


def _valid_rule() -> dict:
    return {
        "id": "T-1", "title": "测试规则",
        "basis_file": "domain/rules/医保违规负面清单.md", "basis_clause": "§4.6",
        "basis_quote": "费用日期不在住院期间",
        "operator": "charge_date_in_stay", "required_fields": ["费用发生日期"],
        "verdict": "明确违规", "level": "政策类",
    }


def test_load_real_ruleset():
    rs = load_ruleset(RULESET)
    assert len(rs.rules) >= 3
    assert rs.rule_by_id("NEG-4.6-CHARGE-DATE") is not None
    for r in rs.rules:
        assert r.basis_file and r.basis_clause and r.basis_quote


def test_schema_constants():
    assert set(VALID_VERDICTS) == {"明确违规", "可疑", "不可判定", "合规"}
    assert validate_verdict("明确违规") and not validate_verdict("通过")
    assert validate_level("政策类") and validate_level("") and not validate_level("未知")
    assert "basis_quote" in REQUIRED_RULE_FIELDS


def test_missing_field(tmp_path):
    rule = _valid_rule()
    del rule["basis_quote"]
    with pytest.raises(RulesetError, match="缺少必填字段"):
        load_ruleset(_yaml(tmp_path, rule))


def test_invalid_verdict(tmp_path):
    rule = _valid_rule()
    rule["verdict"] = "通过"
    with pytest.raises(RulesetError, match="结论等级非法"):
        load_ruleset(_yaml(tmp_path, rule))


def test_missing_basis(tmp_path):
    rule = _valid_rule()
    rule["basis_clause"] = ""
    with pytest.raises(RulesetError, match="basis_clause"):
        load_ruleset(_yaml(tmp_path, rule))
