"""判定内核 · 勾稽层：14 类费用金额勾稽 + 甲乙类/自费/其他合计。

依据 domain/dictionaries/医保结算清单字段规范.md §1 医疗收费信息 98 项：
床位/诊察/检查/化验/治疗/手术/护理/卫生材料/西药/中药饮片/中成药/一般诊疗/
挂号/其他 共 14 类之和 = 金额合计；甲乙类 + 自费 + 其他 = 金额合计。

金额按分比较（Decimal，两位小数），容差 1 分；缺失任一费用类判不可判定，
不按 0 处理。
"""

from __future__ import annotations

from decimal import Decimal, InvalidOperation

from ..models import FEE_CATEGORIES, SettlementList
from ..ruleset.loader import Rule
from .findings import VERDICT_UNDECIDABLE, VERDICT_VIOLATION, OperatorResult
from .operators import RuleContext, register_operator

MONEY_TOLERANCE = Decimal("0.01")  # 按分比较的舍入容差（口径：1 分以内视为平）


def _d(value) -> Decimal | None:
    if value is None or value == "":
        return None
    try:
        return Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError):
        return None


def check_14_fee_sum(listing: SettlementList | None) -> OperatorResult | None:
    """Σ14 类费用 = 金额合计。"""
    if listing is None:
        return OperatorResult(VERDICT_UNDECIDABLE, {}, "结算清单缺失，无法勾稽")
    amounts = listing.fee_amounts or {}
    missing = [name for name in FEE_CATEGORIES if amounts.get(name) is None]
    if missing:
        return OperatorResult(
            VERDICT_UNDECIDABLE,
            {"缺失费用类": "、".join(missing)},
            f"缺费用类别：{'、'.join(missing)}，不按 0 处理",
        )
    total = _d(listing.total_amount)
    if total is None:
        return OperatorResult(VERDICT_UNDECIDABLE, {"缺": "金额合计"}, "金额合计缺失，无法勾稽")
    summed = sum((_d(amounts[name]) or Decimal(0) for name in FEE_CATEGORIES), Decimal(0))
    diff = summed - total
    if abs(diff) > MONEY_TOLERANCE:
        return OperatorResult(
            VERDICT_VIOLATION,
            {"14类之和": str(summed), "金额合计": str(total), "差额": str(diff)},
            f"14 类费用之和 {summed} 与金额合计 {total} 不平，差额 {diff} 元",
        )
    return None


def check_class_sum(listing: SettlementList | None) -> OperatorResult | None:
    """甲乙类 + 自费 + 其他 = 金额合计。"""
    if listing is None:
        return OperatorResult(VERDICT_UNDECIDABLE, {}, "结算清单缺失，无法勾稽")
    fields = {
        "甲类": listing.class_a_amount,
        "乙类": listing.class_b_amount,
        "自费": listing.self_pay_amount,
        "其他": listing.other_amount,
    }
    missing = [name for name, value in fields.items() if value is None]
    if missing:
        return OperatorResult(
            VERDICT_UNDECIDABLE,
            {"缺失": "、".join(missing)},
            f"甲乙类/自费/其他缺项：{'、'.join(missing)}，不按 0 处理",
        )
    total = _d(listing.total_amount)
    if total is None:
        return OperatorResult(VERDICT_UNDECIDABLE, {"缺": "金额合计"}, "金额合计缺失，无法勾稽")
    summed = sum((_d(v) or Decimal(0) for v in fields.values()), Decimal(0))
    diff = summed - total
    if abs(diff) > MONEY_TOLERANCE:
        return OperatorResult(
            VERDICT_VIOLATION,
            {"分类之和": str(summed), "金额合计": str(total), "差额": str(diff)},
            f"甲乙类+自费+其他 {summed} 与金额合计 {total} 不平，差额 {diff} 元",
        )
    return None


@register_operator("fee_reconciliation")
def op_fee_reconciliation(ctx: RuleContext, rule: Rule) -> list[OperatorResult]:
    """14 类金额勾稽（规则集引用）。"""
    result = check_14_fee_sum(ctx.settlement_list)
    return [result] if result else []


@register_operator("class_reconciliation")
def op_class_reconciliation(ctx: RuleContext, rule: Rule) -> list[OperatorResult]:
    result = check_class_sum(ctx.settlement_list)
    return [result] if result else []
