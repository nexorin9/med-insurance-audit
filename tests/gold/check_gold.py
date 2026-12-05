"""金标准静态校验：条数、负样本比例、必填字段、source 合法性、case_id 唯一。

用法：python tests/gold/check_gold.py
产出：reports/gold-summary.json（计数摘要，供后续任务引用）
退出码：0 通过 / 1 校验失败
"""

from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
PROJECT = HERE.parent.parent
CASE_FILE = HERE / "cases.jsonl"
SUMMARY = PROJECT / "reports" / "gold-summary.json"

VALID_VERDICTS = {"明确违规", "可疑", "不可判定", "合规"}
VALID_SOURCES = {"human_annotated", "official_case"}
REQUIRED = {
    "case_id", "category", "rule_id", "input", "expected_verdict",
    "expected_basis", "is_negative", "source",
}
BASIS_KEYS = {"file", "clause", "quote"}


def check() -> tuple[bool, list[str], dict]:
    errors: list[str] = []
    if not CASE_FILE.is_file():
        return False, [f"金标准文件不存在：{CASE_FILE}"], {}

    cases: list[dict] = []
    for lineno, raw in enumerate(CASE_FILE.read_text(encoding="utf-8").splitlines(), start=1):
        if not raw.strip():
            continue
        try:
            case = json.loads(raw)
        except json.JSONDecodeError as exc:
            errors.append(f"第 {lineno} 行 JSON 非法：{exc}")
            continue
        cases.append(case)

    if len(cases) < 50:
        errors.append(f"金标准条数 {len(cases)} < 50")

    seen: set[str] = set()
    for case in cases:
        cid = case.get("case_id", "<无 case_id>")
        missing = REQUIRED - set(case)
        if missing:
            errors.append(f"{cid} 缺字段：{'、'.join(sorted(missing))}")
        if cid in seen:
            errors.append(f"case_id 重复：{cid}")
        seen.add(cid)

        verdict = case.get("expected_verdict")
        if verdict not in VALID_VERDICTS:
            errors.append(f"{cid} expected_verdict 非法：{verdict}")

        source = case.get("source")
        if source not in VALID_SOURCES:
            errors.append(
                f"{cid} source 非法：{source}（只允许 human_annotated / official_case，"
                f"生成器数据不得进入金标准）"
            )

        basis = case.get("expected_basis")
        if not isinstance(basis, dict) or BASIS_KEYS - set(basis):
            errors.append(f"{cid} expected_basis 缺 {BASIS_KEYS - set(basis) if isinstance(basis, dict) else BASIS_KEYS}")
        else:
            if not str(basis.get("file", "")).startswith("domain/"):
                errors.append(f"{cid} expected_basis.file 不是 domain/ 下的依据文件：{basis.get('file')}")
            if not str(basis.get("clause", "")).strip():
                errors.append(f"{cid} expected_basis.clause 为空")
            if not str(basis.get("quote", "")).strip():
                errors.append(f"{cid} expected_basis.quote 为空")
            if "凭经验" in str(basis.get("quote", "")):
                errors.append(f"{cid} expected_basis 只写「凭经验」，退回重标")

        if not isinstance(case.get("input"), dict):
            errors.append(f"{cid} input 必须是对象")
        if not isinstance(case.get("is_negative"), bool):
            errors.append(f"{cid} is_negative 必须是布尔")

    negative = sum(1 for c in cases if c.get("is_negative") is True)
    ratio = negative / len(cases) if cases else 0.0
    if ratio < 0.50:
        errors.append(f"负样本比例 {ratio:.2%} < 50%（{negative}/{len(cases)}）")

    summary = {
        "total": len(cases),
        "positive": len(cases) - negative,
        "negative": negative,
        "negative_ratio": round(ratio, 4),
        "official_anchors": sum(1 for c in cases if c.get("source") == "official_case"),
        "by_category": dict(Counter(c.get("category") for c in cases)),
        "by_verdict": dict(Counter(c.get("expected_verdict") for c in cases)),
        "valid": not errors,
        "errors": errors,
    }
    return not errors, errors, summary


def main() -> int:
    ok, errors, summary = check()
    SUMMARY.parent.mkdir(parents=True, exist_ok=True)
    SUMMARY.write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"金标准总条数：{summary.get('total', 0)}")
    print(f"负样本比例：{summary.get('negative_ratio', 0):.2%}")
    print(f"官方锚点：{summary.get('official_anchors', 0)} 条")
    if errors:
        for err in errors:
            print(f"  [错误] {err}", file=sys.stderr)
        print(f"校验失败：{len(errors)} 处问题", file=sys.stderr)
        return 1
    print(f"校验通过；摘要已写入 {SUMMARY.relative_to(PROJECT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
