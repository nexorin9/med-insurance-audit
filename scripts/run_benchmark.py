#!/usr/bin/env python3
"""规模 benchmark（id49）。

在合成数据集上真跑三次完整 CLI，取中位耗时；另做一次分层计时，
记录取数 / 规则编译 / 确定性判定层 / 语义层（可达与不可达两种情形）/ 导出。
人工基线按院内经验估算为 1 名审核员逐条初筛约 2 天，JSON 中显式标注为估算。
"""

from __future__ import annotations

import argparse
import json
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from scripts import gen_synthetic_settlement as gen  # noqa: E402

MANUAL_BASELINE_HOURS = 48.0


def _run_cli_once(inbox: Path, ruleset: Path, out: Path) -> tuple[float, int]:
    start = time.perf_counter()
    completed = subprocess.run(
        [
            sys.executable, "-m", "med_insurance_audit", "run",
            "--period", "2026-03",
            "--inbox", str(inbox),
            "--ruleset", str(ruleset),
            "--out", str(out),
        ],
        cwd=PROJECT_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    elapsed = time.perf_counter() - start
    return elapsed, completed.returncode


def _semantic_timings() -> dict[str, float]:
    """语义层可达/不可达各跑一条真实判定路径，记录耗时（秒）。"""
    from med_insurance_audit.engine.semantic import SemanticEvaluator  # type: ignore
    from med_insurance_audit.gateway.model_gateway import GatewayConfig, ModelGateway

    config = GatewayConfig(
        base_url="http://127.0.0.1:9/v1", api_key="benchmark-local",
        model="benchmark-model", timeout=0.05, max_retries=0,
    )

    def unreachable_transport(url, body, headers, timeout):  # noqa: ARG001
        return (503, {"error": {"message": "unreachable"}})

    def reachable_transport(url, body, headers, timeout):  # noqa: ARG001
        content = json.dumps({
            "rule_id": "NEG-3.5-OVER-TREATMENT",
            "verdict": "可疑",
            "basis_clause": "§3.5",
            "basis_quote": "过度诊疗需结合临床指征判断",
            "evidence_fields": {"上下文": "示例"},
            "confidence": 0.6,
            "need_human_review": True,
        }, ensure_ascii=False)
        return (200, {
            "choices": [{"message": {"content": content}}],
            "usage": {"prompt_tokens": 10, "completion_tokens": 20},
        })

    results: dict[str, float] = {}
    for label, transport in (("unreachable", unreachable_transport), ("reachable", reachable_transport)):
        gateway = ModelGateway(config=config, transport=transport, sleep_fn=lambda _: None)
        evaluator = SemanticEvaluator(gateway)
        start = time.perf_counter()
        evaluator.evaluate(
            "NEG-3.5-OVER-TREATMENT", "§3.5", "过度诊疗需结合临床指征判断",
            {"诊断": "示例诊断", "住院天数": "6"},
        )
        results[label] = time.perf_counter() - start
    return results


def _layer_timings(inbox: Path, ruleset_dir: Path) -> dict[str, float]:
    from med_insurance_audit.adapters.file_drop import discover_inbox, read_charge_lines, read_settlement_list
    from med_insurance_audit.export.pack import PackContext, assemble_pack
    from med_insurance_audit.export.tables import write_verdict_table
    from med_insurance_audit.runner import evaluate
    from med_insurance_audit.ruleset.fingerprint import compute_fingerprint
    from med_insurance_audit.ruleset.loader import load_ruleset

    timings: dict[str, float] = {}

    start = time.perf_counter()
    found = discover_inbox(inbox)
    assert found.settlement_path and found.charge_path
    settlement_lists, _ = read_settlement_list(found.settlement_path)
    charge_lines, _ = read_charge_lines(found.charge_path)
    timings["取数"] = time.perf_counter() - start

    start = time.perf_counter()
    ruleset = load_ruleset(ruleset_dir)
    fingerprint = compute_fingerprint(ruleset)
    timings["规则编译"] = time.perf_counter() - start

    start = time.perf_counter()
    findings = evaluate(ruleset, settlement_lists, charge_lines)
    timings["确定性判定层"] = time.perf_counter() - start

    timings["语义层"] = _semantic_timings()

    with tempfile.TemporaryDirectory(prefix="benchmark-layer-") as temp:
        out = Path(temp)
        start = time.perf_counter()
        write_verdict_table(findings, out / "结论明细.csv")
        ctx = PackContext(
            period="2026-03",
            ruleset_version=ruleset.version,
            ruleset_fingerprint=fingerprint,
            project_root=PROJECT_ROOT,
            findings=findings,
        )
        from med_insurance_audit.export.idempotency import plan_package

        state = plan_package(out, "2026-03", fingerprint)
        assemble_pack(ctx, state)
        timings["导出"] = time.perf_counter() - start

    return timings


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="规模 benchmark")
    parser.add_argument("--scale", type=int, default=3200)
    parser.add_argument("--seed", type=int, default=20260301)
    parser.add_argument("--runs", type=int, default=3)
    parser.add_argument("--period", default="2026-03")
    args = parser.parse_args(argv)

    ruleset_dir = PROJECT_ROOT / "rulesets" / "nhsa-2026Q3"
    workspace = Path(tempfile.mkdtemp(prefix="benchmark-runs-", dir=PROJECT_ROOT / ".benchmarks"))
    try:
        summary = gen.generate(
            period=args.period, scale=args.scale, seed=args.seed,
            out=workspace, source="synthetic",
        )
        inbox = workspace / args.period
        runs: list[float] = []
        codes: list[int] = []
        for index in range(args.runs):
            elapsed, code = _run_cli_once(inbox, ruleset_dir, workspace / f"out-{index}")
            runs.append(round(elapsed, 4))
            codes.append(code)
        if any(code != 0 for code in codes):
            raise RuntimeError(f"benchmark 运行失败，CLI 退出码 {codes}")

        median = statistics.median(runs)
        deviation = max(abs(value - median) for value in runs) / median if median else 0.0
        layers = _layer_timings(inbox, ruleset_dir)
        throughput = summary["charge_rows"] / median if median else 0.0
        report = {
            "rows": int(summary["charge_rows"]),
            "total_seconds": round(median, 4),
            "throughput_per_second": round(throughput, 2),
            "layer_breakdown": layers,
            "manual_baseline_hours": MANUAL_BASELINE_HOURS,
            "manual_baseline_note": (
                "1 名审核员逐条初筛约 2 天（院内经验估算，非实测）；"
                "仅用于量级对照，不作为实验室结论。"
            ),
            "speedup_ratio": round(MANUAL_BASELINE_HOURS * 3600 / median, 2) if median else 0.0,
            "runs_seconds": runs,
            "max_deviation_ratio": round(deviation, 4),
            "scale": args.scale,
            "seed": args.seed,
            "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "source": "synthetic（本地确定性合成，非金标准）",
        }
        target = PROJECT_ROOT / "reports" / "benchmark.json"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"{report['rows']} 行 · 中位 {report['total_seconds']}s · "
              f"吞吐 {report['throughput_per_second']} 行/秒 · 偏差 {report['max_deviation_ratio']:.2%}")
        print(f"报告 {target}")
        return 0
    finally:
        shutil.rmtree(workspace, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(main())
