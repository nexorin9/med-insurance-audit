"""HTML 报告页测试：生成可打开、含结算月与指纹、无裸内联样式、行数与结论集一致。"""

from __future__ import annotations

import re
from pathlib import Path

from med_insurance_audit.engine.findings import Finding
from med_insurance_audit.export.html_report import build_report_html, write_report_html

PROJECT = Path(__file__).parent.parent


def _finding(i=1, verdict="明确违规"):
    return Finding(
        rule_id="R1", verdict=verdict, basis_clause="§4.6", basis_quote="费用日期不在住院期间",
        basis_file="domain/rules/医保违规负面清单.md",
        list_no=f"<EX-L-{i}>", charge_seq="1", charge_key=f"<EX-L-{i}>|1|0301",
        amount="100.00",
    )


def _html(findings):
    return build_report_html(
        findings, period="2026-03", ruleset_version="2026Q3.1",
        ruleset_fingerprint="abc123", project_root=PROJECT,
    )


def test_html_generated(tmp_path):
    path = write_report_html(
        tmp_path / "结论明细.html",
        findings=[_finding()], period="2026-03", ruleset_version="2026Q3.1",
        ruleset_fingerprint="abc123", project_root=PROJECT,
    )
    assert path.is_file() and path.stat().st_size > 1000
    text = path.read_text(encoding="utf-8")
    assert "2026-03" in text and "abc123" in text


def test_no_placeholder_left():
    text = _html([_finding()])
    assert "{{" not in text
    assert "<link rel=\"stylesheet\"" not in text  # 已内联


def test_no_bare_inline_styles():
    text = _html([_finding()])
    # <style> 内是令牌定义，裸色值只允许出现在这一层；
    # 正文属性与内联样式只允许 --bar-pct 这类令牌变量。
    body = re.sub(r"<style>.*?</style>", "", text, flags=re.S)
    assert not re.search(r"#[0-9a-fA-F]{6}\b", body)
    assert not re.search(r"font-size:\s*\d+px", body)


def test_row_count_matches():
    text = _html([_finding(i) for i in range(3)])
    tbody = re.search(r"<tbody>(.*?)</tbody>", text, re.S).group(1)
    assert tbody.count("<tr>") == 3


def test_distribution_bar_present():
    text = _html([_finding(1, "明确违规"), _finding(2, "可疑")])
    assert "dist-bar" in text
