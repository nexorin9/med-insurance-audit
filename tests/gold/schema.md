# 金标准字段定义（人工标注，参与通过判定）

金标准是「判得对」的唯一量尺。它与 `tests/stress/`（生成器造，只做压力与鲁棒性）物理隔离；
生成器产出的数据**禁止**进入本目录，也**禁止**用 stress 结果声称准确率。

## 一条样例的字段

| 字段 | 类型 | 说明 |
|---|---|---|
| `case_id` | string | 唯一，形如 `G-P01`（人工标注）/ `G-N01`（人工负例）/ `qc-004`、`fraud-002`（官方锚点） |
| `category` | string | `dictionary` / `structural` / `reconciliation` / `semantic` / `binding` / `authorization` |
| `rule_id` | string | 期望命中的规则 id；`NO-CROSS-CHECK` 表示禁止互校规则 |
| `input` | object | 结构化判定输入，见下 |
| `expected_verdict` | enum | `明确违规` / `可疑` / `不可判定` / `合规` |
| `expected_basis` | object | `{file, clause, quote}`：依据文件 + 条款号 + 原文摘录，三者缺一不可 |
| `is_negative` | bool | 是否负例（合规 / 应判不出 / 应拒判）。负样本比例须 ≥ 50% |
| `source` | enum | `human_annotated`（人工逐条标注）或 `official_case`（官方锚点，不可改写） |

## `input` 结构（与判定内核内部结构同构）

```json
{
  "list": {
    "list_no": "<EX-L-001>", "diag_seq": "1",
    "admit_date": "2026-03-01", "discharge_date": "2026-03-10",
    "stay_days": 9, "discharge_type": "1",
    "receiving_org_name": null, "receiving_org_code": null,
    "homepage_primary_diagnosis": "另编码",
    "patient_age": 45, "patient_gender": "男", "hospital_level": "三级",
    "diagnoses": [{"seq": "1", "is_primary": true, "name": "…", "code": "…"}],
    "procedures": [],
    "fee_amounts": {"床位费": "100.00", "...": "..."},
    "total_amount": "…", "class_a_amount": "…", "class_b_amount": "…",
    "self_pay_amount": "…", "other_amount": "…"
  },
  "charges": [
    {"list_no": "<EX-L-001>", "charge_seq": "1", "fee_category_code": "0301",
     "fee_category_name": "化验费", "amount": "560.00", "charge_date": "2026-03-15"}
  ],
  "catalog": [
    {"code": "0301", "limit_note": "限二级及以上医疗机构", "version": "2026Q1",
     "valid_from": "2026-01-01", "valid_to": "2026-12-31"}
  ],
  "catalog_version": "2026Q1",
  "mappings": {"<EX-L-001>|1|0301": ["<EX-VISIT-001>"]},
  "events": [{"visit_no": "<EX-VISIT-001>", "admit": "…", "discharge": "…", "mdc": "…"}],
  "model": {"verdict": "可疑", "basis_quote": "…", "confidence": 0.7}
}
```

字段缺失即显式设 `null` 或省略，判定内核据此判「不可判定」，不得默认按 0 或按合规处理。

## 负例必含的六类

1. 同病种合理用药不应被拦；2. 正常转科 / 正常日间手术；3. 目录限定但本院级别符合；
4. 字段缺失导致应判不出；5. 口径冲突导致应判错 / 应拒判；6. 清单主诊断与首页主诊断不同必须判合规。

## 依据文件与条款号

`expected_basis.file` 只使用 `domain/` 下真实存在的文件：
`domain/rules/医保违规负面清单.md`（§3.1–§3.6、§4.1–§4.7）、
`domain/dictionaries/医保结算清单字段规范.md`（§1、§3.4、§4）、
`domain/dictionaries/医保编码规则_ICD与药品.md`（§5，医保发〔2019〕55 号）。
只写「凭经验」的一律退回重标。
