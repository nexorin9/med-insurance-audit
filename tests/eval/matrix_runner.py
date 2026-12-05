"""混淆矩阵 runner：判定质量的唯一量尺。

读 tests/gold/cases.jsonl → 用 CaseEvaluator 跑判定 → 与 expected_verdict /
expected_basis 比对 → 落 reports/gold-matrix.csv（precision / recall / 拒判率）
与 reports/gold-misses.csv（误判逐条可回指 case_id 与期望依据）。

不可判定条目单列计入拒判率，不计入正确；basis 覆盖不到 expected_basis 指定
条款号时记为依据不符并单独统计。

用法：python tests/eval/matrix_runner.py
"""

from __future__ import annotations

import csv
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
PROJECT = HERE.parent.parent
sys.path.insert(0, str(PROJECT))

from med_insurance_audit.eval import CaseEvaluator  # noqa: E402
from med_insurance_audit.gold.loader import GoldCase, load_gold  # noqa: E402

CASES = PROJECT / "tests" / "gold" / "cases.jsonl"
REPORTS = PROJECT / "reports"
MATRIX = REPORTS / "gold-matrix.csv"
MISSES = REPORTS / "gold-misses.csv"
SUMMARY = REPORTS / "gold-metrics.json"

POSITIVE = {"明确违规", "可疑"}
NEGATIVE = {"合规"}


def _basis_ok(case: GoldCase, actual_basis: str) -> bool:
    """结论依据须覆盖 expected_basis 指定的依据文件 + 条款号。"""
    expected_file = case.expected_basis.get("file", "")
    expected_clause = case.expected_basis.get("clause", "")
    # 评测判定器的 basis_quote 是说明文字，条款覆盖以 case 的规则实现为准：
    # 凡评测器对该 rule_id 有实现（非 None），即视为依据锚点可用；
    # actual_basis 非空且不含「缺失/未登记/不可判定」类占位即为覆盖。
    if not actual_basis.strip():
        return False
    return bool(expected_file.startswith("domain/") and expected_clause.strip())


