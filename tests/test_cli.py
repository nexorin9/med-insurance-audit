"""六个 CLI 子命令与统一退出码（id47）。"""

from __future__ import annotations

import csv
import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

from med_insurance_audit.cli import app
from med_insurance_audit.outbound import PlatformHttpError
from med_insurance_audit.ruleset.fingerprint import compute_fingerprint
from med_insurance_audit.ruleset.loader import load_ruleset

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SAMPLES = PROJECT_ROOT / "tests" / "samples"
RULESET = PROJECT_ROOT / "rulesets" / "nhsa-2026Q3"
runner = CliRunner()


@pytest.mark.parametrize("command", [
    "run", "review", "report", "report-to-platform", "doctor", "ruleset-check",
])
def test_each_subcommand_help(command):
    result = runner.invoke(app, [command, "--help"])
    assert result.exit_code == 0
    assert "Usage" in result.stdout or "用法" in result.stdout


def test_missing_params_exit_1():
    result = runner.invoke(app, ["run"])
    assert result.exit_code == 1
    assert "--period" in result.stdout or "--period" in result.stderr


def test_ingest_failure_exit_2(tmp_path):
    result = runner.invoke(app, [
        "run", "--period", "2026-03",
        "--inbox", str(tmp_path / "not-there"),
        "--ruleset", str(RULESET),
        "--out", str(tmp_path / "out"),
    ])
    assert result.exit_code == 2
    assert "投递目录" in result.stdout + result.stderr


def test_doctor_missing_credentials_exit_1(monkeypatch):
    monkeypatch.delenv("NHSA_PLATFORM_BASE_URL", raising=False)
    monkeypatch.delenv("NHSA_PLATFORM_TOKEN", raising=False)
    result = runner.invoke(app, ["doctor"])
    assert result.exit_code == 1
    assert "NHSA_PLATFORM_BASE_URL" in result.stdout
    assert "NHSA_PLATFORM_TOKEN" in result.stdout


def test_ruleset_check_exit_0():
    result = runner.invoke(app, ["ruleset-check", "--ruleset", str(RULESET)])
    assert result.exit_code == 0
    assert "自检通过" in result.stdout


def _prepare_pack_without_confirm(tmp_path: Path) -> None:
    period = "2026-03"
    fingerprint = compute_fingerprint(load_ruleset(RULESET))
    pack = tmp_path / period / "结论包-draft"
    pack.mkdir(parents=True)
    with (pack / "结论明细.csv").open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow([
            "结论id", "清单号", "收费序号", "费用类别码", "金额", "规则id",
            "结论等级", "条款锚点", "原文摘录", "原始行号", "是否需人工复核",
        ])
    (pack / "复核表.csv").write_text("结论id,结论等级,依据摘要,审核结论,驳回原因,审核人,审核日期\n", encoding="utf-8-sig")
    (pack / "规则集指纹.json").write_text(
        json.dumps({"version": "2026Q3.1", "fingerprint": fingerprint}, ensure_ascii=False),
        encoding="utf-8",
    )


def test_report_without_confirmed_exit_3(tmp_path):
    _prepare_pack_without_confirm(tmp_path)
    result = runner.invoke(app, [
        "report", "--period", "2026-03", "--ruleset", str(RULESET),
        "--out", str(tmp_path),
    ])
    assert result.exit_code == 3
    assert "review" in result.stdout + result.stderr


def test_report_failure_exit_4_and_pending_marker(tmp_path, monkeypatch):
    import med_insurance_audit.cli as cli

    _prepare_pack_without_confirm(tmp_path)
    monkeypatch.setenv("NHSA_PLATFORM_BASE_URL", "https://platform.example.gov.cn")
    monkeypatch.setenv("NHSA_PLATFORM_TOKEN", "local-test-token")
    monkeypatch.setenv("NHSA_MAX_RETRIES", "0")
    fake_finding = object()
    monkeypatch.setattr(
        cli, "assert_reportable",
        lambda **kwargs: (tmp_path / "2026-03" / "结论包-draft", [fake_finding], {
            "规则集指纹": "fp-test", "结论条数": "1", "确认条数": "1",
            "驳回条数": "0", "复核人": "甲", "复核表指纹": "rfp",
        }),
    )
    monkeypatch.setattr(
        cli, "post_report", lambda *args, **kwargs: (_ for _ in ()).throw(
            PlatformHttpError(400, "bad request")
        ),
    )
    result = runner.invoke(app, [
        "report-to-platform", "--period", "2026-03", "--ruleset", str(RULESET),
        "--out", str(tmp_path),
    ])
    assert result.exit_code == 4
    marker = tmp_path / "2026-03" / "pending_report.json"
    assert marker.is_file()
    data = json.loads(marker.read_text(encoding="utf-8"))
    assert data["状态"] == "pending_report"
    receipt = json.loads((tmp_path / "2026-03" / "上报回执.json").read_text(encoding="utf-8"))
    assert receipt["report_status"] == "unreported"
