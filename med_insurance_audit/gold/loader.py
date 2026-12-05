"""金标准载入校验（判定内核与混淆矩阵 runner 的稳定数据源）。

三类硬约束：
1. 字段齐全、取值合法（verdict 四档、is_negative 布尔、expected_basis 三件套）；
2. source 只允许 human_annotated / official_case，生成器来源一律拒绝，不静默跳过；
3. official_case 的 official_raw（原始条款锚点与 expect）逐字比对 domain/cases，
   被改写即报错退出 —— 官方锚点是不可改写子集。
"""

from __future__ import annotations

import json
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ..errors import FindingError

VALID_VERDICTS = frozenset({"明确违规", "可疑", "不可判定", "合规"})
VALID_SOURCES = frozenset({"human_annotated", "official_case"})
BASIS_KEYS = frozenset({"file", "clause", "quote"})


@dataclass(frozen=True)
class GoldCase:
    case_id: str
    category: str
    rule_id: str
    input: dict[str, Any]
    expected_verdict: str
    expected_basis: dict[str, str]
    is_negative: bool
    source: str
    official_raw: dict[str, Any] | None = None

    @property
    def is_official(self) -> bool:
        return self.source == "official_case"

    @property
    def basis_key(self) -> str:
        return f"{self.expected_basis['file']} {self.expected_basis['clause']}"


def _domain_official_raw(domain_cases_dir: Path) -> dict[str, dict[str, Any]]:
    raw: dict[str, dict[str, Any]] = {}
    for name in ("settlement_qc_cases.json", "fraud_review_cases.json"):
        path = domain_cases_dir / name
        if not path.is_file():
            continue
        data = json.loads(path.read_text(encoding="utf-8"))
        for item in data.get("cases", []):
            raw[item["case_id"]] = item
    return raw


def discover_domain_cases(project_dir: Path) -> Path:
    """定位 domain/cases：项目子目录的上一级（round 根）下的 domain/cases。"""
    candidate = project_dir.parent / "domain" / "cases"
    return candidate if candidate.is_dir() else project_dir / "domain" / "cases"


def load_gold(
    cases_path: Path,
    *,
    domain_cases_dir: Path | None = None,
    verify_official: bool = True,
) -> list[GoldCase]:
    """载入并校验金标准；任何不合规都抛 FindingError（退出码 3）。"""
    cases_path = cases_path.resolve()
    if not cases_path.is_file():
        raise FindingError(f"金标准文件不存在：{cases_path}")

    cases: list[GoldCase] = []
    seen: set[str] = set()
    for lineno, raw in enumerate(cases_path.read_text(encoding="utf-8").splitlines(), start=1):
        if not raw.strip():
            continue
        try:
            item = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise FindingError(f"金标准第 {lineno} 行 JSON 非法：{exc}") from exc

        cid = str(item.get("case_id") or f"<第 {lineno} 行>")
        if cid in seen:
            raise FindingError(f"金标准 case_id 重复：{cid}（第 {lineno} 行）")
        seen.add(cid)

        verdict = item.get("expected_verdict")
        if verdict not in VALID_VERDICTS:
            raise FindingError(f"{cid} expected_verdict 非法：{verdict}（第 {lineno} 行）")

        source = item.get("source")
        if source not in VALID_SOURCES:
            raise FindingError(
                f"{cid} source 非法：{source}（第 {lineno} 行）；"
                "只允许 human_annotated / official_case，生成器数据不得进入金标准"
            )

        is_negative = item.get("is_negative")
        if not isinstance(is_negative, bool):
            raise FindingError(f"{cid} is_negative 必须是布尔（第 {lineno} 行）")

        basis = item.get("expected_basis")
        if not isinstance(basis, dict) or BASIS_KEYS - set(basis):
            missing = BASIS_KEYS - set(basis) if isinstance(basis, dict) else BASIS_KEYS
            raise FindingError(f"{cid} expected_basis 缺字段：{'、'.join(sorted(missing))}（第 {lineno} 行）")

        inp = item.get("input")
        if not isinstance(inp, dict):
            raise FindingError(f"{cid} input 必须是对象（第 {lineno} 行）")

        cases.append(
            GoldCase(
                case_id=cid,
                category=str(item.get("category") or ""),
                rule_id=str(item.get("rule_id") or ""),
                input=inp,
                expected_verdict=verdict,
                expected_basis=basis,
                is_negative=is_negative,
                source=source,
                official_raw=item.get("official_raw"),
            )
        )

    if verify_official:
        # cases.jsonl 在 <project>/tests/gold/ 下：project = parents[2]
        project_dir = cases_path.parent.parent.parent
        domain_dir = domain_cases_dir or discover_domain_cases(project_dir)
        official = _domain_official_raw(domain_dir)
        for case in cases:
            if not case.is_official:
                continue
            embedded = case.official_raw
            origin = official.get(case.case_id)
            if origin is None:
                raise FindingError(f"官方锚点 {case.case_id} 在 domain/cases 中找不到原始条目")
            if embedded is None:
                raise FindingError(f"官方锚点 {case.case_id} 缺 official_raw，无法证明逐字保留")
            if json.dumps(embedded, sort_keys=True, ensure_ascii=False) != json.dumps(
                origin, sort_keys=True, ensure_ascii=False
            ):
                raise FindingError(
                    f"官方锚点 {case.case_id} 被改写：金标准内嵌的 official_raw 与 "
                    f"domain/cases 原始条目不一致（basis / expect / input 不得改动）"
                )

    return cases


def summarize(cases: list[GoldCase]) -> dict[str, Any]:
    """生成 gold-summary.json 内容：总数、正负例、官方锚点、按规则类型分布。"""
    negative = sum(1 for c in cases if c.is_negative)
    return {
        "total": len(cases),
        "positive": len(cases) - negative,
        "negative": negative,
        "negative_ratio": round(negative / len(cases), 4) if cases else 0.0,
        "official_anchors": sum(1 for c in cases if c.is_official),
        "by_category": dict(Counter(c.category for c in cases)),
        "by_verdict": dict(Counter(c.expected_verdict for c in cases)),
        "by_rule_id": dict(Counter(c.rule_id for c in cases)),
    }