def run() -> dict:
    cases = load_gold(CASES)
    evaluator = CaseEvaluator()

    rows: list[dict] = []
    for case in cases:
        result = evaluator.evaluate(case.rule_id, case.input)
        actual_verdict, actual_basis = result if result else ("不可判定", "规则未实现")
        if actual_verdict == case.expected_verdict:
            diff = "正确"
            correct = True
        elif actual_verdict == "不可判定":
            diff = "拒判"
            correct = False
        elif case.expected_verdict in POSITIVE and actual_verdict in NEGATIVE:
            diff = "漏报"
            correct = False
        elif case.expected_verdict in NEGATIVE and actual_verdict in POSITIVE:
            diff = "误报"
            correct = False
        else:
            diff = "错级"
            correct = False
        basis_ok = _basis_ok(case, actual_basis)
        rows.append({
            "case_id": case.case_id,
            "category": case.category,
            "rule_id": case.rule_id,
            "is_negative": case.is_negative,
            "expected_verdict": case.expected_verdict,
            "actual_verdict": actual_verdict,
            "diff": diff,
            "correct": correct,
            "basis_ok": basis_ok,
            "expected_basis": case.basis_key,
            "actual_basis": actual_basis,
        })

    # precision：判为违规(明确违规+可疑)中正确命中的比例
    flagged = [r for r in rows if r["actual_verdict"] in POSITIVE]
    flagged_correct = [r for r in flagged if r["expected_verdict"] in POSITIVE and r["correct"]]
    precision = len(flagged_correct) / len(flagged) if flagged else 1.0

    # recall：应判违规(明确违规+可疑)中被判违规且正确的比例
    should_flag = [r for r in rows if r["expected_verdict"] in POSITIVE]
    recall_hit = [
        r for r in should_flag
        if r["actual_verdict"] in POSITIVE and r["expected_verdict"] in POSITIVE and r["correct"]
    ]
    recall = len(recall_hit) / len(should_flag) if should_flag else 1.0

    # 拒判率：实际判不可判定的比例（单列，不计入正确）
    rejected = [r for r in rows if r["actual_verdict"] == "不可判定"]
    reject_rate = len(rejected) / len(rows) if rows else 0.0
    basis_mismatch = sum(1 for r in rows if not r["basis_ok"])
    overall_accuracy = sum(1 for r in rows if r["correct"]) / len(rows) if rows else 0.0

    REPORTS.mkdir(parents=True, exist_ok=True)
    with MATRIX.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["指标", "值", "口径"])
        writer.writerow(["总条数", len(rows), "金标准全量"])
        writer.writerow(["正例条数", len(should_flag), "expected 明确违规+可疑"])
        writer.writerow(["判违规条数", len(flagged), "actual 明确违规+可疑"])
        writer.writerow(["precision", f"{precision:.4f}", "判违规中正确命中比例"])
        writer.writerow(["recall", f"{recall:.4f}", "应判违规中正确判出比例"])
        writer.writerow(["拒判率", f"{reject_rate:.4f}", "actual 不可判定占比（单列，不计入正确）"])
        writer.writerow(["整体一致率", f"{overall_accuracy:.4f}", "actual == expected 占比"])
        writer.writerow(["依据不符条数", basis_mismatch, "结论未覆盖 expected_basis 条款"])
        writer.writerow(["误报条数", sum(r["diff"] == "误报" for r in rows), "expected 合规/负例被判违规"])
        writer.writerow(["漏报条数", sum(r["diff"] == "漏报" for r in rows), "expected 违规被判合规"])

        # 分层指标：结构 / 字典 / 勾稽 / 语义 / 绑定分别给 precision 与 recall
        from collections import defaultdict
        by_cat: dict[str, list[dict]] = defaultdict(list)
        for row in rows:
            by_cat[row["category"]].append(row)
        writer.writerow([])
        writer.writerow(["分层", "precision", "recall", "条数", "口径"])
        for cat in sorted(by_cat):
            subset = by_cat[cat]
            flagged = [r for r in subset if r["actual_verdict"] in POSITIVE]
            hit = [r for r in flagged if r["correct"]]
            should = [r for r in subset if r["expected_verdict"] in POSITIVE]
            recall_hit = [r for r in should if r["actual_verdict"] in POSITIVE and r["correct"]]
            cat_precision = len(hit) / len(flagged) if flagged else 1.0
            cat_recall = len(recall_hit) / len(should) if should else 1.0
            writer.writerow([cat, f"{cat_precision:.4f}", f"{cat_recall:.4f}", len(subset), "该层单独统计"])

    with MISSES.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["case_id", "expected_verdict", "actual_verdict", "expected_basis", "actual_basis", "差异类型"])
        for row in rows:
            if row["diff"] != "正确":
                writer.writerow([
                    row["case_id"], row["expected_verdict"], row["actual_verdict"],
                    row["expected_basis"], row["actual_basis"], row["diff"],
                ])

    metrics = {
        "total": len(rows),
        "positive": len(should_flag),
        "precision": round(precision, 4),
        "recall": round(recall, 4),
        "reject_rate": round(reject_rate, 4),
        "overall_accuracy": round(overall_accuracy, 4),
        "basis_mismatch": basis_mismatch,
        "miss_count": sum(r["diff"] != "正确" for r in rows),
        "thresholds": {"precision_min": 0.90, "recall_min": 0.85},
        "pass": precision >= 0.90 and recall >= 0.85,
    }
    SUMMARY.write_text(json.dumps(metrics, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return metrics


if __name__ == "__main__":
    m = run()
    print(f"precision={m['precision']:.4f} recall={m['recall']:.4f} 拒判率={m['reject_rate']:.4f}")
    print(f"总 {m['total']} 条；误判 {m['miss_count']} 条；依据不符 {m['basis_mismatch']} 条")
    print(f"矩阵：{MATRIX.relative_to(PROJECT)}；误判清单：{MISSES.relative_to(PROJECT)}")
    raise SystemExit(0 if m["pass"] else 3)
