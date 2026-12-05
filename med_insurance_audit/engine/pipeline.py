"""判定内核 · 四层编排（id34）：结构 / 字典 / 勾稽 / 语义合并去重与定优先级。

- 同一费用行同一规则只留一条；
- 结论等级取最高（明确违规 > 可疑 > 不可判定）；同一行命中多条规则保留全部
  条目，但对外只给一个最高等级；
- 不可判定不覆盖更高等级结论，但要保留原因；
- 缺依据锚点的结论不进产物，改为落未判定项并记原因；
- 输出顺序确定：按清单号 + 收费序号排序。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Iterable

from ..models import ChargeLine, SettlementList
from .findings import (
    VERDICT_COMPLIANT, VERDICT_UNDECIDABLE, VERDICT_VIOLATION,
    Finding, OperatorResult,
)
from .operators import RuleContext, get_operator

VERDICT_PRIORITY = {
    VERDICT_VIOLATION: 3,
    "可疑": 2,
    VERDICT_UNDECIDABLE: 1,
    VERDICT_COMPLIANT: 0,
}


@dataclass
class PipelineResult:
    """编排产出：结论 + 未判定项（含无依据拦截的原因）。"""

    findings: list[Finding] = field(default_factory=list)
    undecidable: list[dict[str, Any]] = field(default_factory=list)
    uncovered_rule_count: int = 0

    def top_verdict(self, list_no: str, charge_seq: str) -> str:
        """同一行对外最高等级。"""
        candidates = [
            f.verdict for f in self.findings
            if f.list_no == list_no and f.charge_seq == charge_seq
        ]
        if not candidates:
            return VERDICT_UNDECIDABLE
        return max(candidates, key=lambda v: VERDICT_PRIORITY.get(v, 0))


def evaluate_context(
    ctx: RuleContext,
    rules: Iterable,
) -> list[Finding]:
    """对一条费用行跑四层算子，返回带依据的结论（已去重）。"""
    collected: list[tuple[str, str, OperatorResult]] = []  # (rule_id, verdict, result)
    seen: set[tuple[str, str]] = set()

    for rule in rules:
        try:
            operator = get_operator(rule.operator)
        except KeyError:
            continue  # 未注册算子由规则集自检拦截，不在运行期炸
        for result in operator(ctx, rule):
            key = (rule.id, result.verdict)
            if key in seen:
                continue
            seen.add(key)
            collected.append((rule.id, result.verdict, result))

    # 同一行同一规则只留一个最高等级
    best_by_rule: dict[str, tuple[str, str, OperatorResult]] = {}
    for rule_id, verdict, result in collected:
        prev = best_by_rule.get(rule_id)
        if prev is None or VERDICT_PRIORITY.get(verdict, 0) > VERDICT_PRIORITY.get(prev[1], 0):
            best_by_rule[rule_id] = (rule_id, verdict, result)

    findings: list[Finding] = []
    for rule_id, verdict, result in best_by_rule.values():
        charge = ctx.charge_line
        listing = ctx.settlement_list
        # 结构层规则不绑定费用行，用清单首行承载（source_row 可回指清单）
        rule = next((r for r in rules if r.id == rule_id), None)
        findings.append(Finding(
            rule_id=rule_id,
            verdict=verdict,
            basis_clause=rule.basis_clause if rule else "",
            basis_quote=rule.basis_quote if rule else "",
            basis_file=rule.basis_file if rule else "",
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
        ))
    return findings


def merge_findings(findings: Iterable[Finding]) -> PipelineResult:
    """合并去重、无依据拦截、排序。"""
    result = PipelineResult()
    kept: list[Finding] = []
    seen: set[tuple[str, str, str, str]] = set()  # (清单号, 收费序号, 规则id, 等级)
    for finding in findings:
        dedup_key = (finding.list_no, finding.charge_seq, finding.rule_id, finding.verdict)
        if dedup_key in seen:
            continue
        seen.add(dedup_key)
        if not finding.has_basis():
            result.undecidable.append({
                "list_no": finding.list_no,
                "charge_seq": finding.charge_seq,
                "rule_id": finding.rule_id,
                "reason": "结论缺依据锚点，已拦截不进产物",
                "source_row": finding.source_row,
            })
            continue
        kept.append(finding)
    kept.sort(key=lambda f: (f.list_no, f.charge_seq, f.rule_id))
    result.findings = kept
    return result
