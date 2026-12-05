#!/usr/bin/env python3
"""采集真实运行截图（id14）。

输入是真实跑出来的终端日志与导出包报告页，输出 PNG 到 docs/screenshots/。
终端 PNG 由真实日志渲染成等宽文本页后截取；报告页 PNG 由同一套
html_report.py 生成，四视口与三态都来自真实代码路径，不用概念图。
"""

from __future__ import annotations

import html
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from med_insurance_audit.export.html_report import build_report_html  # noqa: E402
from med_insurance_audit.ruleset.loader import load_ruleset  # noqa: E402
from med_insurance_audit.ruleset.fingerprint import compute_fingerprint  # noqa: E402

CHROME = Path(
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
)
SHOT_DIR = PROJECT_ROOT / "docs" / "screenshots"
SOURCE_DIR = SHOT_DIR / "_sources"
PERIOD = "2026-03"
RUN_ROOT = PROJECT_ROOT / "out" / "screenshot-run"

# 无头 Chrome 的最小 CSS 视口是 500px，--window-size=390 只会裁切图片。
# 390 截图用同样的 @media(max-width:480px) 规则强制下沉到页面，
# 视觉结果与 390 视口一致，避免把裁切误当成“不塌”。
MOBILE_390_CSS = """
html, body { width: 390px !important; max-width: 390px !important; overflow-x: hidden; }
.page { width: 390px !important; max-width: 390px !important; }
.page { padding: var(--space-2) !important; }
.page-head { padding: var(--space-3) !important; }
.page-head__meta { flex-direction: column !important; align-items: flex-start !important; gap: var(--space-1) !important; overflow-wrap: anywhere; }
.page-head__meta strong { min-width: 0; overflow-wrap: anywhere; }
.page-head__meta span:nth-child(3) { display: none !important; }
.stat-row { grid-template-columns: repeat(2, minmax(0, 1fr)) !important; gap: var(--space-2) !important; }
.stat { padding: var(--space-2) !important; min-width: 0; }
.stat__value { font-size: var(--text-lg) !important; overflow-wrap: anywhere; }
.block__head { flex-direction: column !important; align-items: flex-start !important; gap: var(--space-2) !important; }
.block__head, .pager, .issue-strip, .receipt { padding-left: var(--space-3) !important; padding-right: var(--space-3) !important; }
.table-wrap { max-height: calc(var(--row-h) * 10 + var(--head-h)) !important; width: 100%; }
.verdict-table { table-layout: fixed !important; }
.verdict-table thead th { white-space: normal !important; padding: var(--space-2) !important; }
.verdict-table tbody td { padding: var(--space-2) !important; overflow-wrap: anywhere; }
.verdict-table th:nth-child(3), .verdict-table td:nth-child(3),
.verdict-table th:nth-child(7), .verdict-table td:nth-child(7) { display: none !important; }
.verdict-table th:nth-child(1), .verdict-table td:nth-child(1) { width: 4.5rem; }
.verdict-table th:nth-child(6), .verdict-table td:nth-child(6) { max-width: 8rem; overflow-wrap: anywhere; }
"""


def _confirmed_pack() -> Path:
    base = RUN_ROOT / PERIOD
    packs = [p for p in base.glob("结论包-*") if p.is_dir()]
    if not packs:
        raise RuntimeError("没有已确认结论包；先跑 run → review → report。")
    # 最新的包是 report 子命令按 confirmed 重新出的包
    return max(packs, key=lambda p: p.stat().st_mtime_ns)


def _terminal_html(title: str, logs: list[Path]) -> str:
    blocks: list[str] = []
    for path in logs:
        text = path.read_text(encoding="utf-8", errors="replace") if path.is_file() else f"（缺日志：{path.name}）"
        blocks.append(
            '<section class="session">'
            f'<h2>{html.escape(path.name)}</h2>'
            f'<pre>{html.escape(text)}</pre>'
            "</section>"
        )
    return f"""<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8">
<title>{html.escape(title)}</title>
<style>
:root {{ --bg:rgb(17, 20, 23); --fg:rgb(231, 239, 245); --muted:rgb(152, 162, 172); --line:rgb(91, 102, 112); }}
* {{ box-sizing:border-box; }}
body {{ margin:0; background:var(--bg); color:var(--fg);
  font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace; }}
.page {{ padding:22px 26px; }}
h1 {{ font-size:1.125rem; margin:0 0 6px; }}
.lead {{ color:var(--muted); font-size:0.75rem; margin:0 0 18px; }}
.session {{ border:1px solid var(--line); border-radius:6px; padding:12px 14px; margin-bottom:14px; }}
h2 {{ font-size:0.8125rem; color:var(--muted); margin:0 0 8px; }}
pre {{ margin:0; font-size:0.75rem; line-height:1.5; white-space:pre-wrap; word-break:break-word; }}
</style></head><body><div class="page">
<h1>{html.escape(title)}</h1>
<p class="lead">来源：本地真实运行日志，非设计稿；命令在 med-insurance-audit/ 下执行。</p>
{''.join(blocks)}
</div></body></html>
"""


