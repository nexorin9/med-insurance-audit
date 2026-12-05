"""规则集自检：条款可编译 / 版本已 bump / 目录字典版本已登记 / 依据锚点非空。

与 CLI 的 doctor 子命令区分：本模块查规则集本身（ruleset-check），
CLI doctor 查环境与连通性。自检失败退出码非零，不产出结论包。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from ..errors import RulesetError
from .catalog import load_catalog
from .compiler import compile_rule
from .fingerprint import guard_bump
from .loader import RuleSet, load_ruleset

BUILTIN_OPERATORS_NOTE = "builtin 算子按注册表校验"


@dataclass(frozen=True)
class CheckItem:
    name: str
    passed: bool
    detail: str
    rule_id: str = ""


@dataclass(frozen=True)
class RulesetCheck:
    items: tuple[CheckItem, ...]
    passed: bool
    rule_count: int

    @property
    def failures(self) -> tuple[CheckItem, ...]:
        return tuple(item for item in self.items if not item.passed)


def check_ruleset(ruleset_dir: Path) -> RulesetCheck:
    """跑四项自检；任一项失败即整体不通过，逐条报告规则 id。"""
    items: list[CheckItem] = []
    ruleset: RuleSet | None = None
    try:
        ruleset = load_ruleset(ruleset_dir)
        items.append(CheckItem("规则集装载", True, f"装载 {len(ruleset.rules)} 条规则"))
    except RulesetError as exc:
        items.append(CheckItem("规则集装载", False, str(exc)))
        return RulesetCheck(tuple(items), False, 0)

    # 1) 规则条目可编译
    for rule in ruleset.rules:
        try:
            compile_rule(
                {
                    "id": rule.id, "verdict": rule.verdict,
                    "required_fields": list(rule.required_fields),
                    "basis_clause": rule.basis_clause, "basis_quote": rule.basis_quote,
                    "operator_type": "builtin", "line_no": rule.line_no,
                }
            )
            items.append(CheckItem("规则可编译", True, f"{rule.id} 编译通过", rule.id))
        except RulesetError as exc:
            items.append(CheckItem("规则可编译", False, str(exc), rule.id))

    # 2) 版本已 bump（内容变化但版本号未变 → 失败）
    try:
        record = guard_bump(ruleset, ruleset_dir)
        items.append(CheckItem("版本已 bump", True, f"指纹 {record.fingerprint[:12]}… 版本 {record.version}"))
    except RulesetError as exc:
        items.append(CheckItem("版本已 bump", False, str(exc)))

    # 3) 目录字典版本已登记
    state = load_catalog(ruleset_dir, ruleset)
    items.append(CheckItem(
        "目录字典版本登记", state.version_registered,
        f"声明 {state.declared_version}；已登记 {'、'.join(sorted(state.registered_versions)) or '（无）'}",
    ))

    # 4) 依据锚点非空
    for rule in ruleset.rules:
        ok = bool(rule.basis_file.strip() and rule.basis_clause.strip() and rule.basis_quote.strip())
        items.append(CheckItem("依据锚点", ok, f"{rule.basis_anchor} / 原文 {'有' if rule.basis_quote.strip() else '缺'}", rule.id))

    return RulesetCheck(tuple(items), all(i.passed for i in items), len(ruleset.rules))


def assert_healthy(ruleset_dir: Path) -> RulesetCheck:
    """自检失败即抛 RulesetError（非零退出码），供出包前调用。"""
    result = check_ruleset(ruleset_dir)
    if not result.passed:
        lines = [f"规则集自检失败（{len(result.failures)} 项）："]
        for item in result.failures:
            lines.append(f"  - [{item.name}] {item.rule_id} {item.detail}")
        raise RulesetError("\n".join(lines))
    return result
