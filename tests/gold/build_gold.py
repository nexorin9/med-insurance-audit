"""人工标注金标准的落盘脚本（一次性构建，非规则生成器）。

本脚本里的每条 case 都是按 domain/rules 与 domain/cases 逐条人工设计的 truth，
不是由任何规则引擎或生成器自动标注。生成数据只允许进 tests/stress/，
本脚本产出的 cases.jsonl 是人工标注结果，source 标 human_annotated / official_case。

用法：python tests/gold/build_gold.py
产出：tests/gold/cases.jsonl
"""

from __future__ import annotations

import json
from pathlib import Path

HERE = Path(__file__).resolve().parent

NEG = "domain/rules/医保违规负面清单.md"
FIELD = "domain/dictionaries/医保结算清单字段规范.md"
CODE = "domain/dictionaries/医保编码规则_ICD与药品.md"


def basis(file: str, clause: str, quote: str) -> dict:
    return {"file": file, "clause": clause, "quote": quote}


def blank_list(**overrides) -> dict:
    """一条结构完整的结算清单基线，逐 case 覆盖需要变更的字段。"""
    data = {
        "list_no": "<EX-L-001>",
        "diag_seq": "1",
        "admit_date": "2026-03-01",
        "discharge_date": "2026-03-10",
        "stay_days": 9,
        "discharge_type": "1",
        "receiving_org_name": None,
        "receiving_org_code": None,
        "homepage_primary_diagnosis": None,
        "patient_age": 45,
        "patient_gender": "男",
        "hospital_level": "三级",
        "diagnoses": [
            {"seq": "1", "is_primary": True, "name": "社区获得性肺炎", "code": "J18.9"}
        ],
        "procedures": [],
        "fee_amounts": {
            "床位费": "90.00", "诊察费": "60.00", "检查费": "400.00",
            "化验费": "560.00", "治疗费": "300.00", "手术费": "0.00",
            "护理费": "120.00", "卫生材料费": "80.00", "西药费": "700.00",
            "中药饮片费": "0.00", "中成药费": "0.00", "一般诊疗费": "0.00",
            "挂号费": "10.00", "其他费": "0.00",
        },
        "total_amount": "2320.00",
        "class_a_amount": "1000.00",
        "class_b_amount": "1000.00",
        "self_pay_amount": "200.00",
        "other_amount": "120.00",
    }
    data.update(overrides)
    return data


def charge(**overrides) -> dict:
    data = {
        "list_no": "<EX-L-001>", "charge_seq": "1", "fee_category_code": "0301",
        "fee_category_name": "化验费", "amount": "560.00", "charge_date": "2026-03-05",
    }
    data.update(overrides)
    return data


CASES: list[dict] = []


def add(case_id, category, rule_id, inp, verdict, b, negative, source="human_annotated"):
    CASES.append({
        "case_id": case_id,
        "category": category,
        "rule_id": rule_id,
        "input": inp,
        "expected_verdict": verdict,
        "expected_basis": b,
        "is_negative": negative,
        "source": source,
    })


def I(list_=None, charges=None, catalog=None, catalog_version="2026Q1",
      mappings=None, events=None, model=None, payload=None):
    data = {
        "list": list_ if list_ is not None else blank_list(),
        "charges": charges if charges is not None else [charge()],
        "catalog": catalog or [],
        "catalog_version": catalog_version,
        "mappings": mappings or {},
        "events": events or [],
    }
    if model is not None:
        data["model"] = model
    if payload is not None:
        data["payload"] = payload
    return data


# ---------------------------------------------------------------------------
# 正例：应判「明确违规」或「可疑」（is_negative=False）
# ---------------------------------------------------------------------------

# 费用日期越界 §4.6（qc-004）
add("G-P01", "dictionary", "NEG-4.6-CHARGE-DATE",
    I(charges=[charge(charge_date="2026-03-15")]), "明确违规",
    basis(NEG, "§4.6", "费用日期不在住院期间：费用发生日期超出住院日期范围，或一次性补传费用明细；"), False)
add("G-P02", "dictionary", "NEG-4.6-CHARGE-DATE",
    I(charges=[charge(charge_date="2026-02-28")]), "明确违规",
    basis(NEG, "§4.6", "费用日期不在住院期间：费用发生日期超出住院日期范围，或一次性补传费用明细；"), False)

