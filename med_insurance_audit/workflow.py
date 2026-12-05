"""批处理工作流装配（id43-id47）。

run 出待复核包；review 读回复核表写 confirmed；report 只导已确认条目；
report-to-platform 带幂等键上报并记回执。状态库存院内，不随包带走。
"""

from __future__ import annotations

import csv
import json
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Mapping

from .delivery.receipt import ReceiptBuilder
from .engine.findings import Finding
from .errors import AuditError, FindingError
from .export.idempotency import PackageState, plan_package, review_fingerprint
from .export.pack import PackContext, assemble_pack
from .export.tables import REVIEW_COLUMNS, verdict_id
from .runner import RunResult
from .ruleset.fingerprint import compute_fingerprint
from .ruleset.loader import load_ruleset
from .state.machine import PENDING_REPORT, State, assert_transition
from .state.review import ReviewResult, apply_review, require_confirmed
from .state.store import StateStore


class WorkflowError(AuditError):
    """工作流前置条件不满足。"""

    exit_code = 3


@dataclass
class ReportPackResult:
    pack_dir: Path
    findings: list[Finding]
    rejected_rows: list[dict[str, str]]
    stats: dict[str, int | str] = field(default_factory=dict)


def state_db_path(out_root: str | Path, period: str) -> Path:
    return Path(out_root) / period / "state.sqlite3"


def open_state(out_root: str | Path, period: str) -> StateStore:
    return StateStore(state_db_path(out_root, period))


def latest_pack(out_root: str | Path, period: str) -> Path | None:
    """取该结算月最近生成的结论包目录。"""
    base = Path(out_root) / period
    if not base.is_dir():
        return None
    candidates = [p for p in base.glob("结论包-*") if p.is_dir()]
    if not candidates:
        return None
    return max(candidates, key=lambda p: p.stat().st_mtime_ns)


def _fingerprint_of_pack(pack_dir: Path) -> str:
    path = pack_dir / "规则集指纹.json"
    if not path.is_file():
        raise WorkflowError(f"结论包 {pack_dir} 缺 规则集指纹.json，不能继续闭环。")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except ValueError as exc:
        raise WorkflowError(f"结论包 {pack_dir} 的 规则集指纹.json 不是合法 JSON：{exc}") from exc
    return str(data.get("fingerprint", ""))


def _split_anchor(anchor: str, basis_file: str) -> str:
    prefix = f"{basis_file} "
    return anchor[len(prefix):] if anchor.startswith(prefix) else anchor


def read_pack_findings(pack_dir: Path) -> list[Finding]:
    """从结论明细.csv 读回 Finding；CSV 只含放行字段，不含患者标识。"""
    path = pack_dir / "结论明细.csv"
    if not path.is_file():
        raise WorkflowError(f"结论包 {pack_dir} 缺 结论明细.csv。")
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        rows = list(csv.DictReader(handle))
    findings: list[Finding] = []
    for row in rows:
        anchor = row.get("条款锚点", "")
        basis_file = _split_anchor(anchor, "").split(" ", 1)[0] if anchor else ""
        findings.append(
            Finding(
                rule_id=row.get("规则id", ""),
                verdict=row.get("结论等级", ""),
                basis_clause=_split_anchor(anchor, basis_file),
                basis_quote=row.get("原文摘录", ""),
                basis_file=basis_file,
                list_no=row.get("清单号", ""),
                charge_seq=row.get("收费序号", ""),
                charge_key="",
                fee_category_code=row.get("费用类别码", "") or None,
                amount=row.get("金额", "") or None,
                source_row=int(row.get("原始行号", "0") or 0),
            )
        )
    return findings


def _register_states(
    store: StateStore,
    findings: Iterable[Finding],
    period: str,
    *,
    package_key: str,
) -> None:
    for finding in findings:
        cid = verdict_id(finding)
        before = store.state_of(cid)
        if before is None:
            store.register(cid, period, package_key=package_key)
            store.transition(cid, State.REVIEWED, actor="run")
            store.transition(cid, State.RULED, actor="run")
        elif before is State.PENDING:
            store.transition(cid, State.REVIEWED, actor="run")
            store.transition(cid, State.RULED, actor="run")
        elif before is State.REVIEWED:
            store.transition(cid, State.RULED, actor="run")


def build_draft_pack(
    result: RunResult,
    *,
    out_root: str | Path,
    project_root: str | Path,
    ruleset_fingerprint: str,
) -> Path:
    """run 出包：登记状态并组装待复核包；同键已存在则不覆盖。"""
    out = Path(out_root)
    review_csv: Path | None = None
    state = plan_package(out, result.period, ruleset_fingerprint, review_csv)
    with open_state(out, result.period) as store:
        _register_states(store, result.findings, result.period, package_key=state.package_key)
        ctx = PackContext(
            period=result.period,
            ruleset_version=result.ruleset_version,
            ruleset_fingerprint=ruleset_fingerprint,
            project_root=Path(project_root),
            findings=result.findings,
        )
        directory = assemble_pack(ctx, state)
        store.save_snapshot(
            state.package_key, result.period, path=directory,
            state=State.RULED, review_fingerprint="no-review",
        )
    return directory


