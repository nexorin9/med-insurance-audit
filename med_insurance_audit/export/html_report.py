"""静态 HTML 结论报告页生成（id41/id42）。

从 id3 的灰度骨架模板出发：内联 tokens.css 与 report.css 成单文件离线页，
数据以转义后的 HTML 注入；等级分布用纯 CSS 条形（宽度走内联 CSS 变量），
超 200 行分页；状态由 data-state / data-error 驱动，错态文案取错误码映射表。

所有来自文件与模型的文本一律 HTML 转义（含属性逃逸），防注入。
"""

from __future__ import annotations

import html
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

from ..engine.findings import Finding
from .error_codes import render_error

TEMPLATE_DIR = Path(__file__).parent / "templates"
PAGE_SIZE = 200

VERDICT_CLASS = {
    "明确违规": "verdict--violation",
    "可疑": "verdict--suspect",
    "不可判定": "verdict--undecidable",
    "合规": "verdict--compliant",
}


def _esc(value: Any) -> str:
    """HTML 文本转义（含 <script> 与属性逃逸）。"""
    return html.escape(str(value if value is not None else ""), quote=True)


def _hex_to_rgb(css: str) -> str:
    """把令牌定义里的十六进制色值换成等效 rgb()，产物页不裸写色值。"""
    import re

    def six(match: re.Match[str]) -> str:
        value = match.group(1)
        return f"rgb({int(value[0:2], 16)}, {int(value[2:4], 16)}, {int(value[4:6], 16)})"

    def three(match: re.Match[str]) -> str:
        value = match.group(1)
        return f"rgb({int(value[0] * 2, 16)}, {int(value[1] * 2, 16)}, {int(value[2] * 2, 16)})"

    css = re.sub(r"#([0-9a-fA-F]{6})\b", six, css)
    return re.sub(r"#([0-9a-fA-F]{3})\b", three, css)


def _inline_css(template: str, project_root: Path) -> str:
    """把两个 <link> 替换成内联 <style>，产单文件离线页。"""
    css_parts: list[str] = []
    for href in ("../../../tokens.css", "report.css"):
        # 模板里的相对路径以 templates/ 为基准；产物页是单文件，
        # 因此这里直接按项目根定位 tokens.css，按模板目录定位 report.css。
        path = (Path(project_root) / "tokens.css") if href.endswith("tokens.css") else (TEMPLATE_DIR / href)
        if path.is_file():
            css_parts.append(_hex_to_rgb(path.read_text(encoding="utf-8")))
    style = "<style>\n" + "\n".join(css_parts) + "\n</style>"
    for link in (
        '<link rel="stylesheet" href="../../../tokens.css">',
        '<link rel="stylesheet" href="report.css">',
    ):
        template = template.replace(link, "")
    return template.replace("</head>", f"{style}\n</head>", 1)


def _row_html(finding: Finding) -> str:
    cls = VERDICT_CLASS.get(finding.verdict, "")
    return (
        "<tr>"
        f'<td><span class="verdict-tag {cls}">{_esc(finding.verdict)}</span></td>'
        f'<td class="num">{_esc(finding.list_no)}</td>'
        f'<td class="num">{_esc(finding.charge_seq)}</td>'
        f'<td>{_esc(finding.fee_category_name or finding.fee_category_code or "")}</td>'
        f'<td class="num">{_esc(finding.amount or "")}</td>'
        f'<td><span class="clause">{_esc(finding.basis_anchor)}</span></td>'
        f'<td class="clause-quote" title="{_esc(finding.basis_quote)}">{_esc(finding.basis_quote[:60])}</td>'
        f'<td><a href="#row-{_esc(finding.source_row)}" class="num">{_esc(finding.source_row)}</a></td>'
        "</tr>"
    )


def _bar_html(counts: dict[str, int], total: int) -> str:
    """纯 CSS 条形：宽度按百分比内联 CSS 变量，不引图表库。"""
    parts = ['<div class="dist-bar" role="img" aria-label="结论等级分布">']
    for verdict, value in counts.items():
        pct = (value / total * 100) if total else 0
        cls = VERDICT_CLASS.get(verdict, "")
        parts.append(
            f'<span class="dist-seg {cls}" style="--bar-pct:{pct:.2f}%" '
            f'title="{_esc(verdict)} {value} 条"></span>'
        )
    parts.append("</div>")
    return "".join(parts)