# 主诊断不唯一 §3.4
add("G-P03", "structural", "QC-PRIMARY-DIAG-UNIQUE",
    I(list_=blank_list(diagnoses=[
        {"seq": "1", "is_primary": True, "name": "肺炎", "code": "J18.9"},
        {"seq": "2", "is_primary": True, "name": "支气管炎", "code": "J20.9"},
    ])), "明确违规",
    basis(FIELD, "§3.4", "主诊断有且只有一个，否则校验不通过"), False)

# 离院方式联动 §3.4
add("G-P04", "structural", "QC-DISCHARGE-LINK",
    I(list_=blank_list(discharge_type="2", receiving_org_name=None, receiving_org_code=None)),
    "明确违规",
    basis(FIELD, "§3.4", "离院方式为 2 或 3 时拟接收机构名称、代码必有值"), False)

# 主手术不唯一 §3.4
add("G-P05", "structural", "QC-PRIMARY-PROC-UNIQUE",
    I(list_=blank_list(procedures=[
        {"seq": "1", "is_primary": True, "name": "手术甲", "code": "81.01", "op_date": "2026-03-03"},
        {"seq": "2", "is_primary": True, "name": "手术乙", "code": "81.02", "op_date": "2026-03-04"},
    ])), "明确违规",
    basis(FIELD, "§3.4", "手术操作不为空时主手术操作有且只有一个"), False)

# 名称与代码不成对 §5（qc-006）
add("G-P06", "structural", "CODE-NAME-PAIR",
    I(list_=blank_list(diagnoses=[
        {"seq": "1", "is_primary": True, "name": "肺炎", "code": None},
    ])), "明确违规",
    basis(CODE, "§5", "疾病诊断统一用医保 ICD-10 版，须同时填名称与代码"), False)

# 限定医院类型级别 §4.3（fraud-009）
add("G-P07", "dictionary", "NEG-4.3-HOSPITAL-LEVEL",
    I(list_=blank_list(hospital_level="一级"),
      catalog=[{"code": "0301", "limit_note": "限二级及以上医疗机构", "version": "2026Q1",
                "valid_from": "2026-01-01", "valid_to": "2026-12-31"}]),
    "明确违规",
    basis(NEG, "§4.3", '限定医院类型级别：如"二级及以上医疗机构"限定与实际机构级别比对；'), False)

# 限儿童 §4.4
add("G-P08", "dictionary", "NEG-4.4-PEDIATRIC",
    I(list_=blank_list(patient_age=45),
      catalog=[{"code": "0301", "limit_note": "限儿童", "version": "2026Q1",
                "valid_from": "2026-01-01", "valid_to": "2026-12-31"}]),
    "明确违规",
    basis(NEG, "§4.4", "限儿童：目录限新生儿、限儿童支付的药品与项目；"), False)

# 限性别 §4.5（qc-007）
add("G-P09", "dictionary", "NEG-4.5-GENDER",
    I(list_=blank_list(patient_gender="男"),
      catalog=[{"code": "0301", "limit_note": "限女性", "version": "2026Q1",
                "valid_from": "2026-01-01", "valid_to": "2026-12-31"}]),
    "明确违规",
    basis(NEG, "§4.5", "限定性别：目录性别限定药品与项目；"), False)

# 超限定频次 §4.7
add("G-P10", "dictionary", "NEG-4.7-FREQUENCY",
    I(charges=[charge(charge_seq=str(i), charge_date="2026-03-05") for i in range(1, 6)],
      catalog=[{"code": "0301", "limit_note": "限定频次:3次/住院周期", "version": "2026Q1",
                "valid_from": "2026-01-01", "valid_to": "2026-12-31"}]),
    "明确违规",
    basis(NEG, "§4.7", "超限定频次：诊疗项目在时间区间内使用频次超规。"), False)

# 14 类金额不平 §1
bad_fee = blank_list()["fee_amounts"].copy()
bad_fee["化验费"] = "660.00"
add("G-P11", "reconciliation", "REC-14-FEE-SUM",
    I(list_=blank_list(fee_amounts=bad_fee)), "明确违规",
    basis(FIELD, "§1", "与医疗住院收费票据口径一致：金额合计、甲乙类/自费/其他、14 类费用"), False)

