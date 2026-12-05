"""规则集装载与校验。

规则集目录里放 ruleset.yaml；每条规则写清：条款原文、依据文件 + 条款号、
判定算子、所需字段、结论等级。装载期校验不通过即报错退出，并指出规则 id
与所在行号 —— 政策岗改措辞时能立刻定位到哪一条。
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Optional

import yaml

from ..errors import RulesetError

RULESET_FILENAME = "ruleset.yaml"

VALID_VERDICTS = ("明确违规", "可疑", "不可判定", "合规")

REQUIRED_RULE_FIELDS = (
    "id",
    "title",
    "basis_file",
    "basis_clause",
    "basis_quote",
    "operator",
    "required_fields",
    "verdict",
)


@dataclass(frozen=True)
class Rule:
    """一条规则条目。"""

    id: str
    title: str
    basis_file: str
    basis_clause: str
    basis_quote: str
    operator: str
    required_fields: tuple[str, ...]
    verdict: str
    level: str = ""
    line_no: int = 0

    @property
    def basis_anchor(self) -> str:
        """条款锚点：依据文件 + 条款号，结论与报告页统一引用它。"""
        return f"{self.basis_file} {self.basis_clause}"


@dataclass(frozen=True)
class RuleSet:
    """一个规则集目录的完整内容。"""

    version: str
    effective_period: str
    catalog_version: str
    settlement_list_spec_version: str
    rules: tuple[Rule, ...]
    source_path: Path

    def rule_by_id(self, rule_id: str) -> Optional[Rule]:
        for rule in self.rules:
            if rule.id == rule_id:
                return rule
        return None


def _locate_rule_line(text: str, rule_id: str) -> int:
    """在原文里定位规则 id 所在的行号（1 起）。"""
    marker = f"id: {rule_id}"
    for index, line in enumerate(text.splitlines(), start=1):
        if marker in line:
            return index
    return 0


def _require_str(entry: dict[str, Any], field: str, rule_id: str, line_no: int) -> str:
    value = entry.get(field)
    if value is None or not str(value).strip():
        raise RulesetError(
            f"规则 {rule_id}（ruleset.yaml 第 {line_no} 行）缺少必填字段「{field}」"
        )
    return str(value).strip()


def load_ruleset(ruleset_dir: Path) -> RuleSet:
    """从规则集目录装载规则集；任何不合规都带规则 id 与行号报错。"""
    path = ruleset_dir / RULESET_FILENAME if ruleset_dir.is_dir() else ruleset_dir
    if not path.is_file():
        raise RulesetError(
            f"规则集文件不存在：{path}。"
            "请检查 --ruleset / $MED_AUDIT_RULESET_DIR 指向的目录里是否放了 ruleset.yaml。"
        )
    text = path.read_text(encoding="utf-8")
    try:
        document = yaml.safe_load(text) or {}
    except yaml.YAMLError as exc:
        raise RulesetError(f"规则集 YAML 解析失败：{path}（{exc}）") from exc
    if not isinstance(document, dict):
        raise RulesetError(f"规则集格式非法：{path} 顶层须为映射")

    meta = document.get("meta") or {}
    if not isinstance(meta, dict):
        raise RulesetError(f"规则集格式非法：{path} 的 meta 段须为映射")

    raw_rules = document.get("rules")
    if not isinstance(raw_rules, list) or not raw_rules:
        raise RulesetError(f"规则集没有任何规则条目：{path}")

    rules: list[Rule] = []
    seen: set[str] = set()
    for index, entry in enumerate(raw_rules):
        if not isinstance(entry, dict):
            raise RulesetError(f"规则集第 {index + 1} 条规则不是映射，无法装载")
        rule_id = str(entry.get("id") or f"<第 {index + 1} 条>")
        line_no = _locate_rule_line(text, str(entry.get("id") or ""))
        if rule_id in seen:
            raise RulesetError(f"规则 id 重复：{rule_id}（ruleset.yaml 第 {line_no} 行）")
        seen.add(rule_id)

        missing = [field for field in REQUIRED_RULE_FIELDS if field not in entry]
        if missing:
            raise RulesetError(
                f"规则 {rule_id}（ruleset.yaml 第 {line_no} 行）缺少必填字段："
                + "、".join(missing)
            )

        title = _require_str(entry, "title", rule_id, line_no)
        basis_file = _require_str(entry, "basis_file", rule_id, line_no)
        basis_clause = _require_str(entry, "basis_clause", rule_id, line_no)
        basis_quote = _require_str(entry, "basis_quote", rule_id, line_no)
        operator = _require_str(entry, "operator", rule_id, line_no)
        verdict = _require_str(entry, "verdict", rule_id, line_no)
        if verdict not in VALID_VERDICTS:
            raise RulesetError(
                f"规则 {rule_id}（ruleset.yaml 第 {line_no} 行）结论等级非法：{verdict}；"
                f"取值只能是 {'、'.join(VALID_VERDICTS)}"
            )
        required_fields = entry.get("required_fields")
        if not isinstance(required_fields, list) or not required_fields:
            raise RulesetError(
                f"规则 {rule_id}（ruleset.yaml 第 {line_no} 行）required_fields 必须是非空列表"
            )

        rules.append(
            Rule(
                id=rule_id,
                title=title,
                basis_file=basis_file,
                basis_clause=basis_clause,
                basis_quote=basis_quote,
                operator=operator,
                required_fields=tuple(str(field) for field in required_fields),
                verdict=verdict,
                level=str(entry.get("level") or "").strip(),
                line_no=line_no,
            )
        )

    return RuleSet(
        version=str(meta.get("version") or "").strip(),
        effective_period=str(meta.get("effective_period") or "").strip(),
        catalog_version=str(meta.get("catalog_version") or "").strip(),
        settlement_list_spec_version=str(meta.get("settlement_list_spec_version") or "").strip(),
        rules=tuple(rules),
        source_path=path,
    )
