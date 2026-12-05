"""指纹测试：键序无关、条款改写改指纹、目录版本变更改指纹、未 bump 拒绝出包。"""

from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path

import pytest

from med_insurance_audit.errors import RulesetError
from med_insurance_audit.ruleset.fingerprint import (
    canonical_json, compute_fingerprint, guard_bump, load_record, save_record,
    FingerprintRecord,
)
from med_insurance_audit.ruleset.loader import load_ruleset

RULESET_DIR = Path(__file__).parent.parent / "rulesets" / "nhsa-2026Q3"


def test_canonical_json_key_order_independent():
    assert canonical_json({"b": 1, "a": 2}) == canonical_json({"a": 2, "b": 1})


def test_clause_edit_changes_fingerprint(tmp_path):
    rs = load_ruleset(RULESET_DIR)
    fp1 = compute_fingerprint(rs)
    edited_rules = tuple(replace(r, basis_quote=r.basis_quote + "。改一个字") for r in rs.rules)
    fp2 = compute_fingerprint(replace(rs, rules=edited_rules))
    assert fp1 != fp2
    assert len(fp1) == 64


def test_catalog_version_changes_fingerprint():
    rs = load_ruleset(RULESET_DIR)
    fp1 = compute_fingerprint(rs)
    fp2 = compute_fingerprint(replace(rs, catalog_version="2099Q4"))
    assert fp1 != fp2


def test_no_bump_rejected(tmp_path):
    rs = load_ruleset(RULESET_DIR)
    # 写入历史指纹：版本与当前相同、指纹不同 → 内容变化未 bump
    save_record(tmp_path, FingerprintRecord(rs.version, "0" * 64, len(rs.rules)))
    with pytest.raises(RulesetError, match="未 bump"):
        guard_bump(rs, tmp_path)


def test_bumped_accepted(tmp_path):
    rs = load_ruleset(RULESET_DIR)
    save_record(tmp_path, FingerprintRecord("OLD.1", "0" * 64, len(rs.rules)))
    record = guard_bump(rs, tmp_path)  # 版本已变 → 放行并更新指纹
    assert record.version == rs.version
    assert record.fingerprint == compute_fingerprint(rs)
    assert load_record(tmp_path).fingerprint == record.fingerprint
