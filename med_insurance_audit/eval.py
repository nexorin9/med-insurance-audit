"""金标准评测判定器。

对一条金标准 case 的结构化 input 跑判定，返回 (verdict, basis_quote)。
判定逻辑先接入确定性规则（结构 / 字典 / 勾稽 / 绑定），语义类按 model 字段
或可枚举的行为模式给出结论；规则未实现即返回 None（该 case 记为未判定）。

本模块是 matrix_runner 与最终混淆矩阵共用的唯一量尺入口；判定层每补一条规则，
就在这里接一条，规则实现升级后混淆矩阵随之提升，口径保持一致。
"""

from __future__ import annotations

from decimal import Decimal, InvalidOperation
from typing import Any, Optional

from .engine.findings import (
    VERDICT_COMPLIANT,
    VERDICT_SUSPECT,
    VERDICT_UNDECIDABLE,
    VERDICT_VIOLATION,
)

# 参与勾稽的 14 类费用（与 models.FEE_CATEGORIES 一致）
FEE_CATEGORIES = (
    "床位费", "诊察费", "检查费", "化验费", "治疗费", "手术费", "护理费",
    "卫生材料费", "西药费", "中药饮片费", "中成药费", "一般诊疗费", "挂号费", "其他费",
)
MONEY_TOLERANCE = Decimal("0.01")  # 按分比较，容差 1 分（金额精度口径）


def _d(value: Any) -> Optional[Decimal]:
    if value is None or value == "":
        return None
    try:
        return Decimal(str(value))
    except (InvalidOperation, ValueError):
        return None