# 甲乙类合计不平 §1
add("G-P12", "reconciliation", "REC-CLASS-SUM",
    I(list_=blank_list(class_b_amount="900.00")), "明确违规",
    basis(FIELD, "§1", "甲乙类 + 自费 + 其他 = 金额合计"), False)

# 超标准收费（按日计费超住院天数）§3.3
add("G-P13", "dictionary", "NEG-3.3-OVER-STANDARD",
    I(payload={"quantity": 12, "stay_days": 9}), "明确违规",
    basis(NEG, "§3.3", "按日计费项目收费数量大于实际住院天数"), False)

# 重复收费 §3.3
add("G-P14", "dictionary", "NEG-3.3-REPEAT-CHARGE",
    I(payload={"included_codes": ["0301", "0302"], "charged_codes": ["0301", "0302"]}),
    "明确违规",
    basis(NEG, "§3.3", "已收取某诊疗项目费用，再单独收取该项目内涵或步骤已包含的相关项目费用。"), False)

# 语义类：分解住院 §3.1
add("G-P15", "semantic", "NEG-3.1-SPLIT-STAY",
    I(events=[{"admit": "2026-03-01", "discharge": "2026-03-02", "mdc": "呼吸"},
              {"admit": "2026-03-04", "discharge": "2026-03-20", "mdc": "呼吸"}]),
    "可疑",
    basis(NEG, "§3.1", "慢性疾病患者（非急性期）非计划在同一或不同机构高频次重复住院；"), False)

# 语义类：挂床 §3.2
add("G-P16", "semantic", "NEG-3.2-FAKE-BED",
    I(payload={"absence_days": 7, "stay_days": 9}), "可疑",
    basis(NEG, "§3.2", "住院期间在单位上班或回家休养。"), False)

# 语义类：串换项目 §3.4
add("G-P17", "semantic", "NEG-3.4-SWAP",
    I(model={"verdict": "可疑", "basis_quote": "费用清单记录与上传项目不一致"}), "可疑",
    basis(NEG, "§3.4", "将不能报销项目变通为能报销项目上传并实现报销。"), False)

# 语义类：虚构项目 §3.6
add("G-P18", "semantic", "NEG-3.6-FABRICATE",
    I(model={"verdict": "可疑", "basis_quote": "只下医嘱不做检查治疗"}), "可疑",
    basis(NEG, "§3.6", "只下医嘱不做检查治疗；没有治疗设备而虚构项目收费；费用清单记录与医嘱或实际使用不符。"), False)

# 语义类：过度检查 §3.5
add("G-P19", "semantic", "NEG-3.5-OVERTREAT",
    I(model={"verdict": "可疑", "basis_quote": "无明显指征开展大型医用设备检查"}), "可疑",
    basis(NEG, "§3.5", "无明显指征开展大型医用设备检查、检验检查；"), False)

# 非目录项目 §4.1
add("G-P20", "dictionary", "NEG-4.1-NONCATALOG",
    I(catalog=[{"code": "0301", "limit_note": "自费", "version": "2026Q1",
                "valid_from": "2026-01-01", "valid_to": "2026-12-31"}]),
    "明确违规",
    basis(NEG, "§4.1", "自费或限工伤/限生育的药品与项目纳入基本医保报销；"), False)

# 限定适应症 §4.2（fraud-008）
add("G-P21", "dictionary", "NEG-4.2-INDICATION",
    I(catalog=[{"code": "0301", "limit_note": "限适应症:恶性肿瘤", "version": "2026Q1",
                "valid_from": "2026-01-01", "valid_to": "2026-12-31"}],
      payload={"indication": "社区获得性肺炎"}),
    "明确违规",
    basis(NEG, "§4.2", "限定适应症用药：目录备注的限定适应症与使用条件；"), False)

# 目录限定但解析不出应该不可判定（负例，见 N17）

# ---------------------------------------------------------------------------
# 负例：应判「合规 / 不可判定」（is_negative=True）
# ---------------------------------------------------------------------------

# 同病种合理用药，日期在住院期间 → 合规
add("G-N01", "dictionary", "NEG-4.6-CHARGE-DATE",
    I(charges=[charge(charge_date="2026-03-05")]), "合规",
    basis(NEG, "§4.6", "费用发生日期超出住院日期范围才算违规"), True)

