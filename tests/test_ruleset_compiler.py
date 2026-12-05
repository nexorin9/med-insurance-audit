"""编译器测试：三类 matcher 各一正例一反例 + 五类边界用例。"""

from __future__ import annotations

import pytest

from med_insurance_audit.errors import RulesetError
from med_insurance_audit.ruleset.compiler import compile_rule, create_matcher


def _entry(op_type: str, pattern: str) -> dict:
    return {
        "id": "T-1", "line_no": 12, "verdict": "明确违规",
        "required_fields": ["费用类别码"], "operator_type": op_type, "pattern": pattern,
        "basis_clause": "§4.1", "basis_quote": "原文",
    }


def test_exact_matcher():
    m = create_matcher("exact", "0301")
    assert m("0301") is True
    assert m("0302") is False


def test_glob_matcher():
    m = create_matcher("glob", "03*")
    assert m("0301") is True and m("0399") is True
    assert m("0101") is False


def test_template_matcher():
    m = create_matcher("template", "费{类别}")
    assert m("费化验") is True
    assert m("药化验") is False


def test_empty_pattern_rejected():
    with pytest.raises(RulesetError, match="不能为空"):
        create_matcher("exact", "  ")
    with pytest.raises(RulesetError, match="不能为空"):
        create_matcher("glob", "")


def test_invalid_glob_rejected():
    with pytest.raises(RulesetError):
        create_matcher("glob", "[invalid")


def test_template_missing_placeholder_rejected():
    with pytest.raises(RulesetError, match="占位符"):
        create_matcher("template", "无占位符")


def test_unknown_operator_rejected():
    with pytest.raises(RulesetError, match="未知算子类型"):
        create_matcher("regex", ".*")


def test_compile_error_carries_rule_context():
    with pytest.raises(RulesetError, match="T-1.*第 12 行"):
        compile_rule(_entry("exact", ""))
