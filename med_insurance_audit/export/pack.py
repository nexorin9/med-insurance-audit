"""导出包组装（id39）：七类产物 + export_error.txt 不静默。

一次跑完产出 out/<period>/结论包/ 下七类产物。原子性：先写临时目录，
全部成功后再改名落最终目录；中途失败删临时目录并落 export_error.txt，
不产半成品包。包内只放授权放行后的字段，患者标识不落盘。
"""

from __future__ import annotations

import shutil
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ..delivery.receipt import write_receipt
from ..engine.findings import Finding
from ..errors import ReportError
from .html_report import write_report_html
from .idempotency import PackageState
from .tables import write_review_table, write_verdict_table

ARTIFACTS = (
    "结论明细.csv", "结论明细.html", "复核表.csv", "回执.json",
    "未判定项.csv", "model_calls.jsonl", "规则集指纹.json",
)


@dataclass
class PackContext:
    period: str
    ruleset_version: str
    ruleset_fingerprint: str
    project_root: Path
    findings: list[Finding]
    undecidable: list[dict[str, Any]] = field(default_factory=list)
    receipt: dict[str, Any] | None = None
    model_calls: list[str] = field(default_factory=list)
    uncovered_rule_count: int = 0
    catalog_version: str = ""


def _write_undecidable(path: Path, rows: list[dict[str, Any]]) -> int:
    import csv
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["清单号", "收费序号", "规则id", "原因", "原始行号"])
        for row in rows:
            writer.writerow([
                row.get("list_no", ""), row.get("charge_seq", ""), row.get("rule_id", ""),
                row.get("reason", ""), row.get("source_row", ""),
            ])
    return len(rows)


def assemble_pack(ctx: PackContext, state: PackageState) -> Path:
    """组装七类产物到临时目录，成功后原子改名到目标目录。"""
    if state.exists:
        return state.directory  # 幂等：已存在，不覆盖

    target = state.directory
    tmp = target.with_name(target.name + ".__tmp__")
    if tmp.exists():
        shutil.rmtree(tmp)
    tmp.mkdir(parents=True)

    try:
        write_verdict_table(ctx.findings, tmp / "结论明细.csv")
        write_report_html(
            tmp / "结论明细.html",
            findings=ctx.findings, period=ctx.period,
            ruleset_version=ctx.ruleset_version,
            ruleset_fingerprint=ctx.ruleset_fingerprint,
            project_root=ctx.project_root,
            uncovered_rule_count=ctx.uncovered_rule_count,
            catalog_version=ctx.catalog_version,
        )
        write_review_table(ctx.findings, tmp / "复核表.csv")
        write_receipt(ctx.receipt or {}, tmp / "回执.json")
        _write_undecidable(tmp / "未判定项.csv", ctx.undecidable)
        (tmp / "model_calls.jsonl").write_text("\n".join(ctx.model_calls) + ("\n" if ctx.model_calls else ""), encoding="utf-8")
        import json
        (tmp / "规则集指纹.json").write_text(
            json.dumps({"version": ctx.ruleset_version, "fingerprint": ctx.ruleset_fingerprint},
                       ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        # 七类产物齐全后原子改名
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp.rename(target)
    except Exception as exc:
        # 失败：清理临时目录，落 export_error.txt，不产半成品
        shutil.rmtree(tmp, ignore_errors=True)
        err_path = target.parent / "export_error.txt"
        err_path.parent.mkdir(parents=True, exist_ok=True)
        err_path.write_text(f"导出失败：{type(exc).__name__}: {exc}\n", encoding="utf-8")
        raise ReportError(f"导出失败：{exc}") from exc

    return target


def verify_pack(directory: Path) -> tuple[bool, list[str]]:
    """核验七类产物齐全，并全文扫描无患者标识列。"""
    missing = [name for name in ARTIFACTS if not (directory / name).is_file()]
    phi_columns = ("姓名", "证件号", "身份证号", "住院号", "患者姓名")
    leaked: list[str] = []
    for path in directory.glob("*.csv"):
        text = path.read_text(encoding="utf-8-sig", errors="ignore")
        for col in phi_columns:
            if col in text.split("\n", 1)[0]:
                leaked.append(f"{path.name} 含患者标识列 {col}")
    return (not missing and not leaked), missing + leaked