# 正常转科 / 正常日间手术 → 合规（fraud-002 负例，纯时间规则会误伤）
add("G-N02", "semantic", "NEG-3.1-SPLIT-STAY",
    I(events=[{"admit": "2026-03-01", "discharge": "2026-03-02", "transfer": True},
              {"admit": "2026-03-02", "discharge": "2026-03-20", "transfer": True}]),
    "合规",
    basis(NEG, "§3.1", "同一医院以转科治疗形式重新办理出入院手续才视为分解住院"), True)

add("G-N03", "structural", "QC-DAY-SURGERY",
    I(list_=blank_list(stay_days=1, discharge_type="1")), "合规",
    basis(FIELD, "§2", "住院医疗类型（1 住院 / 2 日间手术）"), True)

# 目录限定但本院级别符合 → 合规（fraud-009 负例）
add("G-N04", "dictionary", "NEG-4.3-HOSPITAL-LEVEL",
    I(list_=blank_list(hospital_level="三级"),
      catalog=[{"code": "0301", "limit_note": "限二级及以上医疗机构", "version": "2026Q1",
                "valid_from": "2026-01-01", "valid_to": "2026-12-31"}]),
    "合规",
    basis(NEG, "§4.3", "二级及以上医疗机构限定与实际机构级别比对，符合则不违规"), True)

add("G-N05", "dictionary", "NEG-4.4-PEDIATRIC",
    I(list_=blank_list(patient_age=5),
      catalog=[{"code": "0301", "limit_note": "限儿童", "version": "2026Q1",
                "valid_from": "2026-01-01", "valid_to": "2026-12-31"}]),
    "合规",
    basis(NEG, "§4.4", "限儿童与患者年龄相符则不违规"), True)

add("G-N06", "dictionary", "NEG-4.5-GENDER",
    I(list_=blank_list(patient_gender="女"),
      catalog=[{"code": "0301", "limit_note": "限女性", "version": "2026Q1",
                "valid_from": "2026-01-01", "valid_to": "2026-12-31"}]),
    "合规",
    basis(NEG, "§4.5", "限定性别与患者性别相符则不违规"), True)

# 字段缺失应判不出 → 不可判定
add("G-N07", "dictionary", "NEG-4.6-CHARGE-DATE",
    I(charges=[charge(charge_date=None)]), "不可判定",
    basis(NEG, "§4.6", "费用发生日期缺失，无法比对住院期间"), True)

add("G-N08", "dictionary", "NEG-4.6-CHARGE-DATE",
    I(list_=blank_list(admit_date=None, discharge_date=None)), "不可判定",
    basis(NEG, "§4.6", "住院起止日期缺失，无法比对费用日期"), True)

# 目录版本未登记 → 不可判定
add("G-N09", "dictionary", "NEG-4.2-INDICATION",
    I(catalog_version="2099Q4",
      catalog=[{"code": "0301", "limit_note": "限适应症:恶性肿瘤", "version": "2099Q4",
                "valid_from": "2099-01-01", "valid_to": "2099-12-31"}],
      payload={"indication": "肺炎"}), "不可判定",
    basis(NEG, "§4.2", "目标统筹区目录版本未登记即不判"), True)

# 本院级别码缺失 → 不可判定
add("G-N10", "dictionary", "NEG-4.3-HOSPITAL-LEVEL",
    I(list_=blank_list(hospital_level=None),
      catalog=[{"code": "0301", "limit_note": "限二级及以上医疗机构", "version": "2026Q1",
                "valid_from": "2026-01-01", "valid_to": "2026-12-31"}]), "不可判定",
    basis(NEG, "§4.3", "本院级别码缺失，无法比对限定级别"), True)

# 限定备注解析不出 → 不可判定
add("G-N11", "dictionary", "NEG-4.4-PEDIATRIC",
    I(catalog=[{"code": "0301", "limit_note": "按统筹区另行规定", "version": "2026Q1",
                "valid_from": "2026-01-01", "valid_to": "2026-12-31"}]), "不可判定",
    basis(NEG, "§4.4", "限定备注解析不出，判不可判定不猜"), True)

# 口径冲突 → 应拒判
add("G-N12", "dictionary", "NEG-4.7-FREQUENCY",
    I(payload={"frequency_conflict": True}), "不可判定",
    basis(NEG, "§4.7", "口径冲突导致应拒判"), True)

