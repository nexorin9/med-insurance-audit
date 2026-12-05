"""金标准载入校验测试：合法载入、字段缺失、取值非法、重复 case_id、非法 source 五类。"""

from __future__ import annotations

import json

import pytest

from med_insurance_audit.errors import FindingError
from med_insurance_audit.gold.loader import load_gold, summarize

CASES_PATH = __import__("pathlib").Path(__file__).parent / "gold" / "cases.jsonl"


def _write(tmp_path, lines: list[dict]) -> object:
    path = tmp_path / "cases.jsonl"
    path.write_text("\n".join(json.dumps(x, ensure_ascii=False) for x in lines) + "\n", encoding="utf-8")
    return path


def _valid(cid: str = "G-1", **over) -> dict:
    item = {
        "case_id": cid,
        "category": "dictionary",
        "rule_id": "NEG-4.6-CHARGE-DATE",
        "input": {"list": {}, "charges": []},
        "expected_verdict": "明确违规",
        "expected_basis": {"file": "domain/rules/医保违规负面清单.md", "clause": "§4.6", "quote": "原文"},
        "is_negative": False,
        "source": "human_annotated",
    }
    item.update(over)
    return item


def test_load_real_gold():
    cases = load_gold(CASES_PATH)
    assert len(cases) >= 50
    ratio = sum(c.is_negative for c in cases) / len(cases)
    assert ratio >= 0.50
    assert sum(c.is_official for c in cases) == 18
    summary = summarize(cases)
    assert summary["total"] == len(cases)
    assert summary["official_anchors"] == 18


def test_missing_field(tmp_path):
    item = _valid()
    del item["expected_basis"]
    with pytest.raises(FindingError, match="expected_basis"):
        load_gold(_write(tmp_path, [item]), verify_official=False)


def test_invalid_verdict(tmp_path):
    with pytest.raises(FindingError, match="expected_verdict 非法"):
        load_gold(_write(tmp_path, [_valid(expected_verdict="合规通过")]), verify_official=False)


def test_duplicate_case_id(tmp_path):
    with pytest.raises(FindingError, match="case_id 重复"):
        load_gold(_write(tmp_path, [_valid(), _valid()]), verify_official=False)


def test_invalid_source(tmp_path):
    with pytest.raises(FindingError, match="source 非法"):
        load_gold(
            _write(tmp_path, [_valid(source="rule_generator")]),
            verify_official=False,
        )


def test_official_anchor_tamper_rejected(tmp_path):
    """官方锚点被改写即报错退出，不静默跳过。"""
    real = load_gold(CASES_PATH)
    official = next(c for c in real if c.is_official)
    tampered = json.loads(json.dumps(official.official_raw))
    tampered["basis"] = "被改写的依据"
    item = _valid(cid=official.case_id, source="official_case", official_raw=tampered)
    with pytest.raises(FindingError, match="被改写|找不到原始条目|不一致"):
        load_gold(_write(tmp_path, [item]))