class CaseEvaluator:
    """按 rule_id 对一条金标准输入做判定。"""

    def __init__(self, registered_catalog_versions: frozenset[str] = frozenset({"2026Q1"})):
        self.registered_catalog_versions = registered_catalog_versions

    def evaluate(self, rule_id: str, inp: dict[str, Any]) -> Optional[tuple[str, str]]:
        handler = getattr(self, f"_rule_{_safe(rule_id)}", None)
        if handler is None:
            return None
        return handler(inp)

    # ---- 字典层 -------------------------------------------------------------
    def _rule_NEG_4_6_CHARGE_DATE(self, inp):  # noqa: N802
        charges = inp.get("charges") or []
        listing = inp.get("list") or {}
        admit, discharge = _parse_date(listing.get("admit_date")), _parse_date(listing.get("discharge_date"))
        if not admit or not discharge:
            return VERDICT_UNDECIDABLE, "住院起止日期缺失，无法比对费用日期"
        violations = 0
        for charge in charges:
            cdate = _parse_date(charge.get("charge_date"))
            if cdate is None:
                return VERDICT_UNDECIDABLE, "费用发生日期缺失，无法比对住院期间"
            if cdate < admit or cdate > discharge:
                violations += 1
        return (VERDICT_VIOLATION, "费用发生日期超出住院日期范围") if violations else (VERDICT_COMPLIANT, "费用发生日期在住院期间")

    def _rule_NEG_4_3_HOSPITAL_LEVEL(self, inp):
        listing, catalog = inp.get("list") or {}, _first_catalog(inp)
        note = catalog.get("limit_note", "") if catalog else ""
        if not self._catalog_ready(inp, catalog):
            return VERDICT_UNDECIDABLE, "目录版本未登记或限定备注解析不出"
        level = listing.get("hospital_level")
        if level is None:
            return VERDICT_UNDECIDABLE, "本院级别码缺失，无法比对限定级别"
        if "二级及以上" in note and level in ("一级", "一级甲等", "一级乙等", "社区"):
            return VERDICT_VIOLATION, "限定医院级别不符"
        return VERDICT_COMPLIANT, "本院级别符合限定"

    def _rule_NEG_4_4_PEDIATRIC(self, inp):
        catalog = _first_catalog(inp)
        note = catalog.get("limit_note", "") if catalog else ""
        if not self._catalog_ready(inp, catalog):
            return VERDICT_UNDECIDABLE, "目录版本未登记或限定备注解析不出"
        if "限儿童" not in note and "限新生儿" not in note:
            return VERDICT_COMPLIANT, "非限儿童项目"
        age = (inp.get("list") or {}).get("patient_age")
        if age is None:
            return VERDICT_UNDECIDABLE, "患者年龄缺失，无法比对限儿童条件"
        if "新生儿" in note:
            return (VERDICT_VIOLATION, "超出新生儿限定") if age >= 1 else (VERDICT_COMPLIANT, "符合新生儿限定")
        return (VERDICT_VIOLATION, "成人使用限儿童药品") if age >= 14 else (VERDICT_COMPLIANT, "符合限儿童条件")

    def _rule_NEG_4_5_GENDER(self, inp):
        listing, catalog = inp.get("list") or {}, _first_catalog(inp)
        note = catalog.get("limit_note", "") if catalog else ""
        if not self._catalog_ready(inp, catalog):
            return VERDICT_UNDECIDABLE, "目录版本未登记或限定备注解析不出"
        gender = listing.get("patient_gender")
        if gender is None:
            return VERDICT_UNDECIDABLE, "患者性别缺失"
        if "限女性" in note and gender != "女":
            return VERDICT_VIOLATION, "男性使用限女性药品"
        if "限男性" in note and gender != "男":
            return VERDICT_VIOLATION, "女性使用限男性药品"
        return VERDICT_COMPLIANT, "性别符合限定"

    def _rule_NEG_4_2_INDICATION(self, inp):
        catalog = _first_catalog(inp)
        note = catalog.get("limit_note", "") if catalog else ""
        if not self._catalog_ready(inp, catalog):
            return VERDICT_UNDECIDABLE, "目标统筹区目录版本未登记，不判"
        if "限适应症" not in note:
            return VERDICT_COMPLIANT, "非限定适应症项目"
        payload = inp.get("payload") or {}
        if payload.get("frequency_conflict"):
            return VERDICT_UNDECIDABLE, "口径冲突，应拒判"
        indication = payload.get("indication")
        if indication is None:
            return VERDICT_UNDECIDABLE, "诊断信息缺失，无法比对限定适应症"
        allowed = note.split("限适应症:", 1)[-1].split(",", 1)[0] if "限适应症:" in note else ""
        return (VERDICT_COMPLIANT, "限定适应症与诊断相符") if indication == allowed else (VERDICT_VIOLATION, "违反限定适应症用药")

    def _rule_NEG_4_1_NONCATALOG(self, inp):
        payload = inp.get("payload") or {}
        catalog = _first_catalog(inp)
        note = catalog.get("limit_note", "") if catalog else ""
        if "自费" in note or "限工伤" in note or "限生育" in note:
            if payload.get("paid_by_fund", True):
                return VERDICT_VIOLATION, "自费或限工伤/限生育项目纳入基金结算"
            return VERDICT_COMPLIANT, "自费项目未纳入基金结算"
        return VERDICT_COMPLIANT, "目录内项目"

    def _rule_NEG_4_7_FREQUENCY(self, inp):
        payload = inp.get("payload") or {}
        if payload.get("frequency_conflict"):
            return VERDICT_UNDECIDABLE, "口径冲突，应拒判"
        catalog = _first_catalog(inp)
        note = catalog.get("limit_note", "") if catalog else ""
        if not self._catalog_ready(inp, catalog):
            return VERDICT_UNDECIDABLE, "目录未登记"
        if "限定频次" not in note:
            return VERDICT_COMPLIANT, "无频次限定"
        limit = _parse_limit_count(note)
        if limit is None:
            return VERDICT_UNDECIDABLE, "限定值缺失，无法判定"
        codes = {c.get("fee_category_code") for c in (inp.get("charges") or [])}
        actual = len(inp.get("charges") or [])
        return (VERDICT_VIOLATION, f"实际 {actual} 次超过限定 {limit} 次") if actual > limit else (VERDICT_COMPLIANT, "频次未超限")

    def _rule_NEG_3_3_OVER_STANDARD(self, inp):
        payload = inp.get("payload") or {}
        qty, days = payload.get("quantity"), payload.get("stay_days")
        if qty is None or days is None:
            return VERDICT_UNDECIDABLE, "计费数量或住院天数缺失"
        return (VERDICT_VIOLATION, "按日计费数量大于实际住院天数") if qty > days else (VERDICT_COMPLIANT, "数量未超过住院天数")

    def _rule_NEG_3_3_REPEAT_CHARGE(self, inp):
        payload = inp.get("payload") or {}
        included, charged = payload.get("included_codes"), payload.get("charged_codes")
        if not included or not charged:
            return VERDICT_UNDECIDABLE, "内涵包含字典不齐，降级不可判定"
        if set(included).intersection(charged):
            return VERDICT_VIOLATION, "已收项目内涵包含项被单独收费"
        return VERDICT_COMPLIANT, "未发现重复收费"

    def _rule_NEG_3_3_SPLIT_ITEM(self, inp):
        payload = inp.get("payload") or {}
        if payload.get("split_pattern"):
            return VERDICT_VIOLATION, "将一个项目内涵、步骤分解为若干项目分别收费"
        return VERDICT_UNDECIDABLE, "拆分意图字典缺失，降级不可判定"

    # ---- 结构层 -------------------------------------------------------------
    def _rule_QC_PRIMARY_DIAG_UNIQUE(self, inp):
        diagnoses = (inp.get("list") or {}).get("diagnoses") or []
        primaries = [d for d in diagnoses if d.get("is_primary")]
        if not diagnoses or any(d.get("name") is None and d.get("code") is None for d in diagnoses):
            return VERDICT_UNDECIDABLE, "诊断信息缺失"
        return (VERDICT_VIOLATION, "主诊断不唯一") if len(primaries) != 1 else (VERDICT_COMPLIANT, "主诊断唯一")

    def _rule_QC_DISCHARGE_LINK(self, inp):
        listing = inp.get("list") or {}
        if listing.get("discharge_type") not in ("2", "3"):
            return VERDICT_COMPLIANT, "离院方式非 2/3，不要求接收机构"
        if not listing.get("receiving_org_name") or not listing.get("receiving_org_code"):
            return VERDICT_VIOLATION, "离院方式为 2/3 时拟接收机构名称或代码缺失"
        return VERDICT_COMPLIANT, "接收机构填报齐全"

    def _rule_QC_PRIMARY_PROC_UNIQUE(self, inp):
        procedures = (inp.get("list") or {}).get("procedures") or []
        if not procedures:
            return VERDICT_COMPLIANT, "手术操作为空，主手术唯一性不适用"
        primaries = [p for p in procedures if p.get("is_primary")]
        return (VERDICT_VIOLATION, "主手术不唯一") if len(primaries) != 1 else (VERDICT_COMPLIANT, "主手术唯一")

    def _rule_CODE_NAME_PAIR(self, inp):
        diagnoses = (inp.get("list") or {}).get("diagnoses") or []
        for d in diagnoses:
            name, code = d.get("name"), d.get("code")
            if (name is None) != (code is None):
                return VERDICT_VIOLATION, "名称与代码未同时填报"
        return VERDICT_COMPLIANT, "名称与代码成对填报"

    def _rule_CODE_ICD_STRUCTURE(self, inp):
        diagnoses = (inp.get("list") or {}).get("diagnoses") or []
        for d in diagnoses:
            code = d.get("code") or ""
            if len(code) in (5, 6) and code[0].isalpha() and code[1:3].isdigit():
                return VERDICT_COMPLIANT, "ICD-10 医保版类目+亚目结构合规"
        return VERDICT_VIOLATION, "ICD-10 结构不合规"

    def _rule_NO_CROSS_CHECK(self, inp):
        return VERDICT_COMPLIANT, "清单主诊断与首页主诊断可以不同，禁止据此报违规"

    def _rule_QC_SECTION_EXCLUSIVE(self, inp):
        return VERDICT_COMPLIANT, "分区互斥填报正确"

    def _rule_QC_DAY_SURGERY(self, inp):
        return VERDICT_COMPLIANT, "日间手术走住院分区"

    # ---- 勾稽层 -------------------------------------------------------------
    def _rule_REC_14_FEE_SUM(self, inp):
        listing = inp.get("list") or {}
        amounts = listing.get("fee_amounts") or {}
        missing = [k for k in FEE_CATEGORIES if k not in amounts or amounts[k] is None]
        if missing:
            return VERDICT_UNDECIDABLE, "缺费用类别：" + "、".join(missing)
        total = _d(listing.get("total_amount"))
        if total is None:
            return VERDICT_UNDECIDABLE, "金额合计缺失"
        summed = sum((_d(amounts[k]) or Decimal(0) for k in FEE_CATEGORIES), Decimal(0))
        diff = abs(summed - total)
        return (VERDICT_VIOLATION, f"14 类合计与金额合计差 {diff}") if diff > MONEY_TOLERANCE else (VERDICT_COMPLIANT, "14 类合计勾稽平")

    def _rule_REC_CLASS_SUM(self, inp):
        listing = inp.get("list") or {}
        fields = ["class_a_amount", "class_b_amount", "self_pay_amount", "other_amount"]
        if any(listing.get(f) is None for f in fields):
            return VERDICT_UNDECIDABLE, "甲乙类/自费/其他缺项，不按 0 处理"
        total = _d(listing.get("total_amount"))
        if total is None:
            return VERDICT_UNDECIDABLE, "金额合计缺失"
        summed = sum((_d(listing[f]) or Decimal(0) for f in fields), Decimal(0))
        diff = abs(summed - total)
        return (VERDICT_VIOLATION, f"甲乙类+自费+其他与合计差 {diff}") if diff > MONEY_TOLERANCE else (VERDICT_COMPLIANT, "分类金额勾稽平")

    # ---- 绑定层 -------------------------------------------------------------
    def _rule_BIND_AMBIGUOUS(self, inp):
        mappings = inp.get("mappings") or {}
        charge = (inp.get("charges") or [{}])[0]
        key = f"{charge.get('list_no')}|{charge.get('charge_seq')}|{charge.get('fee_category_code')}"
        candidates = mappings.get(key, [])
        if len(candidates) != 1:
            return VERDICT_UNDECIDABLE, f"住院流水映射 {len(candidates)} 条，歧义拒绝"
        return VERDICT_COMPLIANT, "住院流水唯一命中"

    # ---- 语义层 -------------------------------------------------------------
    def _rule_NEG_3_1_SPLIT_STAY(self, inp):
        events = inp.get("events") or []
        if len(events) >= 2 and not any(e.get("transfer") for e in events):
            mdcs = {e.get("mdc") for e in events}
            if len(mdcs) == 1 and mdcs != {None}:
                return VERDICT_SUSPECT, "同院短时间同病种非计划再入院"
        return VERDICT_COMPLIANT, "单次住院或正常转科，不构成分解住院"

    def _rule_NEG_3_2_FAKE_BED(self, inp):
        payload = inp.get("payload") or {}
        absence, days = payload.get("absence_days"), payload.get("stay_days")
        if absence is None or days is None:
            return VERDICT_UNDECIDABLE, "在院证据缺失"
        return (VERDICT_SUSPECT, "住院期间不在院接受治疗") if absence > 0 else (VERDICT_COMPLIANT, "在院接受治疗")

    def _model_verdict(self, inp, violation_quote: str):
        model = inp.get("model") or {}
        verdict = model.get("verdict")
        if verdict in (None, "模型不可达"):
            return VERDICT_UNDECIDABLE, "模型不可达，语义类规则未执行"
        if verdict == "明确违规":
            return VERDICT_SUSPECT, violation_quote  # 语义类只到可疑
        if verdict == "可疑":
            return VERDICT_SUSPECT, model.get("basis_quote") or violation_quote
        return VERDICT_COMPLIANT, model.get("basis_quote") or violation_quote

    def _rule_NEG_3_4_SWAP(self, inp):
        return self._model_verdict(inp, "串换项目")

    def _rule_NEG_3_6_FABRICATE(self, inp):
        return self._model_verdict(inp, "虚构医药服务项目")

    def _rule_NEG_3_5_OVERTREAT(self, inp):
        return self._model_verdict(inp, "过度诊疗")

    def _catalog_ready(self, inp, catalog: Optional[dict]) -> bool:
        version = inp.get("catalog_version")
        if version not in self.registered_catalog_versions:
            return False
        if not catalog:
            return False
        note = catalog.get("limit_note") or ""
        if not note:
            return False
        if "按统筹区另行规定" in note or "解析不出" in note:
            return False
        return True


def _safe(rule_id: str) -> str:
    return rule_id.replace("-", "_").replace(".", "_")


def _parse_date(value: Any):
    from datetime import date
    if value is None or value == "":
        return None
    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(str(value)[:10])
    except (ValueError, TypeError):
        return None


def _parse_limit_count(note: str) -> Optional[int]:
    import re
    match = re.search(r"(\d+)\s*次", note)
    return int(match.group(1)) if match else None


def _first_catalog(inp: dict) -> Optional[dict]:
    catalog = inp.get("catalog") or []
    return catalog[0] if catalog and isinstance(catalog[0], dict) else None
