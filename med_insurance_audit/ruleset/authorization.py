"""授权规则编译：目录段 / 字段段就近命中 → 取最具体规则 → 命中不到即拒。

复用参考实现语义：
- github_ref/PySyft/.../engine/tree.py 的 ACLTree.get_nearest_node()（按路径分段走树取最近的带规则节点）
- github_ref/PySyft/.../engine/service.py 的 ACLService.can_access()（owner 直通；命中不到规则返回 False，即默认拒）

角色表不硬编码在代码里，从 ruleset.yaml 的 authorization 段装载。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Optional

OWNER_ROLE = "医保办"
DEFAULT_ROLES = ("医保办", "审核员", "第三方")


@dataclass(frozen=True)
class AccessDecision:
    allowed: bool
    matched_path: str = ""
    rule_id: str = ""
    reason: str = ""


@dataclass
class _Node:
    allow: Optional[bool] = None
    rule_id: str = ""
    children: dict[str, "_Node"] = field(default_factory=dict)


class AuthorizationTree:
    """按字段路径分段的授权树；命中最近的带规则节点，未命中默认拒。"""

    def __init__(self):
        self._roots: dict[str, _Node] = {}

    def add_rule(self, role: str, path: str, allow: bool, rule_id: str = "") -> None:
        parts = [p for p in path.split(".") if p]
        if not parts:
            return
        node = self._roots.setdefault(role, _Node())
        for part in parts:
            node = node.children.setdefault(part, _Node())
        node.allow = allow
        node.rule_id = rule_id

    def can_access(self, role: str, field_path: str, *, owner: bool = False) -> AccessDecision:
        """判定角色能否访问字段路径。owner 直通；命中不到规则默认拒。"""
        if owner or role == OWNER_ROLE:
            return AccessDecision(True, field_path, "", "owner 直通")
        root = self._roots.get(role)
        if root is None:
            return AccessDecision(False, "", "", f"角色「{role}」无授权规则，默认拒")
        parts = [p for p in field_path.split(".") if p]
        node = root
        matched: list[str] = []
        best: Optional[tuple[bool, str, str]] = None  # (allow, path, rule_id)
        # 根节点自身规则
        if node.allow is not None:
            best = (node.allow, "", node.rule_id)
        for part in parts:
            child = node.children.get(part)
            if child is None:
                break
            node = child
            matched.append(part)
            if node.allow is not None:
                best = (node.allow, ".".join(matched), node.rule_id)
        if best is None:
            return AccessDecision(False, "", "", "整条路径未命中授权规则，默认拒")
        allow, path, rid = best
        return AccessDecision(allow, path, rid, "命中最近授权节点" if allow else "命中拒绝规则")


def compile_authorization(document: dict[str, Any]) -> AuthorizationTree:
    """从 ruleset.yaml 的 authorization 段编译授权树。

    格式：authorization: {角色: [{path: 字段段路径, allow: true/false, id: 规则id}, ...]}
    """
    tree = AuthorizationTree()
    auth = (document or {}).get("authorization") or {}
    for role, entries in auth.items():
        if not isinstance(entries, list):
            continue
        for entry in entries:
            if not isinstance(entry, dict):
                continue
            path = str(entry.get("path") or "")
            allow = bool(entry.get("allow", False))
            tree.add_rule(str(role), path, allow, str(entry.get("id") or ""))
    return tree
