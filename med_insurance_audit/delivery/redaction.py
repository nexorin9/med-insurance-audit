"""交付面 · 字段级裁剪（id36）：按接收方角色只放行允许字段，患者标识默认拒。

裁剪结果逐字段说明「放行还是拦截、依据哪条授权规则」。患者标识列
（姓名 / 证件号 / 住院号）列全局拦截，任何角色都不可放行。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Iterable

from .authorize import Authorizer

# 患者标识列名（任何角色都不可放行）
PATIENT_IDENTIFIER_FIELDS = frozenset({
    "姓名", "患者姓名", "证件号", "身份证号", "住院号", "就诊号", "病案号",
    "联系人", "住址", "联系电话", "出生日期",
})


@dataclass(frozen=True)
class FieldDecision:
    field: str
    allowed: bool
    rule_id: str
    matched_path: str
    reason: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "字段名": self.field,
            "放行": self.allowed,
            "依据规则id": self.rule_id,
            "命中路径段": self.matched_path,
            "理由": self.reason,
        }


def redact_fields(
    authorizer: Authorizer,
    role: str,
    fields: Iterable[str],
    *,
    owner: bool = False,
) -> tuple[dict[str, Any], list[FieldDecision]]:
    """按角色裁剪字段，返回 (放行后的字段字典, 逐字段裁剪说明)。"""
    decisions: list[FieldDecision] = []
    allowed_data: dict[str, Any] = {}
    for field in fields:
        if field in PATIENT_IDENTIFIER_FIELDS:
            decisions.append(FieldDecision(field, False, "GLOBAL-DENY-PHI", "", "患者标识全局拦截，任何角色不可放行"))
            continue
        decision = authorizer.can_access(role, field, owner=owner)
        decisions.append(FieldDecision(
            field, decision.allowed, decision.rule_id, decision.matched_path, decision.reason,
        ))
    return allowed_data, decisions


def project_verdict_fields(
    authorizer: Authorizer,
    role: str,
    verdict_row: dict[str, Any],
    *,
    owner: bool = False,
) -> tuple[dict[str, Any], list[FieldDecision]]:
    """对一行结论做字段级投影；放行字段进入 data，拦截字段进说明。"""
    decisions: list[FieldDecision] = []
    projected: dict[str, Any] = {}
    for field, value in verdict_row.items():
        if field in PATIENT_IDENTIFIER_FIELDS:
            decisions.append(FieldDecision(field, False, "GLOBAL-DENY-PHI", "", "患者标识全局拦截"))
            continue
        d = authorizer.can_access(role, f"结论.{field}", owner=owner)
        decisions.append(FieldDecision(field, d.allowed, d.rule_id, d.matched_path, d.reason))
        if d.allowed:
            projected[field] = value
    return projected, decisions