# 缺费用类别 → 不可判定（不按 0）
add("G-N13", "reconciliation", "REC-14-FEE-SUM",
    I(list_=blank_list(fee_amounts={
        "床位费": "90.00", "诊察费": "60.00",
    })), "不可判定",
    basis(FIELD, "§1", "缺失任一费用类时判不可判定，不按 0 处理"), True)

# 甲乙类合计缺类 → 不可判定
add("G-N14", "reconciliation", "REC-CLASS-SUM",
    I(list_=blank_list(other_amount=None)), "不可判定",
    basis(FIELD, "§1", "甲乙类 + 自费 + 其他 = 金额合计，缺类不按 0 处理"), True)

# 浮点舍入容差内 → 合规（不作为违规）
add("G-N15", "reconciliation", "REC-14-FEE-SUM",
    I(list_=blank_list(total_amount="2320.01")), "合规",
    basis(FIELD, "§1", "金额按分比较，允许舍入容差"), True)

# 禁止互校：清单主诊断与首页主诊断不同 → 必须合规
add("G-N16", "structural", "NO-CROSS-CHECK",
    I(list_=blank_list(homepage_primary_diagnosis="另编码",
                      diagnoses=[{"seq": "1", "is_primary": True, "name": "肺炎", "code": "J18.9"}])),
    "合规",
    basis(FIELD, "§4", "结算清单主要诊断与病案首页主要诊断可以不同，不能据此校验"), True)

# 重复收费字典不齐 → 不可判定
add("G-N17", "dictionary", "NEG-3.3-REPEAT-CHARGE",
    I(payload={"included_codes": [], "charged_codes": ["0301", "0302"]}), "不可判定",
    basis(NEG, "§3.3", "重复收费内涵包含字典不齐即降级不可判定"), True)

# 实体绑定：零匹配 → 不可判定
add("G-N18", "binding", "BIND-AMBIGUOUS",
    I(mappings={}), "不可判定",
    basis(FIELD, "§2", "与 HIS 住院流水按院内映射键绑定，零映射判不可判定"), True)

# 实体绑定：多匹配 → 不可判定
add("G-N19", "binding", "BIND-AMBIGUOUS",
    I(mappings={"<EX-L-001>|1|0301": ["<EX-V-001>", "<EX-V-002>"]}), "不可判定",
    basis(FIELD, "§2", "映射到多个住院流水判不可判定，不猜"), True)

# 模型不可达 → 语义类不可判定，不误标合规
add("G-N20", "semantic", "NEG-3.4-SWAP",
    I(model={"verdict": "模型不可达"}), "不可判定",
    basis(NEG, "§3.4", "模型不可达时语义类规则判不可判定，不计入合规"), True)

# 语义类负例：证据一致 → 合规
add("G-N21", "semantic", "NEG-3.6-FABRICATE",
    I(model={"verdict": "合规", "basis_quote": "费用清单记录与医嘱一致"}), "合规",
    basis(NEG, "§3.6", "费用清单记录与医嘱或实际使用一致则不违规"), True)

# 挂床负例：有在院证据
add("G-N22", "semantic", "NEG-3.2-FAKE-BED",
    I(payload={"absence_days": 0, "stay_days": 9}), "合规",
    basis(NEG, "§3.2", "住院期间在院接受治疗则不违规"), True)

# 过度检查负例：有指征
add("G-N23", "semantic", "NEG-3.5-OVERTREAT",
    I(model={"verdict": "合规", "basis_quote": "有检查指征"}), "合规",
    basis(NEG, "§3.5", "有明显指征的检查不违规"), True)

# 正常日间手术分区互斥
add("G-N24", "structural", "QC-SECTION-EXCLUSIVE",
    I(list_=blank_list()), "合规",
    basis(FIELD, "§2", "住院患者无需填报门诊慢特病诊疗信息"), True)

# 名称代码成对 → 合规
add("G-N25", "structural", "CODE-NAME-PAIR",
    I(list_=blank_list()), "合规",
    basis(CODE, "§5", "名称与代码同时填报则不违规"), True)

# 14 类合计平 → 合规
add("G-N26", "reconciliation", "REC-14-FEE-SUM",
    I(list_=blank_list()), "合规",
    basis(FIELD, "§1", "Σ14 类 = 金额合计则不违规"), True)

