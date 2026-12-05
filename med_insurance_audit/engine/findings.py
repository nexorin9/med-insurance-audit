"""结论数据结构与定级口径。

三级定级贯穿全产品：

* **明确违规** —— 政策类规则，条款原文可直接比对，不需要人再判断；
* **可疑** —— 语义类规则，模型只能出草稿，须人工复核；
* **不可判定** —— 缺字段、口径冲突、字典版本未登记时用这个值，
  **不得**用「合规」代替（合规是「查过且没问题」，不可判定是「没法查」）。

每条结论必须带依据锚点（条款号 + 原文摘录）与原始行号，否则不进产物。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Optional

VERDICT_VIOLATION = "明确违规"
VERDICT_SUSPECT = "可疑"
VERDICT_UNDECIDABLE = "不可判定"
VERDICT_COMPLIANT = "合规"

VERDICT_LEVELS = (VERDICT_VIOLATION, VERDICT_SUSPECT, VERDICT_UNDECIDABLE, VERDICT_COMPLIANT)


@dataclass(frozen=True)
class Finding:
    """一条判定结论。"""

    rule_id: str
    verdict: str
    basis_clause: str
    basis_quote: str
    basis_file: str
    list_no: str
    charge_seq: str
    charge_key: str
    fee_category_code: Optional[str] = None
    fee_category_name: Optional[str] = None
    amount: Optional[str] = None
    summary: str = ""
    evidence_fields: dict[str, str] = field(default_factory=dict)
    confidence: float = 1.0
    need_human_review: bool = False
    source_row: int = 0
    source_file: str = ""

    @property
    def basis_anchor(self) -> str:
        return f"{self.basis_file} {self.basis_clause}"

    def has_basis(self) -> bool:
        """结论是否带齐依据锚点 —— 缺锚点的结论不允许进入产物。"""
        return bool(self.basis_clause.strip()) and bool(self.basis_quote.strip())


@dataclass(frozen=True)
class OperatorResult:
    """判定算子的输出：结论等级 + 证据字段 + 一句话说明。"""

    verdict: str
    evidence: dict[str, str]
    summary: str
    confidence: float = 1.0
    need_human_review: bool = False
    extra: Optional[dict[str, Any]] = None


# ---------------------------------------------------------------------------
# 三级定级策略（id10）：政策类→明确违规 / 语义类→可疑 / 缺字段或口径冲突→不可判定
# ---------------------------------------------------------------------------

RULE_LEVEL_POLICY = "政策类"
RULE_LEVEL_MANAGEMENT = "管理类"
RULE_LEVEL_MEDICAL = "医疗类"
RULE_LEVEL_BEHAVIOR = "行为类"

SEMANTIC_LEVELS = frozenset({RULE_LEVEL_MEDICAL, RULE_LEVEL_BEHAVIOR})


def decide_verdict(
    *,
    rule_level: str,
    data_complete: bool = True,
    conflict: bool = False,
    model_reachable: bool = True,
) -> str:
    """按定级策略给一条规则结论定级。

    - 缺字段（data_complete=False）或口径冲突（conflict=True）→ 不可判定；
    - 语义类（医疗类 / 行为类）→ 可疑（模型只能出草稿，且模型不可达也是不可判定）；
    - 政策类 / 管理类 → 明确违规。
    「不可判定」与「合规」是两种不同取值，不得互相替代。
    """
    if not data_complete or conflict:
        return VERDICT_UNDECIDABLE
    if rule_level in SEMANTIC_LEVELS:
        if not model_reachable:
            return VERDICT_UNDECIDABLE
        return VERDICT_SUSPECT
    return VERDICT_VIOLATION


def assert_basis(finding: Finding) -> Finding:
    """缺依据锚点的结论不允许进入产物 —— 调用方据此拦截并记原因。"""
    if not finding.has_basis():
        raise ValueError(
            f"结论 {finding.rule_id} 缺依据锚点（basis_clause / basis_quote），不允许进入产物"
        )
    return finding
