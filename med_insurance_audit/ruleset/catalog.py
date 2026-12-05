"""规则集层 · 目录限定字典装载与版本登记。

catalog.csv（项目或药品码 / 限定备注 / 目录版本 / 有效期）是字典层判定的输入。
目标统筹区目录版本未登记时，相关规则须判「不可判定」而非默认合规 ——
本条只做装载与版本登记；限定备注解析由 limit_parser.py 承接（id25）。
"""

from __future__ import annotations

import csv
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from .loader import RuleSet

CATALOG_FILENAME = "catalog.csv"


@dataclass(frozen=True)
class CatalogEntry:
    code: str
    limit_note: str
    version: str
    valid_from: date | None
    valid_to: date | None

    @property
    def is_expired(self) -> bool:
        if self.valid_to is None:
            return False
        return date.today() > self.valid_to


@dataclass(frozen=True)
class CatalogState:
    """装载结果：条目 + 已登记版本 + 未登记告警 + 字典不可用规则集合。"""

    entries: tuple[CatalogEntry, ...]
    registered_versions: frozenset[str]
    declared_version: str
    version_registered: bool
    dictionary_unavailable_rules: frozenset[str]
    warnings: tuple[str, ...]


def load_catalog(ruleset_dir: Path, ruleset: RuleSet, *, today: date | None = None) -> CatalogState:
    """装载 catalog.csv 并校验规则集声明的目录版本是否已登记。"""
    today = today or date.today()
    path = ruleset_dir / CATALOG_FILENAME if ruleset_dir.is_dir() else ruleset_dir.parent / CATALOG_FILENAME
    entries: list[CatalogEntry] = []
    versions: set[str] = set()
    warnings: list[str] = []

    if path.is_file():
        with path.open("r", encoding="utf-8-sig", newline="") as handle:
            reader = csv.DictReader(handle)
            for row in reader:
                code = (row.get("项目或药品码") or row.get("code") or "").strip()
                note = (row.get("限定备注") or row.get("limit_note") or "").strip()
                version = (row.get("目录版本") or row.get("version") or "").strip()
                valid_from = _date(row.get("有效期起") or row.get("valid_from"))
                valid_to = _date(row.get("有效期") or row.get("valid_to"))
                if not code:
                    continue
                entries.append(CatalogEntry(code, note, version, valid_from, valid_to))
                if version:
                    versions.add(version)
                if valid_to and today > valid_to:
                    warnings.append(f"目录项 {code} 有效期已过（{valid_to}）")
    else:
        warnings.append(f"目录限定字典不存在：{path}")

    declared = ruleset.catalog_version
    registered = declared in versions
    if not registered:
        warnings.append(
            f"规则集声明的目录版本「{declared}」未在目录中登记；"
            f"已登记版本：{'、'.join(sorted(versions)) or '（无）'}"
        )

    # 依赖该字典的规则标记「字典不可用」（不默认合规）。
    # 字典层规则以 operator 名或规则 id 前缀识别（费用日期 / 目录限定 / 频次 / 收费类）。
    catalog_ops = {"charge_date_in_stay", "charge_date_frequency", "catalog_limit"}
    structural_ops = {"name_code_pair", "fee_reconciliation", "class_reconciliation",
                      "primary_diagnosis_unique", "discharge_type_link", "primary_procedure_unique"}

    def depends_on_catalog(rule) -> bool:
        if rule.operator in structural_ops:
            return False
        if rule.operator in catalog_ops:
            return True
        return rule.id.startswith("NEG-")  # 负面清单规则（限定/日期/频次/收费）均依赖目录或字典

    unavailable = frozenset(
        rule.id for rule in ruleset.rules if depends_on_catalog(rule) and not registered
    )

    return CatalogState(
        entries=tuple(entries),
        registered_versions=frozenset(versions),
        declared_version=declared,
        version_registered=registered,
        dictionary_unavailable_rules=unavailable,
        warnings=tuple(warnings),
    )


def _date(value: str | None):
    if not value:
        return None
    try:
        return date.fromisoformat(str(value)[:10])
    except (ValueError, TypeError):
        return None
