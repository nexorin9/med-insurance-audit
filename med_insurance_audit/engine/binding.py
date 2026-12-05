"""判定内核 · 实体绑定与歧义拒绝。

结算清单主键 = 清单号 + 诊断序号；费用行键 = 清单号 + 收费序号 + 费用类别码；
与 HIS 住院流水按院内映射键绑定。映射到多个或零个住院流水 → 该费用行判
「不可判定」并进未判定项清单 —— 猜一个就可能把别人的费用算进本次结算。

院内映射键与映射表是院内自有数据，本轮以 ctx.context['mappings'] 注入
（真实 HIS 视图字段规范已落 adapters/db_view.py）。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Optional

from ..models import ChargeLine, SettlementList
from .findings import VERDICT_COMPLIANT, VERDICT_UNDECIDABLE, OperatorResult
from .operators import RuleContext, register_operator


@dataclass(frozen=True)
class BindingResult:
    """一条费用行的住院流水绑定结果。"""

    charge_key: str
    visit_no: Optional[str]
    candidates: tuple[str, ...]
    status: str  # unique / ambiguous / none

    @property
    def is_ambiguous(self) -> bool:
        return self.status != "unique"


def settlement_key(listing: SettlementList) -> str:
    return f"{listing.list_no}|{listing.diag_seq}"


def charge_key(charge: ChargeLine) -> str:
    return charge.charge_key


def bind_charge(charge: ChargeLine, mappings: dict[str, Any]) -> BindingResult:
    """按费用行键查住院流水映射；多/零命中即歧义拒绝。"""
    key = charge.charge_key
    raw = mappings.get(key, [])
    if isinstance(raw, str):
        raw = [raw]
    candidates = tuple(str(v) for v in (raw or []))
    if len(candidates) == 1:
        return BindingResult(key, candidates[0], candidates, "unique")
    if len(candidates) == 0:
        return BindingResult(key, None, candidates, "none")
    return BindingResult(key, None, candidates, "ambiguous")


@register_operator("entity_binding")
def op_entity_binding(ctx: RuleContext, rule) -> list[OperatorResult]:
    """绑定算子：歧义行判不可判定并附候选流水键，不产生违规结论。"""
    mappings = ctx.context.get("mappings") or {}
    result = bind_charge(ctx.charge_line, mappings)
    if result.is_ambiguous:
        return [OperatorResult(
            VERDICT_UNDECIDABLE,
            {
                "费用行键": result.charge_key,
                "候选住院流水": "、".join(result.candidates) or "（零匹配）",
                "映射状态": result.status,
            },
            f"住院流水映射 {len(result.candidates)} 条，歧义拒绝，进未判定项清单",
        )]
    return [OperatorResult(
        VERDICT_COMPLIANT,
        {"费用行键": result.charge_key, "住院流水": result.visit_no or ""},
        "住院流水唯一命中",
    )]