# 甲乙类合计平 → 合规
add("G-N27", "reconciliation", "REC-CLASS-SUM",
    I(list_=blank_list()), "合规",
    basis(FIELD, "§1", "甲乙类 + 自费 + 其他 = 合计则不违规"), True)

# 非目录负例：自费项目未纳入基金结算
add("G-N28", "dictionary", "NEG-4.1-NONCATALOG",
    I(payload={"paid_by_fund": False}), "合规",
    basis(NEG, "§4.1", "自费项目未纳入基本医保报销则不违规"), True)

# 超标准收费负例：数量等于住院天数
add("G-N29", "dictionary", "NEG-3.3-OVER-STANDARD",
    I(payload={"quantity": 9, "stay_days": 9}), "合规",
    basis(NEG, "§3.3", "按日计费数量未超过实际住院天数则不违规"), True)

# 分解住院负例：单次住院
add("G-N30", "semantic", "NEG-3.1-SPLIT-STAY",
    I(events=[{"admit": "2026-03-01", "discharge": "2026-03-20", "mdc": "呼吸"}]), "合规",
    basis(NEG, "§3.1", "单次住院不构成分解住院"), True)

# 主诊断唯一 → 合规
add("G-N31", "structural", "QC-PRIMARY-DIAG-UNIQUE",
    I(list_=blank_list()), "合规",
    basis(FIELD, "§3.4", "主诊断唯一则校验通过"), True)

# 离院方式1不需接收机构 → 合规
add("G-N32", "structural", "QC-DISCHARGE-LINK",
    I(list_=blank_list(discharge_type="1")), "合规",
    basis(FIELD, "§3.4", "离院方式非 2/3 时不要求拟接收机构"), True)

# 主手术唯一 → 合规
add("G-N33", "structural", "QC-PRIMARY-PROC-UNIQUE",
    I(list_=blank_list(procedures=[
        {"seq": "1", "is_primary": True, "name": "手术甲", "code": "81.01", "op_date": "2026-03-03"},
    ])), "合规",
    basis(FIELD, "§3.4", "手术操作非空且主手术唯一则校验通过"), True)

# 限定适应症相符 → 合规
add("G-N34", "dictionary", "NEG-4.2-INDICATION",
    I(catalog=[{"code": "0301", "limit_note": "限适应症:恶性肿瘤", "version": "2026Q1",
                "valid_from": "2026-01-01", "valid_to": "2026-12-31"}],
      payload={"indication": "恶性肿瘤"}), "合规",
    basis(NEG, "§4.2", "限定适应症与诊断相符则不违规"), True)

# 串换项目负例：证据一致
add("G-N35", "semantic", "NEG-3.4-SWAP",
    I(model={"verdict": "合规", "basis_quote": "三方一致"}), "合规",
    basis(NEG, "§3.4", "费用行与医嘱、执行记录一致则不违规"), True)

# 频次未超限 → 合规
add("G-N36", "dictionary", "NEG-4.7-FREQUENCY",
    I(charges=[charge(charge_seq=str(i), charge_date="2026-03-05") for i in range(1, 3)],
      catalog=[{"code": "0301", "limit_note": "限定频次:3次/住院周期", "version": "2026Q1",
                "valid_from": "2026-01-01", "valid_to": "2026-12-31"}]), "合规",
    basis(NEG, "§4.7", "使用频次未超过限定次数则不违规"), True)

# ---------------------------------------------------------------------------
# 官方锚点 18 条（不可改写子集，逐条保留原始条款锚点）
# ---------------------------------------------------------------------------

