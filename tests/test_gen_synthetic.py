"""合成数据集生成器（id48）。"""

from __future__ import annotations

import csv
import json
from pathlib import Path

import pytest

import scripts.gen_synthetic_settlement as gen


def test_scale_and_dirty_samples(tmp_path):
    summary = gen.generate(
        period="2026-03", scale=3200, seed=20260301,
        out=tmp_path / "stress", source="synthetic",
    )
    charge_path = Path(summary["files"]["费用明细"])
    with charge_path.open(encoding="gb18030", newline="") as handle:
        rows = list(csv.reader(handle))[1:]
    assert len(rows) >= 3000
    assert summary["visits"] >= 400

    missing = sum(1 for row in rows if not row[0].strip())
    empty_amount = sum(1 for row in rows if not row[4].strip())
    duplicated = len(rows) - len({tuple(row) for row in rows})
    assert missing >= 1
    assert empty_amount >= 1
    assert duplicated >= 1
    assert Path(summary["files"]["结算清单"]).is_file()
    assert Path(summary["files"]["目录限定字典"]).is_file()
    assert "tests/gold" not in str(charge_path) and "stress" in str(charge_path)


def test_same_seed_is_reproducible(tmp_path):
    first = gen.generate(
        period="2026-03", scale=3000, seed=7, out=tmp_path / "a", source="synthetic"
    )
    second = gen.generate(
        period="2026-03", scale=3000, seed=7, out=tmp_path / "b", source="synthetic"
    )
    assert first["sha256"] == second["sha256"]


def test_different_seed_changes_payload(tmp_path):
    first = gen.generate(
        period="2026-03", scale=3000, seed=7, out=tmp_path / "a", source="synthetic"
    )
    second = gen.generate(
        period="2026-03", scale=3000, seed=8, out=tmp_path / "b", source="synthetic"
    )
    assert first["sha256"]["费用明细"] != second["sha256"]["费用明细"]


def test_synthea_failure_degrades_to_local(monkeypatch, tmp_path, capsys):
    def fail(*args, **kwargs):
        raise RuntimeError("network unreachable")

    monkeypatch.setattr(gen, "fetch_synthea", fail)
    code = gen.main([
        "--source", "synthea", "--period", "2026-04",
        "--scale", "3000", "--seed", "11", "--out", str(tmp_path / "stress"),
    ])
    assert code == 0
    captured = capsys.readouterr()
    assert "降级" in captured.err
    assert "network unreachable" in captured.err
    manifest = json.loads((tmp_path / "stress" / "2026-04" / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["source"] == "synthetic"
    assert manifest["charge_rows"] >= 3000
