"""规模 benchmark 证据（id49）。"""

from __future__ import annotations

import json
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
BENCHMARK = PROJECT_ROOT / "reports" / "benchmark.json"


def load_benchmark() -> dict:
    assert BENCHMARK.is_file(), "reports/benchmark.json 不存在"
    return json.loads(BENCHMARK.read_text(encoding="utf-8"))


def test_benchmark_has_required_fields():
    data = load_benchmark()
    for key in (
        "rows", "total_seconds", "throughput_per_second", "layer_breakdown",
        "manual_baseline_hours", "speedup_ratio", "manual_baseline_note",
    ):
        assert key in data
    assert data["rows"] >= 3000
    assert data["total_seconds"] > 0
    assert data["throughput_per_second"] > 0
    assert data["manual_baseline_hours"] == 48.0
    assert "估算" in data["manual_baseline_note"]


def test_layer_breakdown_covers_all_layers():
    data = load_benchmark()
    layers = data["layer_breakdown"]
    assert {"取数", "规则编译", "确定性判定层", "语义层", "导出"} <= set(layers)
    assert {"unreachable", "reachable"} <= set(layers["语义层"])


def test_three_runs_are_stable():
    data = load_benchmark()
    assert len(data["runs_seconds"]) == 3
    assert data["max_deviation_ratio"] <= 0.20