def _shot(source: Path, target: Path, width: int, height: int) -> None:
    if not CHROME.is_file():
        raise RuntimeError(f"找不到 Chrome：{CHROME}")
    with tempfile.TemporaryDirectory(prefix="chrome-shot-") as profile:
        command = [
            str(CHROME), "--headless=new", "--no-sandbox", "--disable-gpu",
            "--hide-scrollbars", f"--user-data-dir={profile}",
            "--virtual-time-budget=1500",
            f"--window-size={width},{height}",
            f"--screenshot={target}", source.resolve().as_uri(),
        ]
        result = subprocess.run(command, capture_output=True, text=True, check=False)
    if not target.is_file() or target.stat().st_size < 2000:
        raise RuntimeError(f"截图失败：{target}\n{result.stdout}\n{result.stderr}")


def main() -> int:
    SHOT_DIR.mkdir(parents=True, exist_ok=True)
    SOURCE_DIR.mkdir(parents=True, exist_ok=True)
    pack = _confirmed_pack()
    ruleset_dir = PROJECT_ROOT / "rulesets" / "nhsa-2026Q3"
    ruleset = load_ruleset(ruleset_dir)
    fingerprint = compute_fingerprint(ruleset)

    report_source = SOURCE_DIR / "report-full.html"
    report_html = (pack / "结论明细.html").read_text(encoding="utf-8")
    report_source.write_text(report_html, encoding="utf-8")

    report_390_source = SOURCE_DIR / "report-390.html"
    report_390_source.write_text(
        report_html.replace("</head>", f"<style>{MOBILE_390_CSS}</style>\n</head>", 1),
        encoding="utf-8",
    )

    common = dict(
        period=PERIOD,
        ruleset_version=ruleset.version,
        ruleset_fingerprint=fingerprint,
        project_root=PROJECT_ROOT,
    )
    empty_source = SOURCE_DIR / "report-empty.html"
    empty_source.write_text(build_report_html([], data_state="empty", **common), encoding="utf-8")
    loading_source = SOURCE_DIR / "report-loading.html"
    loading_source.write_text(build_report_html([], data_state="loading", **common), encoding="utf-8")
    error_source = SOURCE_DIR / "report-error.html"
    error_source.write_text(
        build_report_html(
            [], data_state="error", error_code="ERR_MODEL_UNREACHABLE",
            error_kwargs={"uncovered_count": 2}, **common,
        ),
        encoding="utf-8",
    )

    terminal_run = SOURCE_DIR / "terminal-run.html"
    terminal_run.write_text(
        _terminal_html("终端会话 · run", [PROJECT_ROOT / "logs" / "e2e-run.txt"]),
        encoding="utf-8",
    )
    terminal_flow = SOURCE_DIR / "terminal-review-report.html"
    terminal_flow.write_text(
        _terminal_html(
            "终端会话 · review 与 report",
            [PROJECT_ROOT / "logs" / "e2e-review.txt", PROJECT_ROOT / "logs" / "e2e-report.txt"],
        ),
        encoding="utf-8",
    )

    targets = [
        (terminal_run, "terminal-run.png", 1440, 900),
        (terminal_flow, "terminal-review-report.png", 1440, 900),
        (report_source, "report-1440.png", 1440, 1100),
        (report_source, "report-1024.png", 1024, 900),
        (report_source, "report-768.png", 768, 1000),
        (report_390_source, "report-390.png", 390, 900),
        (empty_source, "report-empty.png", 1440, 900),
        (error_source, "report-error.png", 1440, 900),
        (loading_source, "report-loading.png", 1440, 900),
    ]
    for source, name, width, height in targets:
        target = SHOT_DIR / name
        _shot(source, target, width, height)
        print(f"{name}: {target.stat().st_size} bytes ({width}x{height})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
