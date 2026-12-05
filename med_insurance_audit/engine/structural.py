"""判定内核 · 结构层：结算清单分区硬校验 + 名称代码成对 + 禁止互校。

依据：
- domain/dictionaries/医保结算清单字段规范.md §3.4（主诊断唯一 / 离院方式联动 / 主手术唯一）
- domain/dictionaries/医保结算清单字段规范.md §4（禁止互校：清单主诊断 ≠ 首页主诊断）
- domain/dictionaries/医保编码规则_ICD与药品.md §5（医保发〔2019〕55 号，名称与代码成对）

结构层按「一条结算清单」判定，不按费用行；缺字段一律判不可判定并写明缺哪个。
"""

from __future__ import annotations

from typing import Any

from ..ruleset.loader import Rule
from .findings import (
    VERDICT_COMPLIANT,
    VERDICT_UNDECIDABLE,
    VERDICT_VIOLATION,
    OperatorResult,
)
from .operators import RuleContext, register_operator

BASIS_FIELD = "domain/dictionaries/医保结算清单字段规范.md"
BASIS_CODE = "domain/dictionaries/医保编码规则_ICD与药品.md"


def _result(verdict: str, summary: str, **evidence) -> OperatorResult:
    return OperatorResult(verdict=verdict, evidence={k: str(v) for k, v in evidence.items()}, summary=summary)


def check_primary_diagnosis_unique(listing) -> OperatorResult | None:
    """主要诊断唯一性计数（§3.4）。"""
    if listing is None:
        return _result(VERDICT_UNDECIDABLE, "结算清单缺失，无法校验主诊断唯一性", 缺="结算清单")
    diagnoses = list(listing.diagnoses or ())
    if not diagnoses:
        return _result(VERDICT_UNDECIDABLE, "诊断列表为空，无法校验主诊断唯一性", 缺="诊断")
    primaries = [d for d in diagnoses if d.is_primary]
    if len(primaries) == 0:
        return _result(VERDICT_UNDECIDABLE, "未标识主要诊断", 缺="主要诊断标识")
    if len(primaries) > 1:
        seqs = "、".join(str(d.seq_no or d.source_row) for d in primaries)
        return _result(VERDICT_VIOLATION, f"主诊断不唯一（{len(primaries)} 条：{seqs}）", 主诊断序号=seqs, 条数=len(primaries))
    return None


def check_discharge_type_link(listing) -> OperatorResult | None:
    """离院方式 2/3 时拟接收机构名称与代码必填（§3.4）。"""
    if listing is None or listing.discharge_type is None:
        return _result(VERDICT_UNDECIDABLE, "离院方式缺失，无法校验联动必填", 缺="离院方式")
    if listing.discharge_type not in ("2", "3"):
        return None
    missing = []
    if not getattr(listing, "receiving_org_name", None):
        missing.append("拟接收机构名称")
    if not getattr(listing, "receiving_org_code", None):
        missing.append("拟接收机构代码")
    if missing:
        return _result(VERDICT_VIOLATION, "离院方式为 2/3 时" + "、".join(missing) + "必填", 缺="、".join(missing), 离院方式=listing.discharge_type)
    return None


def check_primary_procedure_unique(listing) -> OperatorResult | None:
    """手术及操作非空时主手术唯一（§3.4）。"""
    if listing is None:
        return None
    procedures = list(listing.procedures or ())
    if not procedures:
        return None  # 手术操作为空，唯一性不适用
    primaries = [p for p in procedures if p.is_primary]
    if len(primaries) == 0:
        return None
    if len(primaries) > 1:
        seqs = "、".join(str(p.seq_no or p.source_row) for p in primaries)
        return _result(VERDICT_VIOLATION, f"手术操作非空时主手术须唯一（{len(primaries)} 条：{seqs}）", 主手术序号=seqs)
    return None


def check_name_code_pair(listing) -> OperatorResult | None:
    """疾病诊断、手术操作须同时填名称与代码（医保发〔2019〕55 号 §5）。"""
    if listing is None:
        return _result(VERDICT_UNDECIDABLE, "结算清单缺失，无法校验名称代码成对", 缺="结算清单")
    items = list(listing.diagnoses or ()) + list(listing.procedures or ())
    for item in items:
        has_name, has_code = bool(item.name and str(item.name).strip()), bool(item.code and str(item.code).strip())
        if has_name != has_code:
            missing = "代码" if has_name else "名称"
            return _result(VERDICT_VIOLATION, f"{'诊断' if hasattr(item, 'is_primary') and item in (listing.diagnoses or ()) else '手术操作'}只填了{'名称' if has_name else '代码'}，缺{missing}", 缺=missing, 行号=item.source_row)
    return None


def check_no_cross_check(listing) -> OperatorResult:
    """禁止互校：清单主诊断与首页主诊断不同，必须判合规（§4）。"""
    homepage = getattr(listing, "homepage_primary_diagnosis", None) if listing else None
    primary = listing.primary_diagnosis if listing else None
    return _result(
        VERDICT_COMPLIANT,
        "清单主诊断与首页主诊断可以不同，不据此报违规",
        清单主诊断=primary.name if primary else "",
        首页主诊断=homepage or "",
    )


@register_operator("name_code_pair")
def op_name_code_pair(ctx: RuleContext, rule: Rule) -> list[OperatorResult]:
    """规则集引用的 builtin 算子：名称与代码成对填报。"""
    result = check_name_code_pair(ctx.settlement_list)
    return [result] if result else []


# 注册结构层算子（key 与 ruleset.yaml 的 operator 字段对应）
@register_operator("primary_diagnosis_unique")
def op_primary_diagnosis_unique(ctx: RuleContext, rule: Rule) -> list[OperatorResult]:
    result = check_primary_diagnosis_unique(ctx.settlement_list)
    return [result] if result else []


@register_operator("discharge_type_link")
def op_discharge_type_link(ctx: RuleContext, rule: Rule) -> list[OperatorResult]:
    result = check_discharge_type_link(ctx.settlement_list)
    return [result] if result else []


@register_operator("primary_procedure_unique")
def op_primary_procedure_unique(ctx: RuleContext, rule: Rule) -> list[OperatorResult]:
    result = check_primary_procedure_unique(ctx.settlement_list)
    return [result] if result else []


@register_operator("no_cross_check")
def op_no_cross_check(ctx: RuleContext, rule: Rule) -> list[OperatorResult]:
    return [check_no_cross_check(ctx.settlement_list)]
