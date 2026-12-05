"""判定内核 · 字典层。

字典层拿目录限定字典与费用行做比对，是「数据可比对型」规则 —— 条款明确、
字段齐备时可 100% 规则引擎落地，不用模型。

本轮先落地 §4.6「费用日期不在住院期间」（案例 qc-004），§4.7 超限定频次
随字典装载任务一并补入。
"""

from __future__ import annotations

from ..ruleset.loader import Rule
from .findings import VERDICT_VIOLATION, OperatorResult
from .operators import RuleContext, register_operator


@register_operator("charge_date_in_stay")
def charge_date_in_stay(ctx: RuleContext, rule: Rule) -> list[OperatorResult]:
    """费用发生日期必须落在住院起止日期区间内。

    依据：domain/rules/医保违规负面清单.md §4.6
    「费用日期不在住院期间：费用发生日期超出住院日期范围，或一次性补传费用明细；」
    案例：domain/cases/settlement_qc_cases.json qc-004

    缺住院起止日期或缺费用发生日期时不出结论（宁可不下结论，也不错判），
    这类行由上层记入未判定项清单。
    """
    charge = ctx.charge_line
    stay = ctx.settlement_list
    if stay is None or stay.admit_date is None or stay.discharge_date is None:
        return []
    if charge.charge_date is None:
        return []

    if stay.admit_date <= charge.charge_date <= stay.discharge_date:
        return []

    if charge.charge_date > stay.discharge_date:
        over_days = (charge.charge_date - stay.discharge_date).days
        direction = "晚于出院日期"
    else:
        over_days = (stay.admit_date - charge.charge_date).days
        direction = "早于入院日期"

    evidence = {
        "费用发生日期": charge.charge_date.isoformat(),
        "入院日期": stay.admit_date.isoformat(),
        "出院日期": stay.discharge_date.isoformat(),
        "越界天数": str(over_days),
        "越界方向": direction,
        "清单号": charge.list_no,
    }
    return [
        OperatorResult(
            verdict=rule.verdict or VERDICT_VIOLATION,
            evidence=evidence,
            summary=(
                f"费用发生日期 {charge.charge_date.isoformat()} {direction}"
                f"（住院期间 {stay.admit_date.isoformat()} ~ {stay.discharge_date.isoformat()}，"
                f"越界 {over_days} 天）"
            ),
        )
    ]


# ---------------------------------------------------------------------------
# id29 · 目录限定（适应症 / 医院级别 / 限儿童 / 限性别）
# id30 · 超限定频次（与 charge_date_in_stay 共用本文件）
# ---------------------------------------------------------------------------

from ..ruleset.limit_parser import UnparseableLimit, parse_limit  # noqa: E402
from .findings import VERDICT_COMPLIANT, VERDICT_UNDECIDABLE  # noqa: E402


def _catalog_for_charge(ctx):
    """按费用类别码找目录条目；未找到返回 None。"""
    code = ctx.charge_line.fee_category_code
    for entry in ctx.catalog:
        if entry.get("code") == code:
            return entry
    return None


def _catalog_ready(ctx, entry) -> tuple[bool, str]:
    if ctx.catalog_version not in ctx.registered_catalog_versions:
        return False, "目录版本未登记"
    if not entry:
        return False, "费用类别码在目录中未登记"
    note = entry.get("limit_note") or ""
    if not note:
        return False, "限定备注为空"
    return True, ""


