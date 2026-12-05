"""结论报告页 / 复核表页 灰度骨架的结构断言。

本文件只断言「容器是否齐备」，不碰任何业务逻辑：
界面代码由后续任务填充数据，本轮保证每个功能任务都有容器可填。
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

TEMPLATE_DIR = Path(__file__).resolve().parent.parent / "med_insurance_audit" / "export" / "templates"
REPORT_HTML = TEMPLATE_DIR / "report.html"
REVIEW_HTML = TEMPLATE_DIR / "review.html"
REPORT_CSS = TEMPLATE_DIR / "report.css"
TOKENS_CSS = Path(__file__).resolve().parent.parent / "tokens.css"

HEX_RE = re.compile(r"#[0-9a-fA-F]{6}\b|#[0-9a-fA-F]{3}\b")
EMOJI_RE = re.compile(
    "[\U0001F300-\U0001FAFF\U00002600-\U000027BF\U0001F1E6-\U0001F1FF\U00002B00-\U00002BFF]"
)
PX_FONT_RE = re.compile(r"font-size\s*:\s*\d+px", re.I)
COLOR_DECL_RE = re.compile(r"(?<!-)\b(?:color|background(?:-color)?|border(?:-(?:top|right|bottom|left))?-color)\s*:\s*([^;]+);", re.I)
SIZE_DECL_RE = re.compile(r"(?<!-)\b(?:font-size|letter-spacing|line-height)\s*:\s*([^;]+);", re.I)

ERROR_KINDS = ("model", "missing-column", "catalog-unregistered", "report-failed")


@pytest.fixture(scope="module")
def report_html() -> str:
    return REPORT_HTML.read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def review_html() -> str:
    return REVIEW_HTML.read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def report_css() -> str:
    return REPORT_CSS.read_text(encoding="utf-8")


# --------------------------------------------------------------------------- 文件落位


def test_templates_exist():
    for path in (REPORT_HTML, REVIEW_HTML, REPORT_CSS, TOKENS_CSS):
        assert path.is_file(), f"缺少界面文件：{path}"


# --------------------------------------------------------------------------- 骨架结构


@pytest.mark.parametrize("name", ["report.html", "review.html"])
def test_page_skeleton_blocks(name: str):
    """页头（结算月 + 规则集指纹）· 结论表（主角）· 页脚回执块 三段齐备。"""
    html = (TEMPLATE_DIR / name).read_text(encoding="utf-8")
    assert 'class="page-head"' in html, "缺页头"
    assert "RULESET_FINGERPRINT" in html, "页头缺规则集指纹"
    assert "PERIOD" in html, "页头缺结算月"
    assert 'class="verdict-table"' in html, "缺结论明细表"
    assert 'class="receipt"' in html, "缺页脚回执块"
    assert "交付回执" in html, "回执块缺标题"


@pytest.mark.parametrize("name", ["report.html", "review.html"])
def test_table_headers_and_semantic_columns(name: str):
    html = (TEMPLATE_DIR / name).read_text(encoding="utf-8")
    for header in ("判定等级", "费用类别", "金额", "触发条款", "原始行号"):
        assert header in html, f"表头缺列：{header}"
    for level in ("明确违规", "可疑", "不可判定"):
        assert level in html, f"缺结论等级文字标签：{level}"
    for cls in ("verdict--violation", "verdict--suspect", "verdict--undecidable"):
        assert cls in html, f"缺等级样式类：{cls}"


def test_report_page_shows_compliant_level():
    """结论报告页给出全量结论，合规行也在表内并带文字标签。"""
    html = REPORT_HTML.read_text(encoding="utf-8")
    assert "合规" in html, "报告页缺合规等级文字标签"
    assert "verdict--compliant" in html, "报告页缺合规等级样式类"


def test_review_page_has_review_controls():
    """复核表页必须有审核结论、驳回原因、审核人、审核日期四处录入区。"""
    html = REVIEW_HTML.read_text(encoding="utf-8")
    for label in ("审核结论", "驳回原因", "审核人", "审核日期"):
        assert label in html, f"复核表缺录入项：{label}"
    assert "通过" in html and "驳回" in html, "复核表缺通过 / 驳回两态"
    assert 'class="seg"' in html, "复核表缺分段按钮容器"


# --------------------------------------------------------------------------- 七态齐备


@pytest.mark.parametrize("name", ["report.html", "review.html"])
def test_seven_states_present(name: str):
    """默认 / 悬停 / 按下 / 焦点可见 / 禁用 / 加载 / 空与错 —— 七态一个都不能少。"""
    html = (TEMPLATE_DIR / name).read_text(encoding="utf-8")
    css = REPORT_CSS.read_text(encoding="utf-8")
    assert "state-block--loading" in html, "缺加载态"
    assert "state-block--empty" in html, "缺空态"
    assert "state-block--error" in html, "缺错态"
    assert "tr:hover" in css, "缺悬停态"
    assert ":active" in css, "缺按下态"
    assert ":focus-visible" in css, "缺焦点可见态"
    assert "[disabled]" in css and "is-disabled" in css, "缺禁用态"


@pytest.mark.parametrize("name", ["report.html", "review.html"])
def test_four_error_kinds_each_with_next_action(name: str):
    """四类现场故障各给一条下一步动作文案。"""
    html = (TEMPLATE_DIR / name).read_text(encoding="utf-8")
    for kind in ERROR_KINDS:
        assert f'data-error-kind="{kind}"' in html, f"缺错态分支：{kind}"
    assert html.count("state-error__action") >= len(ERROR_KINDS), "错态缺少下一步动作"


def test_state_switch_rules():
    """同一时刻只显示一态：ready / loading / empty / error 由 data-state 驱动。"""
    css = REPORT_CSS.read_text(encoding="utf-8")
    # 默认收起：表格块与状态块互斥，否则非 ready 态会与状态块同屏出现
    assert re.search(r"\.verdict-table-block\s*\{[^}]*display:\s*none", css), "表格块默认应收起"
    assert re.search(r"\.state-block\s*\{[^}]*display:\s*none", css), "状态块默认应收起"
    assert re.search(
        r'\.verdict-panel\[data-state="ready"\][^{]*\{[^}]*display:\s*block', css
    ), "ready 态未展开表格块"
    assert '.verdict-panel[data-state="loading"]' in css
    assert '.verdict-panel[data-state="empty"]' in css
    assert '.verdict-panel[data-state="error"]' in css
    for kind in ERROR_KINDS:
        assert f'[data-error-kind="{kind}"]' in css, f"错态分支缺样式：{kind}"


# --------------------------------------------------------------------------- 表格与令牌


def test_sticky_header_and_numeric_alignment():
    css = REPORT_CSS.read_text(encoding="utf-8")
    assert "position: sticky" in css, "表头未固定"
    assert "font-variant-numeric: tabular-nums" in css, "数值列未等宽对齐"
    assert "text-align: right" in css, "数值列未右对齐"
    assert "white-space: nowrap" in css, "长文本未截断处理"


def test_report_css_has_no_bare_hex():
    css = REPORT_CSS.read_text(encoding="utf-8")
    hits = HEX_RE.findall(css)
    assert not hits, f"组件样式层出现裸色值：{hits[:5]}"


def test_all_referenced_tokens_exist():
    """report.css 引用的每个 var(--…) 都必须在 tokens.css 里定义 —— 拼错会静默掉样式。"""
    css = REPORT_CSS.read_text(encoding="utf-8")
    tokens = TOKENS_CSS.read_text(encoding="utf-8")
    defined = set(re.findall(r"(--[a-z0-9-]+)\s*:", tokens))
    used = set(re.findall(r"var\((--[a-z0-9-]+)", css))
    missing = sorted(used - defined)
    assert not missing, f"引用了 tokens.css 中不存在的令牌：{missing}"


@pytest.mark.parametrize("name", ["report.html", "review.html"])
def test_template_classes_are_styled(name: str):
    """模板里用到的 class 必须在 report.css 或 tokens.css 里有对应规则，不能是死类名。"""
    html = (TEMPLATE_DIR / name).read_text(encoding="utf-8")
    css = REPORT_CSS.read_text(encoding="utf-8") + TOKENS_CSS.read_text(encoding="utf-8")
    classes = set()
    for match in re.finditer(r'class="([^"]+)"', html):
        classes.update(match.group(1).split())
    undefined = sorted(c for c in classes if f".{c}" not in css)
    assert not undefined, f"模板出现未定义样式类：{undefined}"


def test_report_css_no_px_font_size():
    css = REPORT_CSS.read_text(encoding="utf-8")
    assert not PX_FONT_RE.search(css), "字号必须走 rem 令牌"


def test_report_css_colors_all_reference_tokens():
    """颜色类声明必须全部引用 var(--…)，不能有裸值。"""
    css = REPORT_CSS.read_text(encoding="utf-8")
    offenders = []
    for match in COLOR_DECL_RE.finditer(css):
        value = match.group(1).strip()
        if "var(" not in value:
            offenders.append(value)
    assert not offenders, f"颜色声明未走令牌：{offenders[:5]}"


def test_report_css_sizes_all_reference_tokens():
    """字号 / 行高必须走令牌。"""
    css = REPORT_CSS.read_text(encoding="utf-8")
    offenders = []
    for match in SIZE_DECL_RE.finditer(css):
        value = match.group(1).strip()
        if "var(" not in value and not re.fullmatch(r"[\d.]+(rem|em|%)", value):
            offenders.append(value)
    assert not offenders, f"字号声明未走令牌：{offenders[:5]}"


def test_motion_budget_three_places_and_reduced_motion():
    """动效只用三处：行 hover 120ms / 展开箭头 180ms / 面板淡入 240ms，并留降级块。"""
    css = REPORT_CSS.read_text(encoding="utf-8")
    assert "var(--dur-1)" in css and "var(--dur-2)" in css and "var(--dur-3)" in css
    assert "prefers-reduced-motion" in css, "缺降级块"
    assert "var(--dur-4)" not in css, "本轮静态页不用 320ms 档"


@pytest.mark.parametrize("name", ["report.html", "review.html"])
def test_no_inline_style_attribute(name: str):
    html = (TEMPLATE_DIR / name).read_text(encoding="utf-8")
    assert not re.search(r"\sstyle\s*=", html), "模板出现裸内联样式"


@pytest.mark.parametrize("name", ["report.html", "review.html"])
def test_no_emoji_icon(name: str):
    html = (TEMPLATE_DIR / name).read_text(encoding="utf-8")
    hits = EMOJI_RE.findall(html)
    assert not hits, f"模板出现 emoji 图标：{hits[:5]}"
    assert "<svg" in html, "缺 Lucide 内联 SVG 图标"
    assert 'aria-hidden="true"' in html, "装饰性图标须标 aria-hidden"
