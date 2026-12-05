"""导出包组装测试：七类产物齐全、某产物失败落 export_error.txt 且无半成品、包内无患者标识。"""

from __future__ import annotations

from pathlib import Path

import pytest

from med_insurance_audit.engine.findings import Finding
from med_insurance_audit.errors import ReportError
from med_insurance_audit.export.idempotency import plan_package
from med_insurance_audit.export.pack import ARTIFACTS, PackContext, assemble_pack, verify_pack


PROJECT = Path(__file__).parent.parent


def _finding(verdict="明确违规"):
    return Finding(
        rule_id="NEG-4.6-CHARGE-DATE", verdict=verdict,
        basis_clause="§4.6", basis_quote="费用日期不在住院期间",
        basis_file="domain/rules/医保违规负面清单.md",
        list_no="<EX-L>", charge_seq="1", charge_key="<EX-L>|1|0301",
        amount="560.00", source_row=3,
    )


def _ctx():
    return PackContext(
        period="2026-03", ruleset_version="2026Q3.1",
        ruleset_fingerprint="abc123", project_root=PROJECT,
        findings=[_finding()],
        receipt={"dataset": {"结算月": "2026-03"}},
    )


def test_seven_artifacts(tmp_path):
    state = plan_package(tmp_path, "2026-03", "fp1")
    result = assemble_pack(_ctx(), state)
    assert result == state.directory
    for name in ARTIFACTS:
        assert (result / name).is_file(), f"缺产物 {name}"
    ok, problems = verify_pack(result)
    assert ok, problems


def test_no_half_pack_on_failure(tmp_path, monkeypatch):
    state = plan_package(tmp_path, "2026-03", "fp2")
    ctx = _ctx()
    # 让回执写出失败
    monkeypatch.setattr("med_insurance_audit.export.pack.write_receipt",
                        lambda *a, **k: (_ for _ in ()).throw(OSError("disk full")))
    with pytest.raises(ReportError):
        assemble_pack(ctx, state)
    assert not state.directory.exists(), "失败不应留下半成品目录"
    err = tmp_path / "2026-03" / "export_error.txt"
    assert err.is_file() and "disk full" in err.read_text(encoding="utf-8")


def test_idempotent_second_call(tmp_path):
    state = plan_package(tmp_path, "2026-03", "fp3")
    assemble_pack(_ctx(), state)
    first = (state.directory / "结论明细.csv").read_bytes()
    state2 = plan_package(tmp_path, "2026-03", "fp3")
    assemble_pack(_ctx(), state2)  # 幂等不覆盖
    assert (state.directory / "结论明细.csv").read_bytes() == first
