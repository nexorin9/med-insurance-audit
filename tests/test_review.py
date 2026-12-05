"""确认回写与上报前校验（id44）。"""

from __future__ import annotations

import csv
import json
from pathlib import Path

import pytest

from med_insurance_audit.engine.findings import Finding
from med_insurance_audit.export.tables import REVIEW_COLUMNS, verdict_id
from med_insurance_audit.state.machine import State
from med_insurance_audit.state.review import (
    ReviewValidationError,
    apply_review,
    read_review_table,
    require_confirmed,
)
from med_insurance_audit.state.store import StateStore
from med_insurance_audit.workflow import build_confirmed_pack, open_state

PROJECT_ROOT = Path(__file__).resolve().parents[1]


def _finding(seq: str) -> Finding:
    return Finding(
        rule_id="NEG-4.6-CHARGE-DATE",
        verdict="明确违规",
        basis_clause="§4.6",
        basis_quote="费用发生日期应在住院期间内。",
        basis_file="domain/rules/医保违规负面清单.md",
        list_no="<EXAMPLE-LIST-2026-03-001>",
        charge_seq=seq,
        charge_key="",
        fee_category_code="0301",
        amount="560.00",
        source_row=int(seq),
    )


def _write_pack(out: Path, period: str, findings: list[Finding], rows: list[dict[str, str]]) -> Path:
    pack = out / period / "结论包-draft"
    pack.mkdir(parents=True, exist_ok=True)
    with (pack / "结论明细.csv").open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow([
            "结论id", "清单号", "收费序号", "费用类别码", "金额", "规则id",
            "结论等级", "条款锚点", "原文摘录", "原始行号", "是否需人工复核",
        ])
        for f in findings:
            writer.writerow([
                verdict_id(f), f.list_no, f.charge_seq, f.fee_category_code,
                f.amount, f.rule_id, f.verdict, f.basis_anchor, f.basis_quote,
                f.source_row, "否",
            ])
    with (pack / "复核表.csv").open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=REVIEW_COLUMNS)
        writer.writeheader()
        for row in rows:
            writer.writerow({col: row.get(col, "") for col in REVIEW_COLUMNS})
    (pack / "规则集指纹.json").write_text(
        json.dumps({"version": "2026Q3.1", "fingerprint": "fp-test"}, ensure_ascii=False),
        encoding="utf-8",
    )
    return pack


def _register_ruled(store: StateStore, period: str, findings: list[Finding]) -> None:
    for finding in findings:
        cid = verdict_id(finding)
        store.register(cid, period)
        store.transition(cid, State.REVIEWED, actor="test")
        store.transition(cid, State.RULED, actor="test")


def test_confirmed_and_rejected_roundtrip(tmp_path):
    findings = [_finding("01"), _finding("02")]
    rows = [
        {
            "结论id": verdict_id(findings[0]), "审核结论": "勾选",
            "审核人": "医保办-审核员甲", "审核日期": "2026-03-02 09:15:00",
        },
        {
            "结论id": verdict_id(findings[1]), "审核结论": "驳回",
            "驳回原因": "费用日期取数口径与清单不一致", "审核人": "医保办-审核员甲",
            "审核日期": "2026-03-02",
        },
    ]
    pack = _write_pack(tmp_path, "2026-03", findings, rows)
    with open_state(tmp_path, "2026-03") as store:
        _register_ruled(store, "2026-03", findings)

    result = read_review_table(pack / "复核表.csv")
    with open_state(tmp_path, "2026-03") as store:
        apply_review(store, result, actor="review-cli")
        assert [row["id"] for row in store.confirmed("2026-03")] == [verdict_id(findings[0])]
        assert store.rejected("2026-03")[0]["reason"] == "费用日期取数口径与清单不一致"

    confirmed = build_confirmed_pack(
        out_root=tmp_path, period="2026-03", ruleset_fingerprint="fp-test",
        project_root=PROJECT_ROOT, pack_dir=pack,
    )
    with (confirmed.pack_dir / "结论明细.csv").open(encoding="utf-8-sig", newline="") as handle:
        exported = list(csv.DictReader(handle))
    assert len(exported) == 1
    assert exported[0]["结论id"] == verdict_id(findings[0])
    html = (confirmed.pack_dir / "结论明细.html").read_text(encoding="utf-8")
    assert "已剔除条目" in html
    assert "费用日期取数口径与清单不一致" in html


def test_missing_column_reports_column_name(tmp_path):
    path = tmp_path / "复核表.csv"
    path.write_text("结论id,审核结论,审核人\nL|01|S,勾选,甲\n", encoding="utf-8-sig")
    with pytest.raises(ReviewValidationError) as exc:
        read_review_table(path)
    assert "审核日期" in str(exc.value)
    assert "驳回原因" in str(exc.value)


def test_invalid_decision_reports_row_number(tmp_path):
    findings = [_finding("01")]
    pack = _write_pack(tmp_path, "2026-03", findings, [])
    with (pack / "复核表.csv").open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=REVIEW_COLUMNS)
        writer.writeheader()
        writer.writerow({
            "结论id": verdict_id(findings[0]), "审核结论": "也许可以",
            "审核人": "甲", "审核日期": "2026-03-02",
        })
    with pytest.raises(ReviewValidationError) as exc:
        read_review_table(pack / "复核表.csv")
    assert "第 2 行" in str(exc.value)
    assert "审核结论" in str(exc.value)


def test_rejection_requires_reason(tmp_path):
    findings = [_finding("01")]
    pack = _write_pack(tmp_path, "2026-03", findings, [{
        "结论id": verdict_id(findings[0]), "审核结论": "驳回",
        "审核人": "甲", "审核日期": "2026-03-02",
    }])
    with pytest.raises(ReviewValidationError) as exc:
        read_review_table(pack / "复核表.csv")
    assert "驳回原因" in str(exc.value)


def test_report_without_confirmed_is_rejected(tmp_path):
    with StateStore(tmp_path / "state.sqlite3") as store:
        with pytest.raises(Exception) as exc:
            require_confirmed(store, "2026-03")
        assert "review" in str(exc.value)
