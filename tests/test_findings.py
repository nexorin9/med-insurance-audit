"""结论结构与三级定级策略：三类定级各一、不可判定不映射成合规、缺锚点被拦截。"""

from __future__ import annotations

import pytest

from med_insurance_audit.engine.findings import (
    VERDICT_COMPLIANT, VERDICT_SUSPECT, VERDICT_UNDECIDABLE, VERDICT_VIOLATION,
    Finding, assert_basis, decide_verdict,
)


def _finding(**over):
    data = dict(
        rule_id="R1", verdict=VERDICT_VIOLATION, basis_clause="§4.6",
        basis_quote="原文", basis_file="domain/rules/医保违规负面清单.md",
        list_no="<EX-L>", charge_seq="1", charge_key="<EX-L>|1|0301",
    )
    data.update(over)
    return Finding(**data)


def test_three_levels():
    assert decide_verdict(rule_level="政策类") == VERDICT_VIOLATION
    assert decide_verdict(rule_level="医疗类", model_reachable=True) == VERDICT_SUSPECT
    assert decide_verdict(rule_level="行为类", model_reachable=True) == VERDICT_SUSPECT


def test_undecidable_not_mapped_to_compliant():
    assert decide_verdict(rule_level="政策类", data_complete=False) == VERDICT_UNDECIDABLE
    assert decide_verdict(rule_level="政策类", conflict=True) == VERDICT_UNDECIDABLE
    assert VERDICT_UNDECIDABLE != VERDICT_COMPLIANT


def test_semantic_model_unreachable_undecidable():
    assert decide_verdict(rule_level="医疗类", model_reachable=False) == VERDICT_UNDECIDABLE


def test_finding_has_basis():
    assert _finding().has_basis() is True
    assert _finding(basis_quote="").has_basis() is False


def test_missing_basis_blocked():
    with pytest.raises(ValueError, match="缺依据锚点"):
        assert_basis(_finding(basis_clause=""))
