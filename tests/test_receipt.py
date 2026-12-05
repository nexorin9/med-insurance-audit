"""交付回执测试：五段字段齐全、字段值正确、回执生成失败落 export_error.txt。"""

from __future__ import annotations

import json

import pytest

from med_insurance_audit.delivery.receipt import ReceiptBuilder, write_receipt
from med_insurance_audit.errors import ReportError


def _builder():
    return ReceiptBuilder(
        period="2026-03", ruleset_version="2026Q3.1",
        ruleset_fingerprint="abc123", reviewer="审核员甲",
        recipient_role="第三方", allowed_fields=["结论等级"],
        denied_fields=["清单号"], denial_basis=["AUTH-THIRD-DENY-LISTNO"],
        uncovered_rule_count=2, executed_layers=["结构层", "字典层"],
        model_degraded=True, total_charges=100, finding_count=8,
        undecidable_count=2, report_status="unreported",
    )


def test_five_sections():
    r = _builder().build()
    for section in ("parties", "consent", "policy", "execution", "dataset"):
        assert section in r


def test_field_values_correct():
    r = _builder().build()
    assert r["parties"]["复核人"] == "审核员甲"
    assert r["consent"]["拦截字段"] == ["清单号"]
    assert r["policy"]["规则集指纹"] == "abc123"
    assert r["policy"]["未覆盖规则数"] == 2
    assert r["execution"]["模型是否降级"] is True
    assert r["dataset"]["结算月"] == "2026-03"
    assert r["report_status"] == "unreported"


def test_write_and_read(tmp_path):
    path = write_receipt(_builder().build(), tmp_path / "回执.json")
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data["dataset"]["费用行总数"] == 100


def test_failure_writes_export_error(tmp_path):
    # 目标路径指向一个已存在的目录（作为文件写会失败）
    blocker = tmp_path / "回执.json"
    blocker.mkdir()
    with pytest.raises(ReportError):
        write_receipt(_builder().build(), blocker)
    err = tmp_path / "export_error.txt"
    assert err.is_file() and "回执生成失败" in err.read_text(encoding="utf-8")
