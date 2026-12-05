"""规则集 schema 定义（条款原文 → 算子 → 所需字段 → 结论等级）。

规则条目与规则集元信息的字段口径集中在此，loader 按此校验；政策岗改
ruleset.yaml 时，缺字段 / 非法等级 / 依据锚点为空都在装载期报错。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

Verdict = Literal["明确违规", "可疑", "不可判定", "合规"]
OperatorType = Literal["exact", "glob", "template", "builtin"]

VALID_VERDICTS = ("明确违规", "可疑", "不可判定", "合规")
VALID_LEVELS = ("政策类", "管理类", "医疗类", "行为类")
VALID_OPERATOR_TYPES = ("exact", "glob", "template", "builtin")


@dataclass(frozen=True)
class RuleMetaSchema:
    """规则集元信息字段口径。"""

    version: str  # 版本号（bump 护栏对照）
    effective_period: str  # 生效期
    catalog_version: str  # 目录字典版本
    settlement_list_spec_version: str  # 结算清单字段规范版本


@dataclass(frozen=True)
class RuleEntrySchema:
    """一条规则条目的字段口径。"""

    id: str
    title: str
    basis_file: str  # 依据文件
    basis_clause: str  # 条款号
    basis_quote: str  # 条款原文摘录
    operator: str  # 判定算子（builtin 名或编译 DSL）
    operator_type: OperatorType
    required_fields: tuple[str, ...]
    verdict: Verdict
    level: str  # 政策类 / 管理类 / 医疗类 / 行为类


REQUIRED_RULE_FIELDS = (
    "id", "title", "basis_file", "basis_clause", "basis_quote",
    "operator", "required_fields", "verdict",
)


def validate_verdict(value: str) -> bool:
    return value in VALID_VERDICTS


def validate_level(value: str) -> bool:
    return not value or value in VALID_LEVELS