OFFICIAL_BASIS = {
    "qc-001": basis(FIELD, "§3.4", "主诊断有且只有一个，否则校验不通过"),
    "qc-002": basis(FIELD, "§3.4", "手术操作不为空时主手术操作有且只有一个"),
    "qc-003": basis(FIELD, "§3.4", "离院方式为 2 或 3 时拟接收机构名称、代码必有值"),
    "qc-004": basis(NEG, "§4.6", "费用日期不在住院期间：费用发生日期超出住院日期范围，或一次性补传费用明细；"),
    "qc-005": basis(CODE, "§1", "1 字母+2 数字类目 + 亚目 + 延拓码共 6 位结构合规"),
    "qc-006": basis(CODE, "§5", "填写疾病诊断、手术及操作项目时应当同时填写名称及代码"),
    "qc-007": basis(CODE, "§5", "生殖系统诊断按性别分流，男性出现女性专属诊断不符"),
    "qc-008": basis(FIELD, "§2", "日间手术走住院分区；门诊慢特病患者无需填报住院诊疗信息，反之亦然"),
    "fraud-001": basis(NEG, "§3.1", "同院短时间同病种非计划再入院"),
    "fraud-002": basis(NEG, "§3.1", "正常转科，不构成分解住院（重新办理出入院的转科才构成）"),
    "fraud-003": basis(NEG, "§3.3", "已收取某诊疗项目费用，再单独收取该项目内涵已包含的相关费用"),
    "fraud-004": basis(NEG, "§3.3", "按日计费项目收费数量大于实际住院天数"),
    "fraud-005": basis(NEG, "§3.3", "将一个项目内涵、步骤分解为若干项目分别收费"),
    "fraud-006": basis(NEG, "§3.4", "将不能报销项目变通为能报销项目上传并实现报销"),
    "fraud-007": basis(NEG, "§3.6", "费用清单记录与医嘱或实际使用不符"),
    "fraud-008": basis(NEG, "§4.2", "违反限定适应症（条件）用药"),
    "fraud-009": basis(NEG, "§4.3", "限定医院类型级别不符"),
    "fraud-010": basis(NEG, "§3.2", "住院期间不在院接受治疗/回家休养"),
}

# 官方锚点的结构化输入：按各自场景构造，使判定内核可稳定消费
OFFICIAL_INPUT = {
    "qc-001": I(list_=blank_list(diagnoses=[
        {"seq": "1", "is_primary": True, "name": "肺炎", "code": "J18.9"},
        {"seq": "2", "is_primary": True, "name": "支气管炎", "code": "J20.9"}])),
    "qc-002": I(list_=blank_list(procedures=[
        {"seq": "1", "is_primary": True, "name": "手术甲", "code": "81.01", "op_date": "2026-03-03"},
        {"seq": "2", "is_primary": True, "name": "手术乙", "code": "81.02", "op_date": "2026-03-04"}])),
    "qc-003": I(list_=blank_list(discharge_type="2")),
    "qc-004": I(charges=[charge(charge_date="2026-03-15")]),
    "qc-005": I(list_=blank_list(diagnoses=[
        {"seq": "1", "is_primary": True, "name": "肺炎", "code": "J18.9"}])),
    "qc-006": I(list_=blank_list(diagnoses=[
        {"seq": "1", "is_primary": True, "name": "肺炎", "code": None}])),
    "qc-007": I(list_=blank_list(patient_gender="男"),
                catalog=[{"code": "0301", "limit_note": "限女性", "version": "2026Q1",
                          "valid_from": "2026-01-01", "valid_to": "2026-12-31"}]),
    "qc-008": I(list_=blank_list()),
    "fraud-001": I(events=[{"admit": "2026-03-01", "discharge": "2026-03-03", "mdc": "呼吸"},
                           {"admit": "2026-03-03", "discharge": "2026-03-20", "mdc": "呼吸"}]),
    "fraud-002": I(events=[{"admit": "2026-03-01", "discharge": "2026-03-02", "transfer": True},
                           {"admit": "2026-03-02", "discharge": "2026-03-20", "transfer": True}]),
    "fraud-003": I(payload={"included_codes": ["0301", "0302"], "charged_codes": ["0301", "0302"]}),
    "fraud-004": I(payload={"quantity": 12, "stay_days": 9}),
    "fraud-005": I(payload={"split_pattern": True}),
    "fraud-006": I(model={"verdict": "可疑", "basis_quote": "不能报销项目变通上传"}),
    "fraud-007": I(model={"verdict": "可疑", "basis_quote": "费用清单与医嘱不符"}),
    "fraud-008": I(catalog=[{"code": "0301", "limit_note": "限适应症:恶性肿瘤", "version": "2026Q1",
                             "valid_from": "2026-01-01", "valid_to": "2026-12-31"}],
                   payload={"indication": "肺炎"}),
    "fraud-009": I(list_=blank_list(hospital_level="一级"),
                   catalog=[{"code": "0301", "limit_note": "限二级及以上医疗机构", "version": "2026Q1",
                             "valid_from": "2026-01-01", "valid_to": "2026-12-31"}]),
    "fraud-010": I(payload={"absence_days": 7, "stay_days": 9}),
}

