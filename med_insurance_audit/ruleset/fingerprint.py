"""规则集层 · 规则集指纹 + 版本 bump 护栏（未 bump 拒绝出包）。

指纹 = sha256(规则条目规范化序列化 + 目录字典版本 + 结算清单字段规范版本)。
规范化保证键序与换行无关；条款原文属内容，改一个字也改指纹。

复用语义：github_ref/PySyft/.../export_release_artifact.py 的
protocol_bump_missing() / protocol_changed_without_bump() 与「已存在则不覆盖」。
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ..errors import RulesetError
from .loader import RuleSet

FINGERPRINT_FILE = "规则集指纹.json"


def canonical_json(value: Any) -> str:
    """规范化序列化：键排序 + 紧凑分隔 + UTF-8，保证同一内容同指纹。"""
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def compute_fingerprint(ruleset: RuleSet) -> str:
    """计算规则集指纹（64 位十六进制 sha256）。"""
    payload = {
        "rules": [
            {
                "id": r.id, "title": r.title, "basis_file": r.basis_file,
                "basis_clause": r.basis_clause, "basis_quote": r.basis_quote,
                "operator": r.operator, "required_fields": list(r.required_fields),
                "verdict": r.verdict, "level": r.level,
            }
            for r in ruleset.rules
        ],
        "catalog_version": ruleset.catalog_version,
        "settlement_list_spec_version": ruleset.settlement_list_spec_version,
    }
    return hashlib.sha256(canonical_json(payload).encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class FingerprintRecord:
    version: str
    fingerprint: str
    rule_count: int

    def to_dict(self) -> dict[str, Any]:
        return {"version": self.version, "fingerprint": self.fingerprint, "rule_count": self.rule_count}


def load_record(ruleset_dir: Path) -> FingerprintRecord | None:
    path = ruleset_dir / FINGERPRINT_FILE if ruleset_dir.is_dir() else ruleset_dir.parent / FINGERPRINT_FILE
    if not path.is_file():
        return None
    data = json.loads(path.read_text(encoding="utf-8"))
    return FingerprintRecord(
        version=str(data.get("version") or ""),
        fingerprint=str(data.get("fingerprint") or ""),
        rule_count=int(data.get("rule_count") or 0),
    )


def save_record(ruleset_dir: Path, record: FingerprintRecord) -> Path:
    target = ruleset_dir if ruleset_dir.is_dir() else ruleset_dir.parent
    target.mkdir(parents=True, exist_ok=True)
    path = target / FINGERPRINT_FILE
    path.write_text(json.dumps(record.to_dict(), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return path


def guard_bump(ruleset: RuleSet, ruleset_dir: Path, *, require_existing: bool = True) -> FingerprintRecord:
    """版本 bump 护栏：内容变了但版本号没变即拒绝出包。

    - 无历史指纹文件（首次）：写入当前指纹并返回；
    - 有历史指纹且指纹相同：合法重复，返回历史记录；
    - 有历史指纹但指纹变了：若版本号未 bump → RulesetError（非零退出码）；
      若版本号已 bump → 更新指纹文件并返回新记录。
    """
    current = compute_fingerprint(ruleset)
    previous = load_record(ruleset_dir)

    if previous is None:
        if require_existing:
            # 首次没有指纹文件：这是合法的初始状态，写盘后放行
            record = FingerprintRecord(ruleset.version, current, len(ruleset.rules))
            save_record(ruleset_dir, record)
            return record
        return FingerprintRecord(ruleset.version, current, len(ruleset.rules))

    if previous.fingerprint == current:
        return previous

    if previous.version == ruleset.version:
        raise RulesetError(
            "规则集内容已变化但版本号未 bump，拒绝出包。\n"
            f"  当前指纹：{current}\n"
            f"  声明版本：{ruleset.version}（与历史版本相同）\n"
            f"  应做动作：把 ruleset.yaml 的 meta.version 升版（如 {ruleset.version} → 下一版本）后再跑"
        )

    record = FingerprintRecord(ruleset.version, current, len(ruleset.rules))
    save_record(ruleset_dir, record)
    return record
