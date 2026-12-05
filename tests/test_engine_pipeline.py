"""四层编排测试：去重、优先级、无依据拦截、排序。"""

from __future__ import annotations

from med_insurance_audit.engine.findings import (
    VERDICT_COMPLIANT, VERDICT_UNDECIDABLE, VERDICT_VIOLATION, Finding,
)
from med_insurance_audit.engine.pipeline import merge_findings


def _finding(list_no, seq, rule_id, verdict, clause="§4.6", quote="原文"):
    return Finding(
        rule_id=rule_id, verdict=verdict, basis_clause=clause, basis_quote=quote,
        basis_file="domain/rules/医保违规负面清单.md",
        list_no=list_no, charge_seq=seq, charge_key=f"{list_no}|{seq}|0301",
    )


def test_dedup_same_rule_same_row():
    result = merge_findings([
        _finding("<L2>", "1", "R1", VERDICT_VIOLATION),
        _finding("<L2>", "1", "R1", VERDICT_VIOLATION),
    ])
    assert len(result.findings) == 1


def test_priority_highest_verdict():
    result = merge_findings([
        _finding("<L1>", "1", "R1", VERDICT_UNDECIDABLE),
        _finding("<L1>", "1", "R2", VERDICT_VIOLATION),
        _finding("<L1>", "1", "R3", "可疑"),
    ])
    top = result.top_verdict("<L1>", "1")
    assert top == VERDICT_VIOLATION
    assert len(result.findings) == 3  # 保留全部规则条目，只给一个最高等级


def test_undecidable_does_not_override_higher():
    result = merge_findings([
        _finding("<L1>", "1", "R1", VERDICT_VIOLATION),
        _finding("<L1>", "1", "R2", VERDICT_UNDECIDABLE),
    ])
    assert result.top_verdict("<L1>", "1") == VERDICT_VIOLATION


def test_no_basis_intercepted():
    result = merge_findings([
        _finding("<L1>", "1", "R1", VERDICT_VIOLATION, quote=""),
        _finding("<L1>", "2", "R2", VERDICT_VIOLATION),
    ])
    assert len(result.findings) == 1
    assert result.undecidable and result.undecidable[0]["rule_id"] == "R1"


def test_sorted_output():
    result = merge_findings([
        _finding("<L2>", "2", "R1", VERDICT_VIOLATION),
        _finding("<L1>", "9", "R1", VERDICT_VIOLATION),
        _finding("<L1>", "1", "R1", VERDICT_VIOLATION),
    ])
    keys = [(f.list_no, f.charge_seq) for f in result.findings]
    assert keys == [("<L1>", "1"), ("<L1>", "9"), ("<L2>", "2")]


def test_every_finding_has_basis_and_row():
    result = merge_findings([_finding("<L1>", "1", "R1", VERDICT_VIOLATION)])
    for f in result.findings:
        assert f.has_basis()
        assert f.source_row >= 0
