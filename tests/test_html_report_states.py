"""界面打磨测试：转义注入四类、空态、四类错态文案、focus-visible 存在。"""

from __future__ import annotations

import html as html_mod
from pathlib import Path

from med_insurance_audit.engine.findings import Finding
from med_insurance_audit.export.html_report import build_report_html
from med_insurance_audit.export.error_codes import render_error, ERROR_SPECS

PROJECT = Path(__file__).parent.parent


def _finding(basis_quote="费用日期不在住院期间", fee_name="化验费"):
    return Finding(
        rule_id="R1", verdict="明确违规", basis_clause="§4.6", basis_quote=basis_quote,
        basis_file="domain/rules/医保违规负面清单.md",
        list_no="<EX-L-&1>", charge_seq="1", charge_key="<EX-L-&1>|1|0301",
        fee_category_name=fee_name,
    )


def _html(findings, **kw):
    return build_report_html(
        findings, period="2026-03", ruleset_version="2026Q3.1",
        ruleset_fingerprint="abc123", project_root=PROJECT, **kw,
    )


def test_script_injection_escaped():
    payload = '<script>alert("x")</script>'
    text = _html([_finding(basis_quote=payload)])
    assert "<script>alert" not in text
    assert html_mod.escape(payload, quote=True) in text


def test_attribute_escape():
    text = _html([_finding(fee_name='"><img src=x onerror=alert(1)>')])
    assert 'onerror=alert(1)>' not in text


def test_empty_state():
    text = _html([], data_state="empty")
    assert 'data-state="empty"' in text
    assert "本月未发现命中规则的条目" in text


def test_four_error_states_have_mapping():
    for code in ("ERR_MODEL_UNREACHABLE", "ERR_COLUMN_MISSING",
                 "ERR_CATALOG_UNREGISTERED", "ERR_REPORT_FAILED"):
        assert code in ERROR_SPECS
        info = render_error(code, uncovered_count=3, column="清单号",
                            catalog_version="2099Q4", rule_count=2,
                            error_code="500", retry_count=3)
        assert info["action"] and info["description"]


def test_error_state_rendered():
    text = _html([], data_state="error", error_code="ERR_MODEL_UNREACHABLE",
                 error_kwargs={"uncovered_count": 3})
    assert 'data-state="error"' in text
    assert "ERR_MODEL_UNREACHABLE" in text


def test_focus_visible_present():
    css = (PROJECT / "tokens.css").read_text(encoding="utf-8")
    assert ":focus-visible" in css
    assert "prefers-reduced-motion" in css


def test_lucide_svg_no_emoji():
    text = _html([_finding()])
    assert "lucide" in text.lower() or "<svg" in text
    # 无 emoji 作图标（用码点构造样本，避免测试源码本身被 UI 机检扫出 emoji）
    emoji_samples = [chr(0x2705), chr(0x274C), chr(0x26A0), chr(0x1F4CB)]
    assert not any(ch in text for ch in emoji_samples)
