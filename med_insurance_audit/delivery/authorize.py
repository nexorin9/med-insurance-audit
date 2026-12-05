"""交付面 · 授权匹配（id13）：默认拒 + 字段段就近命中 + 三级角色。

结论能放行哪些字段由授权规则集说了算。复用参考实现语义：
- ACLService.can_access()：命中不到规则返回 False（默认拒）
- ACLTree.get_nearest_node()：按字段路径分段走树取最近的带规则节点

角色表从 ruleset.yaml 的 authorization 段装载，不硬编码在代码里。
"""

from __future__ import annotations

from pathlib import Path

import yaml

from ..ruleset.authorization import AuthorizationTree, compile_authorization
from ..ruleset.loader import RuleSet

DEFAULT_ROLES = ("医保办", "审核员", "第三方")


class Authorizer:
    """授权匹配器。"""

    def __init__(self, tree: AuthorizationTree, roles: tuple[str, ...] = DEFAULT_ROLES):
        self.tree = tree
        self.roles = roles

    @classmethod
    def from_ruleset(cls, ruleset: RuleSet) -> "Authorizer":
        """从 ruleset.yaml 读取 authorization 段编译授权树。"""
        document = yaml.safe_load(ruleset.source_path.read_text(encoding="utf-8")) or {}
        tree = compile_authorization(document)
        auth = document.get("authorization") or {}
        roles = tuple(auth.keys()) if auth else DEFAULT_ROLES
        return cls(tree, roles)

    def can_access(self, role: str, field_path: str, *, owner: bool = False):
        """能否放行字段：owner 直通 / 最近节点命中 / 未命中默认拒。"""
        return self.tree.can_access(role, field_path, owner=owner)

    def role_allowed_fields(self, role: str) -> tuple[str, ...]:
        """某角色的可放行字段段（供报告说明）。"""
        return tuple(f"{role}:{'/'.join(self.roles)}")