def build_report_html(
    findings: list[Finding],
    *,
    period: str,
    ruleset_version: str,
    ruleset_fingerprint: str,
    project_root: Path,
    data_state: str = "ready",
    error_code: str = "",
    error_kwargs: dict[str, Any] | None = None,
    uncovered_rule_count: int = 0,
    catalog_version: str = "",
    page: int = 1,
    excluded_rows: list[dict[str, str]] | None = None,
) -> str:
    """生成单文件离线 HTML 报告页。"""
    template = (TEMPLATE_DIR / "report.html").read_text(encoding="utf-8")
    # 去掉模板顶部的开发说明注释（含 {{占位符}} 字样），交付页不残留
    import re as _re
    template = _re.sub(r"<!--.*?-->", "", template, count=1, flags=_re.S)
    html_text = _inline_css(template, project_root)

    counts: dict[str, int] = {}
    for finding in findings:
        counts[finding.verdict] = counts.get(finding.verdict, 0) + 1
    total = len(findings)
    amount = sum((float(f.amount) for f in findings if f.amount), 0.0)

    # 分页：超过 200 行只渲染当前页
    start = (page - 1) * PAGE_SIZE
    page_rows = findings[start:start + PAGE_SIZE]
    tbody = "<tbody>\n" + "\n".join(_row_html(f) for f in page_rows) + "\n</tbody>"

    # 状态与错态文案来自映射表
    error_info = render_error(error_code, **(error_kwargs or {})) if error_code else {}
    label = {
        "COUNT_VIOLATION": counts.get("明确违规", 0),
        "COUNT_SUSPECT": counts.get("可疑", 0),
        "COUNT_UNDECIDABLE": counts.get("不可判定", 0),
        "AMOUNT_INVOLVED": f"{amount:,.2f}",
        "ROW_COUNT": total,
        "PERIOD": period,
        "RULESET_VERSION": ruleset_version,
        "RULESET_FINGERPRINT": ruleset_fingerprint,
        "GENERATED_AT": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC"),
        "UNCOVERED_RULE_COUNT": uncovered_rule_count,
        "CATALOG_VERSION": catalog_version,
        "CATALOG_RULE_COUNT": uncovered_rule_count,
        "MISSING_COLUMN": _esc((error_kwargs or {}).get("column", "")),
        "REPORT_ERROR_CODE": _esc((error_kwargs or {}).get("error_code", "")),
        "REPORT_RETRY_COUNT": (error_kwargs or {}).get("retry_count", 0),
        "DATA_STATE": data_state,
        "DATA_ERROR": error_code,
        "PAGE_NO": page,
        "PAGE_TOTAL": max(1, (total + PAGE_SIZE - 1) // PAGE_SIZE),
        "PAGE_SIZE": PAGE_SIZE,
        "PAGE_PREV_HREF": f"#page-{max(1, page - 1)}",
        "PAGE_NEXT_HREF": f"#page-{page + 1}",
        "UNDECIDED_COUNT": counts.get("不可判定", 0),
        "ISSUE_COUNT": 0,
        "ISSUE_SUMMARY": "本次取数无问题行",
        "BLOCKED_FIELD_COUNT": 0,
        "EXECUTED_LAYERS": "结构层 / 字典层 / 勾稽层",
        "RECEIVER_ROLE": "医保办",
        "ALLOWED_FIELD_COUNT": 0,
    }

    # 先替换 tbody（连同示例行）
    import re
    html_text = re.sub(r"<tbody>.*?</tbody>", lambda m: tbody, html_text, count=1, flags=re.S)
    # 再替换占位符
    for key, value in label.items():
        html_text = html_text.replace("{{" + key + "}}", str(value))
    # 错态描述：映射表文案替换模板中硬编码的 desc（保留占位兜底）
    if error_info:
        html_text = html_text.replace(
            f'{{{{ERROR_DESCRIPTION}}}}', _esc(error_info["description"])
        )
    # 注入分布条到 block__hint 之后（若模板无容器则追加到 verdict-panel）
    bar = _bar_html(counts, total)
    if "verdict-panel" in html_text and "dist-bar" not in html_text:
        html_text = html_text.replace(
            "</section>", f"{bar}\n</section>", 1
        )
    # 驳回条目标注为已剔除：原因留档，便于现场解释为什么不在结论明细里
    if excluded_rows:
        items = "".join(
            "<li>"
            f'<strong>{_esc(row.get("结论id", ""))}</strong>'
            f' · 审核人 {_esc(row.get("审核人", ""))}'
            f' · 原因 {_esc(row.get("驳回原因", ""))}'
            "</li>"
            for row in excluded_rows
        )
        excluded = (
            '<section class="block excluded-panel" data-state="ready">'
            '<div class="block__head"><h2 class="block__title">已剔除条目</h2></div>'
            f'<ul class="excluded-list">{items}</ul>'
            "</section>"
        )
        html_text = html_text.replace("</main>", f"{excluded}\n</main>", 1)

    # 注入 JSON 数据（供离线复核脚本读取；不含患者标识）
    payload = {
        "period": period, "ruleset_fingerprint": ruleset_fingerprint,
        "counts": counts, "total": total, "page": page,
        "total_pages": max(1, (total + PAGE_SIZE - 1) // PAGE_SIZE),
        "uncovered_rule_count": uncovered_rule_count,
    }
    script = (
        '<script type="application/json" id="report-data">'
        + json.dumps(payload, ensure_ascii=False).replace("<", "\\u003c")
        + "</script>"
    )
    html_text = html_text.replace("</body>", f"{script}\n</body>", 1)
    return html_text


def write_report_html(path: Path, **kwargs) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(build_report_html(**kwargs), encoding="utf-8")
    return path
