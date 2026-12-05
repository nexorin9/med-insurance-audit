"""规则集层 · 编译器：条款原文 → 判定算子（Exact / Glob / 模板三类 matcher）。

复用参考实现语义：github_ref/PySyft/.../engine/compiled_rule.py 的 compile_rule()
（pattern 解析 + access 列表解析）与 engine/matchers.py 的 create_matcher()
（Exact / Glob / Template）。本产品改写为「条款 → 判定算子」编译，算子可选
Exact（等值）/ Glob（通配）/ Template（占位模板）三类。

编译期错误带规则 id 与行号，不留半编译规则。
"""

from __future__ import annotations

import fnmatch
import re
from dataclasses import dataclass, field
from typing import Any, Callable, Optional

from ..errors import RulesetError
from .loader import Rule

Matcher = Callable[[str], bool]


@dataclass(frozen=True)
class CompiledRule:
    """编译产物：可执行算子 + 元信息。"""

    rule_id: str
    line_no: int
    operator_type: str  # exact / glob / template / builtin
    matcher: Optional[Matcher]
    required_fields: frozenset[str]
    required_context: frozenset[str]
    verdict: str
    basis_clause: str
    basis_quote: str
    pattern: str = ""

    def matches(self, value: str) -> bool:
        if self.matcher is None:
            return False
        return self.matcher(value)


def create_matcher(operator_type: str, pattern: str) -> Matcher:
    """Exact / Glob / Template 三类 matcher（边界在编译期校验）。"""
    op = operator_type.strip().lower()
    if op == "exact":
        if not pattern.strip():
            raise RulesetError("Exact 算子 pattern 不能为空")
        needle = pattern.strip()
        return lambda value: value == needle
    if op == "glob":
        if not pattern.strip():
            raise RulesetError("Glob 算子 pattern 不能为空")
        if pattern.count("[") != pattern.count("]"):
            raise RulesetError(f"非法 Glob pattern「{pattern}」：方括号不配对")
        try:
            re.compile(fnmatch.translate(pattern))
        except re.error as exc:
            raise RulesetError(f"非法 Glob pattern「{pattern}」：{exc}") from exc
        return lambda value: fnmatch.fnmatchcase(value, pattern)
    if op == "template":
        if "{" not in pattern or "}" not in pattern:
            raise RulesetError(f"模板 pattern 缺占位符：{pattern}")
        placeholders = re.findall(r"\{(\w+)\}", pattern)
        if not placeholders:
            raise RulesetError(f"模板 pattern 占位符非法：{pattern}")
        regex = "^" + re.sub(r"\{(\w+)\}", r"(?P<\1>.+)", re.escape(pattern).replace(r"\{", "{").replace(r"\}", "}")) + "$"
        try:
            compiled = re.compile(regex)
        except re.error as exc:
            raise RulesetError(f"非法模板 pattern「{pattern}」：{exc}") from exc
        return lambda value: bool(compiled.match(value))
    raise RulesetError(f"未知算子类型：{operator_type}（只允许 exact / glob / template / builtin）")


def compile_rule(entry: dict[str, Any], *, rule_id: str = "", line_no: int = 0) -> CompiledRule:
    """把一条规则条目编译成可执行判定算子。

    编译失败即抛 RulesetError（带规则 id 与行号），不产出半成品对象。
    """
    rid = str(entry.get("id") or rule_id or "<无 id>")
    ln = int(entry.get("line_no") or line_no or 0)

    # verdict 合法
    verdict = str(entry.get("verdict") or "")
    if verdict not in ("明确违规", "可疑", "不可判定", "合规"):
        raise RulesetError(f"规则 {rid}（第 {ln} 行）结论等级非法：{verdict}")

    required = [str(f) for f in (entry.get("required_fields") or [])]
    if not required:
        raise RulesetError(f"规则 {rid}（第 {ln} 行）required_fields 不能为空")

    op_type = str(entry.get("operator_type") or "builtin").strip().lower()
    pattern = str(entry.get("pattern") or "")

    matcher = None
    if op_type in ("exact", "glob", "template"):
        try:
            matcher = create_matcher(op_type, pattern)
        except RulesetError as exc:
            # 补上规则 id 与行号，不留半编译规则
            raise RulesetError(f"规则 {rid}（第 {ln} 行）编译失败：{exc}") from exc
    elif op_type != "builtin":
        raise RulesetError(f"规则 {rid}（第 {ln} 行）未知算子类型：{op_type}")

    # 包装 matcher 错误，补上规则 id 与行号
    wrapped: Optional[Matcher] = None
    if matcher is not None:
        def wrapped_matcher(value: str, _m=matcher, _rid=rid, _ln=ln) -> bool:
            try:
                return _m(value)
            except Exception as exc:  # noqa: BLE001
                raise RulesetError(f"规则 {_rid}（第 {_ln} 行）算子执行失败：{exc}") from exc
        wrapped = wrapped_matcher

    context_entry = entry.get("required_context") or []
    return CompiledRule(
        rule_id=rid,
        line_no=ln,
        operator_type=op_type,
        matcher=wrapped,
        required_fields=frozenset(required),
        required_context=frozenset(str(c) for c in context_entry),
        verdict=verdict,
        basis_clause=str(entry.get("basis_clause") or ""),
        basis_quote=str(entry.get("basis_quote") or ""),
        pattern=pattern,
    )


def compile_ruleset(rules: list[Rule]) -> tuple[CompiledRule, ...]:
    """编译整份规则集；任何一条失败即整体失败，不留半成品。"""
    compiled: list[CompiledRule] = []
    for rule in rules:
        entry = {
            "id": rule.id,
            "verdict": rule.verdict,
            "required_fields": list(rule.required_fields),
            "basis_clause": rule.basis_clause,
            "basis_quote": rule.basis_quote,
            "operator_type": "builtin",
            "line_no": rule.line_no,
        }
        compiled.append(compile_rule(entry))
    return tuple(compiled)