OFFICIAL_RULES = {
    "qc-001": "QC-PRIMARY-DIAG-UNIQUE", "qc-002": "QC-PRIMARY-PROC-UNIQUE",
    "qc-003": "QC-DISCHARGE-LINK", "qc-004": "NEG-4.6-CHARGE-DATE",
    "qc-005": "CODE-ICD-STRUCTURE", "qc-006": "CODE-NAME-PAIR",
    "qc-007": "NEG-4.5-GENDER", "qc-008": "QC-SECTION-EXCLUSIVE",
    "fraud-001": "NEG-3.1-SPLIT-STAY", "fraud-002": "NEG-3.1-SPLIT-STAY",
    "fraud-003": "NEG-3.3-REPEAT-CHARGE", "fraud-004": "NEG-3.3-OVER-STANDARD",
    "fraud-005": "NEG-3.3-SPLIT-ITEM", "fraud-006": "NEG-3.4-SWAP",
    "fraud-007": "NEG-3.6-FABRICATE", "fraud-008": "NEG-4.2-INDICATION",
    "fraud-009": "NEG-4.3-HOSPITAL-LEVEL", "fraud-010": "NEG-3.2-FAKE-BED",
}

# 官方锚点 expected_verdict：qc-005/008 与 fraud-002 判合规，其余违规→明确违规或可疑
OFFICIAL_VERDICT = {
    "qc-001": "明确违规", "qc-002": "明确违规", "qc-003": "明确违规",
    "qc-004": "明确违规", "qc-005": "合规", "qc-006": "明确违规",
    "qc-007": "明确违规", "qc-008": "合规",
    "fraud-001": "可疑", "fraud-002": "合规", "fraud-003": "明确违规",
    "fraud-004": "明确违规", "fraud-005": "明确违规", "fraud-006": "可疑",
    "fraud-007": "可疑", "fraud-008": "明确违规", "fraud-009": "明确违规",
    "fraud-010": "可疑",
}

OFFICIAL_CATEGORY = {
    **{k: "structural" for k in ["qc-001", "qc-002", "qc-003", "qc-005", "qc-006", "qc-008"]},
    "qc-004": "dictionary", "qc-007": "dictionary",
    **{k: "semantic" for k in ["fraud-001", "fraud-002", "fraud-006", "fraud-007", "fraud-010"]},
    **{k: "dictionary" for k in ["fraud-003", "fraud-004", "fraud-005", "fraud-008", "fraud-009"]},
}

def _load_official_raw() -> dict[str, dict]:
    """从 domain/cases 读原始锚点，逐字保留进金标准，供 loader 校验不可改写。"""
    domain_dir = HERE.parent.parent.parent / "domain" / "cases"
    raw: dict[str, dict] = {}
    for name in ("settlement_qc_cases.json", "fraud_review_cases.json"):
        path = domain_dir / name
        if path.is_file():
            for item in json.loads(path.read_text(encoding="utf-8")).get("cases", []):
                raw[item["case_id"]] = item
    return raw


OFFICIAL_RAW = _load_official_raw()

for cid in sorted(OFFICIAL_BASIS):
    verdict = OFFICIAL_VERDICT[cid]
    add(cid, OFFICIAL_CATEGORY[cid], OFFICIAL_RULES[cid], OFFICIAL_INPUT[cid],
        verdict, OFFICIAL_BASIS[cid], verdict in ("合规", "不可判定"), source="official_case")
    # 逐字保留原始条款锚点与 expect，供 id17 loader 校验不可改写
    CASES[-1]["official_raw"] = OFFICIAL_RAW.get(cid)


def main() -> None:
    lines = [json.dumps(c, ensure_ascii=False) for c in CASES]
    (HERE / "cases.jsonl").write_text("\n".join(lines) + "\n", encoding="utf-8")
    neg = sum(1 for c in CASES if c["is_negative"])
    print(f"写入 {len(CASES)} 条金标准；负例 {neg} 条（{neg / len(CASES):.2%}）")


if __name__ == "__main__":
    main()