def apply_review_pack(
    *,
    out_root: str | Path,
    period: str,
    review_csv: str | Path | None = None,
    pack_dir: str | Path | None = None,
) -> ReviewResult:
    """review 子命令：读回复核表并把结果写进状态库。"""
    from .state.review import read_review_table

    out = Path(out_root)
    target = Path(pack_dir) if pack_dir else latest_pack(out, period)
    if target is None:
        raise WorkflowError(
            f"结算月 {period} 没有结论包；先跑 run --period {period} 生成 复核表.csv。"
        )
    csv_path = Path(review_csv) if review_csv else target / "复核表.csv"
    result = read_review_table(csv_path)
    with open_state(out, period) as store:
        # 兜底登记：包内存在但状态库缺失时先补登，避免现场库被误删后无法复核
        for finding in read_pack_findings(target):
            cid = verdict_id(finding)
            if store.state_of(cid) is None:
                store.register(cid, period, package_key=_fingerprint_of_pack(target))
                store.transition(cid, State.REVIEWED, actor="review-recover")
                store.transition(cid, State.RULED, actor="review-recover")
        apply_review(store, result)
    return result


def build_confirmed_pack(
    *,
    out_root: str | Path,
    period: str,
    ruleset_fingerprint: str,
    project_root: str | Path,
    review_csv: str | Path | None = None,
    pack_dir: str | Path | None = None,
) -> ReportPackResult:
    """report 子命令：只导出 confirmed 条目，驳回条目留原因并标注已剔除。"""
    out = Path(out_root)
    source = Path(pack_dir) if pack_dir else latest_pack(out, period)
    if source is None:
        raise WorkflowError(f"结算月 {period} 没有结论包；先跑 run。")

    review_path = Path(review_csv) if review_csv else source / "复核表.csv"
    if not review_path.is_file():
        raise WorkflowError(
            f"复核表不存在：{review_path}；先跑 review 让它落盘。"
        )
    with open_state(out, period) as store:
        confirmed = require_confirmed(store, period)
        confirmed_ids = {row["id"] for row in confirmed}
        rejected = store.rejected(period)

    all_findings = read_pack_findings(source)
    selected = [f for f in all_findings if verdict_id(f) in confirmed_ids]
    if not selected:
        raise FindingError(
            f"结算月 {period} 的 confirmed 记录在结论明细里没有匹配行；"
            "检查复核表的「结论id」是否与 结论明细.csv 一致。"
        )
    excluded_rows = [
        {
            "结论id": row["id"],
            "审核人": row["reviewer"],
            "驳回原因": row["reason"],
        }
        for row in rejected
    ]

    counts = {level: 0 for level in ("明确违规", "可疑", "不可判定")}
    for finding in selected:
        if finding.verdict in counts:
            counts[finding.verdict] += 1
    reviewer = confirmed[0]["reviewer"] if confirmed else ""
    fp = review_fingerprint(review_path)
    review_stats = {
        "结论条数": len(selected),
        "确认条数": len(confirmed),
        "驳回条数": len(rejected),
        "复核人": reviewer,
        "复核表指纹": fp,
    }
    receipt = ReceiptBuilder(
        period=period,
        ruleset_version=ruleset_fingerprint[:12],
        ruleset_fingerprint=ruleset_fingerprint,
        reviewer=reviewer,
        recipient_role="医保平台",
        allowed_fields=["清单号", "收费序号", "费用类别码", "金额", "规则id", "结论等级", "条款锚点"],
        denied_fields=["患者姓名", "证件号", "住院号"],
        denial_basis=["患者标识默认拒", "授权命中不到即拒"],
        uncovered_rule_count=0,
        executed_layers=["结构层", "字典层", "勾稽层", "人工复核"],
        total_charges=len(all_findings),
        finding_count=len(selected),
        undecidable_count=counts["不可判定"],
        report_status="unreported",
    ).build()

    state = plan_package(out, period, ruleset_fingerprint, review_path)
    ctx = PackContext(
        period=period,
        ruleset_version=ruleset_fingerprint[:12],
        ruleset_fingerprint=ruleset_fingerprint,
        project_root=Path(project_root),
        findings=selected,
        receipt=receipt,
    )
    pack_dir = assemble_pack(ctx, state)
    # 已剔除条目要写进本次报告的 HTML；包幂等时不覆盖旧包，
    # 因此只在新建包时注入，既有包保持字节不变。
    if excluded_rows and not state.exists:
        from .export.html_report import write_report_html

        write_report_html(
            pack_dir / "结论明细.html",
            findings=selected,
            period=period,
            ruleset_version=ruleset_fingerprint[:12],
            ruleset_fingerprint=ruleset_fingerprint,
            project_root=Path(project_root),
            excluded_rows=excluded_rows,
        )
    with open_state(out, period) as store:
        store.save_snapshot(
            state.package_key, period, path=pack_dir,
            state=State.CONFIRMED, review_fingerprint=fp,
        )
    return ReportPackResult(
        pack_dir=pack_dir,
        findings=selected,
        rejected_rows=excluded_rows,
        stats={**review_stats, "结论计数": ",".join(f"{k}={v}" for k, v in counts.items())},
    )


