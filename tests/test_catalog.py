"""目录字典装载与版本登记测试：装载、登记命中、未登记标记、过期标记。"""

from __future__ import annotations

from datetime import date
from pathlib import Path

from med_insurance_audit.ruleset.catalog import load_catalog
from med_insurance_audit.ruleset.loader import load_ruleset

RULESET_DIR = Path(__file__).parent.parent / "rulesets" / "nhsa-2026Q3"


def test_catalog_loaded():
    rs = load_ruleset(RULESET_DIR)
    state = load_catalog(RULESET_DIR, rs, today=date(2026, 6, 1))
    assert len(state.entries) >= 3
    assert "2026Q1" in state.registered_versions
    assert state.version_registered is True


def test_version_registered_hit():
    rs = load_ruleset(RULESET_DIR)
    state = load_catalog(RULESET_DIR, rs, today=date(2026, 6, 1))
    assert state.declared_version == "2026Q1"
    assert state.version_registered


def test_unregistered_marked_unavailable(tmp_path):
    from dataclasses import replace
    rs = replace(load_ruleset(RULESET_DIR), catalog_version="2099Q4")
    state = load_catalog(RULESET_DIR, rs, today=date(2026, 6, 1))
    assert state.version_registered is False
    assert any("2099Q4" in w for w in state.warnings)
    # 依赖字典的规则被标记字典不可用，而非合规
    assert state.dictionary_unavailable_rules


def test_expired_marked(tmp_path):
    import csv
    rs = load_ruleset(RULESET_DIR)
    path = tmp_path / "catalog.csv"
    with path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.writer(fh)
        writer.writerow(["项目或药品码", "限定备注", "目录版本", "有效期起", "有效期"])
        writer.writerow(["X1", "限儿童", "2026Q1", "2025-01-01", "2025-12-31"])
    state = load_catalog(tmp_path, rs, today=date(2026, 6, 1))
    assert state.entries[0].is_expired
    assert any("有效期已过" in w for w in state.warnings)
