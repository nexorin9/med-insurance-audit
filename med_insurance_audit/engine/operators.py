"""判定算子注册表。

规则集里的 ``operator`` 字段指向这里注册的算子；算子拿到「一条费用行 +
它所属的结算清单 + 规则条目」，返回证据与结论等级。

规则集与算子分离：政策岗改措辞只动 ruleset.yaml，判定逻辑改在算子里，
两边互不覆盖。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable, Optional

from ..models import ChargeLine, SettlementList
from ..ruleset.loader import Rule
from .findings import OperatorResult


@dataclass
class RuleContext:
    """一条费用行及其上下文。"""

    charge_line: ChargeLine
    settlement_list: Optional[SettlementList]
    lists_by_no: dict[str, list[SettlementList]]
    # 字典层与语义层上下文（id29/30/33）：目录条目、版本、患者/本院属性、外部事实
    catalog: tuple[dict, ...] = ()
    catalog_version: str = ""
    registered_catalog_versions: frozenset[str] = frozenset({"2026Q1"})
    context: dict = field(default_factory=dict)


Operator = Callable[[RuleContext, Rule], list[OperatorResult]]

_REGISTRY: dict[str, Operator] = {}


def register_operator(name: str) -> Callable[[Operator], Operator]:
    """注册一个判定算子。"""

    def decorator(func: Operator) -> Operator:
        if name in _REGISTRY:
            raise ValueError(f"判定算子重复注册：{name}")
        _REGISTRY[name] = func
        return func

    return decorator


def get_operator(name: str) -> Operator:
    """取判定算子；未注册即报错（规则集引用了不存在的算子属于配置错误）。"""
    try:
        return _REGISTRY[name]
    except KeyError:
        known = "、".join(sorted(_REGISTRY)) or "（无）"
        raise KeyError(f"未注册的判定算子：{name}；已注册算子：{known}") from None


def registered_operators() -> tuple[str, ...]:
    return tuple(sorted(_REGISTRY))