def verify_ruleset_fingerprint(
    pack_dir: Path,
    ruleset_dir: str | Path,
) -> tuple[str, str]:
    """核对包内指纹与当前规则集；返回（指纹, 版本）。"""
    ruleset = load_ruleset(Path(ruleset_dir))
    current = compute_fingerprint(ruleset)
    packed = _fingerprint_of_pack(pack_dir)
    if packed and packed != current:
        raise WorkflowError(
            f"规则集指纹不一致：结论包 {packed}，当前规则集 {current}；"
            "请用同版规则集重跑 report 后再上报。"
        )
    return (current, ruleset.version)


def report_receipt_path(out_root: str | Path, period: str) -> Path:
    return Path(out_root) / period / "上报回执.json"


def pending_report_path(out_root: str | Path, period: str) -> Path:
    return Path(out_root) / period / "pending_report.json"


def mark_reported(
    *,
    out_root: str | Path,
    period: str,
    findings: list[Finding],
    report_result: Mapping[str, Any],
) -> None:
    """上报成功后推进 confirmed→reported，并清掉 pending_report 标记。"""
    from .outbound.nhsa_client import write_report_receipt

    with open_state(out_root, period) as store:
        for finding in findings:
            cid = verdict_id(finding)
            if store.state_of(cid) is State.CONFIRMED:
                store.transition(cid, State.REPORTED, actor="report-to-platform")
    write_report_receipt(report_receipt_path(out_root, period), dict(report_result))
    marker = pending_report_path(out_root, period)
    if marker.is_file():
        marker.unlink()


def mark_unreported(
    *,
    out_root: str | Path,
    period: str,
    error_code: str,
    error: str,
    idempotency_key: str,
) -> Path:
    """失败不静默：回执标 unreported，另落 pending_report 供幂等补报。"""
    from .outbound.nhsa_client import write_unreported_receipt

    write_unreported_receipt(
        report_receipt_path(out_root, period),
        period=period, error_code=error_code, error=error,
    )
    marker = pending_report_path(out_root, period)
    marker.parent.mkdir(parents=True, exist_ok=True)
    marker.write_text(
        json.dumps(
            {
                "状态": PENDING_REPORT,
                "结算月": period,
                "幂等键": idempotency_key,
                "错误码": error_code,
                "错误": error[:500],
                "时间": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                "补报命令": (
                    f"python -m med_insurance_audit report-to-platform "
                    f"--period {period} --out {out_root} --ruleset <规则集目录>"
                ),
            },
            ensure_ascii=False, indent=2,
        ) + "\n",
        encoding="utf-8",
    )
    return marker


def assert_reportable(
    *,
    out_root: str | Path,
    period: str,
    ruleset_dir: str | Path,
    pack_dir: str | Path | None = None,
) -> tuple[Path, list[Finding], dict[str, str]]:
    """上报前置：confirmed 记录、规则集指纹、逐条结论摘要一次校验完。"""
    source = Path(pack_dir) if pack_dir else latest_pack(out_root, period)
    if source is None:
        raise WorkflowError(f"结算月 {period} 没有结论包；先跑 run 与 review。")
    fingerprint, _version = verify_ruleset_fingerprint(source, ruleset_dir)
    with open_state(out_root, period) as store:
        confirmed = require_confirmed(store, period)
    findings = read_pack_findings(source)
    ids = {row["id"] for row in confirmed}
    selected = [f for f in findings if verdict_id(f) in ids]
    if not selected:
        raise FindingError(
            f"结算月 {period} 的 confirmed 记录在结论明细里没有匹配行，拒绝上报。"
        )
    reviewer = confirmed[0]["reviewer"] if confirmed else ""
    stats = {
        "结论条数": str(len(selected)),
        "确认条数": str(len(confirmed)),
        "驳回条数": "0",
        "复核人": reviewer,
        "复核表指纹": review_fingerprint(source / "复核表.csv"),
    }
    return source, selected, {**stats, "规则集指纹": fingerprint}


def assert_transition_ready(period: str, *, actor: str) -> None:
    """显式校验 confirmed→reported 可用，便于提前报出当前与目标状态。"""
    assert_transition(State.CONFIRMED, State.REPORTED)
