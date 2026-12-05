"""一次批处理运行的主路径。

投递目录 → 取数 → 规则集装载 → 逐条判定 → 落盘结论明细。

顺序就是院内的工作顺序：先把材料收齐（收件），再按规则集判（判定），
最后把可核对的结论写出来（交付）。判定在院内跑，原始清单不出院。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

from .adapters.file_drop import discover_inbox, read_charge_lines, read_settlement_list
from .config import Settings
from .engine.findings import Finding
from .engine.operators import RuleContext, get_operator
from .errors import IngestError
from .export.verdicts import write_verdicts_csv
from .models import ChargeLine, IngestIssue, SettlementList
from .ruleset.loader import RuleSet, load_ruleset


@dataclass
class RunResult:
    """一次运行的产出与统计。"""

    period: str
    settlement_count: int = 0
    charge_count: int = 0
    findings: list[Finding] = field(default_factory=list)
    issues: list[IngestIssue] = field(default_factory=list)
    output_path: Optional[Path] = None
    ruleset_version: str = ""
    rule_count: int = 0

    def count_by_verdict(self) -> dict[str, int]:
        counts: dict[str, int] = {}
        for finding in self.findings:
            counts[finding.verdict] = counts.get(finding.verdict, 0) + 1
        return counts


def _bind_settlement(
    charge: ChargeLine, lists_by_no: dict[str, list[SettlementList]]
) -> Optional[SettlementList]:
    """按清单号找到费用行所属的结算清单（同清单多诊断序号时取首条）。"""
    candidates = lists_by_no.get(charge.list_no) or []
    if not candidates:
        return None
    return min(candidates, key=lambda item: item.source_row)


def evaluate(
    ruleset: RuleSet,
    settlement_lists: list[SettlementList],
    charge_lines: list[ChargeLine],
) -> list[Finding]:
    """按规则集逐条判定费用行，返回结论列表。"""
    lists_by_no: dict[str, list[SettlementList]] = {}
    for item in settlement_lists:
        lists_by_no.setdefault(item.list_no, []).append(item)

    findings: list[Finding] = []
    for rule in ruleset.rules:
        operator = get_operator(rule.operator)
        for charge in charge_lines:
            ctx = RuleContext(
                charge_line=charge,
                settlement_list=_bind_settlement(charge, lists_by_no),
                lists_by_no=lists_by_no,
            )
            for result in operator(ctx, rule):
                finding = Finding(
                    rule_id=rule.id,
                    verdict=result.verdict,
                    basis_clause=rule.basis_clause,
                    basis_quote=rule.basis_quote,
                    basis_file=rule.basis_file,
                    list_no=charge.list_no,
                    charge_seq=charge.charge_seq,
                    charge_key=charge.charge_key,
                    fee_category_code=charge.fee_category_code,
                    fee_category_name=charge.fee_category_name,
                    amount=str(charge.amount) if charge.amount is not None else None,
                    summary=result.summary,
                    evidence_fields=dict(result.evidence),
                    confidence=result.confidence,
                    need_human_review=result.need_human_review,
                    source_row=charge.source_row,
                    source_file=charge.source_file,
                )
                if not finding.has_basis():
                    # 没有依据锚点的结论不进产物
                    continue
                findings.append(finding)
    findings.sort(key=lambda item: (item.list_no, item.charge_seq, item.rule_id))
    return findings


def run_period(settings: Settings) -> RunResult:
    """跑一个结算月：取数 → 判定 → 落盘。"""
    ruleset = load_ruleset(settings.ruleset_dir)

    inbox = discover_inbox(settings.inbox_dir)
    if inbox.settlement_path is None:
        raise IngestError(
            f"投递目录 {settings.inbox_dir} 里没有找到结算清单文件"
            "（文件名需含「结算清单」且为 .xlsx）。"
        )
    if inbox.charge_path is None:
        raise IngestError(
            f"投递目录 {settings.inbox_dir} 里没有找到医疗费用明细文件"
            "（文件名需含「费用明细」且为 .csv）。"
        )

    settlement_lists, list_issues = read_settlement_list(inbox.settlement_path)
    charge_lines, charge_issues = read_charge_lines(inbox.charge_path)

    findings = evaluate(ruleset, settlement_lists, charge_lines)

    output_path = settings.out_dir / settings.period / "verdicts.csv"
    write_verdicts_csv(findings, output_path)

    return RunResult(
        period=settings.period,
        settlement_count=len(settlement_lists),
        charge_count=len(charge_lines),
        findings=findings,
        issues=list(list_issues) + list(charge_issues),
        output_path=output_path,
        ruleset_version=ruleset.version,
        rule_count=len(ruleset.rules),
    )