@register_operator("catalog_limit")
def op_catalog_limit(ctx: RuleContext, rule) -> list[OperatorResult]:
    """目录限定四类：限二线 / 限二级及以上 / 限儿童 / 限性别 / 限适应症。

    目录版本未登记、本院级别码缺失、限定备注解析不出 → 不可判定；
    目录限定但本院属性符合 → 合规（负例保护）。
    """
    entry = _catalog_for_charge(ctx)
    ready, reason = _catalog_ready(ctx, entry)
    if not ready:
        return [OperatorResult(VERDICT_UNDECIDABLE, {"原因": reason}, reason)]
    try:
        cond = parse_limit(entry["limit_note"])
    except UnparseableLimit as exc:
        return [OperatorResult(VERDICT_UNDECIDABLE, {"原因": str(exc)}, "限定备注解析不出，判不可判定不猜")]

    listing = ctx.settlement_list
    ctx_data = ctx.context or {}
    if cond.kind == "hospital_level":
        level = getattr(listing, "hospital_level", None) or ctx_data.get("hospital_level")
        if not level:
            return [OperatorResult(VERDICT_UNDECIDABLE, {"原因": "本院级别码缺失"}, "本院级别码缺失，无法比对限定级别")]
        ok = level in ("二级", "二级甲等", "二级乙等", "三级", "三级甲等", "三级乙等")
        verdict = VERDICT_COMPLIANT if ok else VERDICT_VIOLATION
        return [OperatorResult(verdict, {"限定": cond.value, "本院级别": str(level)}, "本院级别符合限定" if ok else "限定医院级别不符")]
    if cond.kind == "pediatric":
        age = getattr(listing, "patient_age", None) or ctx_data.get("patient_age")
        if age is None:
            return [OperatorResult(VERDICT_UNDECIDABLE, {"原因": "患者年龄缺失"}, "患者年龄缺失")]
        ok = age < (1 if cond.value == "新生儿" else 14)
        return [OperatorResult(VERDICT_COMPLIANT if ok else VERDICT_VIOLATION,
                               {"限定": cond.value, "年龄": str(age)}, "符合年龄限定" if ok else "超出年龄限定")]
    if cond.kind == "gender":
        gender = getattr(listing, "patient_gender", None) or ctx_data.get("patient_gender")
        if not gender:
            return [OperatorResult(VERDICT_UNDECIDABLE, {"原因": "患者性别缺失"}, "患者性别缺失")]
        ok = gender == cond.value
        return [OperatorResult(VERDICT_COMPLIANT if ok else VERDICT_VIOLATION,
                               {"限定": cond.value, "性别": str(gender)}, "性别符合限定" if ok else "限定性别不符")]
    if cond.kind == "indication":
        indication = ctx_data.get("indication")
        if not indication:
            return [OperatorResult(VERDICT_UNDECIDABLE, {"原因": "诊断信息缺失"}, "诊断信息缺失")]
        ok = indication == cond.value
        return [OperatorResult(VERDICT_COMPLIANT if ok else VERDICT_VIOLATION,
                               {"限定": cond.value, "诊断": str(indication)}, "限定适应症相符" if ok else "违反限定适应症")]
    return [OperatorResult(VERDICT_UNDECIDABLE, {"原因": "限定类型未覆盖"}, "限定类型未覆盖，判不可判定")]


@register_operator("charge_frequency")
def op_charge_frequency(ctx: RuleContext, rule) -> list[OperatorResult]:
    """超限定频次：同一清单同一项目在时间窗内出现次数 > 目录限定次数即违规。"""
    entry = _catalog_for_charge(ctx)
    ready, reason = _catalog_ready(ctx, entry)
    if not ready:
        return [OperatorResult(VERDICT_UNDECIDABLE, {"原因": reason}, reason)]
    try:
        cond = parse_limit(entry["limit_note"])
    except UnparseableLimit:
        return [OperatorResult(VERDICT_UNDECIDABLE, {"原因": "限定频次解析不出"}, "限定频次解析不出")]
    if cond.kind != "frequency":
        return [OperatorResult(VERDICT_UNDECIDABLE, {"原因": "目录未给频次限定值"}, "目录未给限定频次值，判不可判定不猜")]
    if ctx.context.get("frequency_conflict"):
        return [OperatorResult(VERDICT_UNDECIDABLE, {"原因": "口径冲突"}, "口径冲突，应拒判")]
    limit = int(cond.value)
    # 统计同清单同项目在上下文给出的全部费用行中的次数
    all_charges = ctx.context.get("all_charges") or [ctx.charge_line]
    code = ctx.charge_line.fee_category_code
    actual = sum(1 for c in all_charges if getattr(c, "fee_category_code", None) == code)
    if actual > limit:
        return [OperatorResult(VERDICT_VIOLATION,
                               {"实际次数": str(actual), "限定次数": str(limit)},
                               f"实际 {actual} 次超过限定 {limit} 次")]
    return [OperatorResult(VERDICT_COMPLIANT,
                           {"实际次数": str(actual), "限定次数": str(limit)}, "频次未超限")]
