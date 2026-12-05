"""判定内核。

四个层次：结构层（分区硬校验、名称代码成对）、字典层（目录限定、频次、
费用日期）、勾稽层（金额合计）、语义层（需模型）。本轮先落地字典层的
费用日期规则，其余随判定层任务逐条补入。
"""

from .findings import (
    VERDICT_COMPLIANT,
    VERDICT_LEVELS,
    VERDICT_SUSPECT,
    VERDICT_UNDECIDABLE,
    VERDICT_VIOLATION,
    Finding,
    OperatorResult,
)
from .operators import (
    Operator,
    RuleContext,
    get_operator,
    register_operator,
    registered_operators,
)

# 导入即注册判定算子
from . import dictionary as _dictionary  # noqa: E402,F401  (side effect: 注册算子)
from . import structural as _structural  # noqa: E402,F401
from . import reconciliation as _reconciliation  # noqa: E402,F401
from . import binding as _binding  # noqa: E402,F401

__all__ = [
    "Finding",
    "OperatorResult",
    "Operator",
    "RuleContext",
    "get_operator",
    "register_operator",
    "registered_operators",
    "VERDICT_VIOLATION",
    "VERDICT_SUSPECT",
    "VERDICT_UNDECIDABLE",
    "VERDICT_COMPLIANT",
    "VERDICT_LEVELS",
]
