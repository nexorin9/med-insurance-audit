"""批处理 CLI 六个子命令（id47）。

run / review / report / report-to-platform / doctor / ruleset-check。
退出码统一：0 正常 / 1 配置或凭据缺失 / 2 取数失败 / 3 判定或校验失败 /
4 上报失败。出错只打可执行报错，不打堆栈。
"""

from __future__ import annotations

import importlib.util
import json
import os
from pathlib import Path
from typing import Optional

import typer
from rich.console import Console
from rich.table import Table

from .config import ENV_RULESET, Settings
from .errors import AuditError, ConfigError, IngestError
from .outbound import (
    ENV_BASE_URL,
    ENV_TOKEN,
    PlatformConfig,
    PlatformConfigError,
    build_report_payload,
    execute_with_retries,
    idempotency_key,
    post_report,
)
from .ruleset.doctor import check_ruleset
from .runner import run_period
from .workflow import (
    apply_review_pack,
    assert_reportable,
    build_confirmed_pack,
    build_draft_pack,
    mark_reported,
    mark_unreported,
    report_receipt_path,
)

console = Console()

app = typer.Typer(
    add_completion=False,
    no_args_is_help=True,
    help="医保结算清单受控审核系统 —— 逐条判定、条款锚点、可点回原始行号。",
)

EXIT_CONFIG = 1
EXIT_INGEST = 2
EXIT_VALIDATION = 3
EXIT_REPORT = 4


@app.callback()
def _root() -> None:
    """医保结算清单受控审核系统。子命令说明见 --help。"""


def _fail(exc: AuditError) -> None:
    console.print(f"[bold red]失败[/bold red] {exc}")
    raise typer.Exit(code=exc.exit_code) from None


def _exit_ingest(message: str) -> None:
    console.print(f"[bold red]取数失败[/bold red] {message}")
    raise typer.Exit(code=EXIT_INGEST) from None


def _section(title: str) -> None:
    console.print(f"\n[bold]{title}[/bold]")


def _print_counts(counts: dict[str, int]) -> None:
    table = Table(title="判定结论", title_justify="left", show_lines=False)
    table.add_column("结论等级")
    table.add_column("条数", justify="right")
    if counts:
        for verdict, count in sorted(counts.items(), key=lambda item: -item[1]):
            table.add_row(verdict, str(count))
    else:
        table.add_row("本次未命中任何规则", "0")
    console.print(table)


def _print_artifacts(directory: Path) -> None:
    _section("产物清单")
    for path in sorted(directory.iterdir()):
        if path.is_file():
            console.print(f"  {path.name}")


def _ruleset_dir(value: Optional[Path]) -> Path:
    if value is not None:
        return value
    env = os.environ.get(ENV_RULESET, "")
    if not env:
        raise ConfigError(
            f"缺少规则集目录：传 --ruleset 或设置 ${ENV_RULESET}。"
        )
    return Path(env)


@app.command()
def run(
    period: Optional[str] = typer.Option(None, "--period", help="结算月，如 2026-03"),
    inbox: Optional[Path] = typer.Option(None, "--inbox", help="投递目录（结算清单 + 费用明细）"),
    ruleset: Optional[Path] = typer.Option(None, "--ruleset", help="规则集目录（含 ruleset.yaml）"),
    out: Path = typer.Option(Path("out"), "--out", help="导出根目录，默认 out"),
) -> None:
    """跑一个结算月：取数 → 判定 → 出待复核包。"""
    try:
        settings = Settings.build(period=period, inbox=inbox, ruleset=ruleset, out=out)
        result = run_period(settings)
        from .ruleset.fingerprint import compute_fingerprint
        from .ruleset.loader import load_ruleset

        fingerprint = compute_fingerprint(load_ruleset(settings.ruleset_dir))
        project_root = Path(__file__).resolve().parent.parent
        pack_dir = build_draft_pack(
            result, out_root=settings.out_dir,
            project_root=project_root, ruleset_fingerprint=fingerprint,
        )
    except IngestError as exc:
        _exit_ingest(str(exc))
    except AuditError as exc:
        _fail(exc)

    _section("读入摘要")
    console.print(
        f"结算月 {result.period} · 规则集 {result.ruleset_version}（{result.rule_count} 条规则）"
    )
    console.print(f"结算清单 {result.settlement_count} 条 · 费用明细 {result.charge_count} 条")
    if result.issues:
        console.print(f"取数问题 {len(result.issues)} 行：已记入问题清单，未静默丢弃")
    _section("判定统计")
    _print_counts(result.count_by_verdict())
    _print_artifacts(pack_dir)
    _section("下一步")
    console.print(
        f"审核员填写 {pack_dir / '复核表.csv'} 的「审核结论」列，"
        f"然后执行 python -m med_insurance_audit review --period {period} --out {out}"
    )


@app.command()
def review(
    period: str = typer.Option(..., "--period", help="结算月"),
    out: Path = typer.Option(Path("out"), "--out", help="导出根目录"),
    review_csv: Optional[Path] = typer.Option(
        None, "--review-csv", help="复核表路径，默认取结论包内的 复核表.csv"
    ),
    pack_dir: Optional[Path] = typer.Option(
        None, "--pack-dir", help="指定结论包目录，默认取该月最新的包"
    ),
) -> None:
    """读回复核表：勾选写 confirmed，驳回剔除并留原因。"""
    try:
        result = apply_review_pack(
            out_root=out, period=period, review_csv=review_csv, pack_dir=pack_dir
        )
    except AuditError as exc:
        _fail(exc)

    _section("复核回写")
    console.print(
        f"复核 {result.confirmed_count + result.rejected_count} 条："
        f"确认 {result.confirmed_count} 条 · 驳回 {result.rejected_count} 条"
    )
    console.print(f"复核表指纹 {result.review_fp}")
    _section("下一步")
    console.print(
        f"python -m med_insurance_audit report --period {period} "
        f"--out {out} --ruleset <规则集目录>"
    )


@app.command()
def report(
    period: str = typer.Option(..., "--period", help="结算月"),
    ruleset: Optional[Path] = typer.Option(None, "--ruleset", help="规则集目录"),
    out: Path = typer.Option(Path("out"), "--out", help="导出根目录"),
    review_csv: Optional[Path] = typer.Option(
        None, "--review-csv", help="复核表路径，默认取结论包内的 复核表.csv"
    ),
    pack_dir: Optional[Path] = typer.Option(
        None, "--pack-dir", help="指定结论包目录，默认取该月最新的包"
    ),
) -> None:
    """按 confirmed 记录重新出包；未确认条目不进对外文件。"""
    try:
        rs_dir = _ruleset_dir(ruleset)
        project_root = Path(__file__).resolve().parent.parent
        from .ruleset.fingerprint import compute_fingerprint
        from .ruleset.loader import load_ruleset

        fingerprint = compute_fingerprint(load_ruleset(rs_dir))
        result = build_confirmed_pack(
            out_root=out, period=period, ruleset_fingerprint=fingerprint,
            project_root=project_root, review_csv=review_csv, pack_dir=pack_dir,
        )
    except AuditError as exc:
        _fail(exc)

    _section("已确认结论包")
    console.print(f"包目录 {result.pack_dir}")
    console.print(
        f"确认 {result.stats.get('确认条数', 0)} 条 · "
        f"驳回 {result.stats.get('驳回条数', 0)} 条（原因已留档）"
    )
    counts: dict[str, int] = {}
    for finding in result.findings:
        counts[finding.verdict] = counts.get(finding.verdict, 0) + 1
    _print_counts(counts)
    _print_artifacts(result.pack_dir)
    _section("下一步")
    console.print(
        f"python -m med_insurance_audit report-to-platform --period {period} "
        f"--out {out} --ruleset {rs_dir}"
    )


def _uncovered_count(pack_dir: Path) -> int:
    path = pack_dir / "回执.json"
    if not path.is_file():
        return 0
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return int(data.get("policy", {}).get("未覆盖规则数", 0) or 0)
    except (ValueError, TypeError, OSError):
        return 0


@app.command(name="report-to-platform")
def report_to_platform(
    period: str = typer.Option(..., "--period", help="结算月"),
    ruleset: Optional[Path] = typer.Option(None, "--ruleset", help="规则集目录"),
    out: Path = typer.Option(Path("out"), "--out", help="导出根目录"),
    pack_dir: Optional[Path] = typer.Option(
        None, "--pack-dir", help="指定已确认结论包，默认取该月最新的包"
    ),
) -> None:
    """上报医保平台；失败按幂等键补报，不静默丢弃。"""
    key = ""
    try:
        rs_dir = _ruleset_dir(ruleset)
        config = PlatformConfig.from_env()
        source, findings, stats = assert_reportable(
            out_root=out, period=period, ruleset_dir=rs_dir, pack_dir=pack_dir
        )
        key = idempotency_key(period, stats["规则集指纹"])
        payload = build_report_payload(
            period=period,
            ruleset_fingerprint=stats["规则集指纹"],
            findings=findings,
            uncovered_rule_count=_uncovered_count(source),
            review_stats=stats,
        )
        response = execute_with_retries(
            lambda: post_report(
                payload, period=period,
                ruleset_fingerprint=stats["规则集指纹"],
                config=config,
            )
        )
        mark_reported(
            out_root=out, period=period, findings=findings, report_result=response
        )
    except PlatformConfigError as exc:
        _fail(exc)
    except AuditError as exc:
        mark_unreported(
            out_root=out, period=period,
            error_code=type(exc).__name__, error=str(exc), idempotency_key=key,
        )
        _fail(exc)
    except Exception as exc:  # noqa: BLE001 - 传输异常也必须落 unreported
        mark_unreported(
            out_root=out, period=period,
            error_code=type(exc).__name__, error=str(exc), idempotency_key=key,
        )
        console.print(f"[bold red]上报失败[/bold red] {exc}")
        raise typer.Exit(code=EXIT_REPORT) from None

    _section("上报结果")
    console.print(f"HTTP {response['status']} · 幂等键 {key}")
    console.print(f"回执 {report_receipt_path(out, period)}")
    console.print(f"上报结论 {len(findings)} 条 · 上报状态 {payload['上报状态']}")


@app.command()
def doctor(
    ruleset: Optional[Path] = typer.Option(None, "--ruleset", help="规则集目录"),
    out: Path = typer.Option(Path("out"), "--out", help="导出根目录"),
) -> None:
    """环境自检：凭据、依赖、取数形态、规则集、模型与出站连通性。"""
    missing: list[str] = []
    if not os.environ.get(ENV_BASE_URL, "").strip():
        missing.append(f"${ENV_BASE_URL}")
    if not os.environ.get(ENV_TOKEN, "").strip():
        missing.append(f"${ENV_TOKEN}")
    if missing:
        _fail(ConfigError(
            "缺少出站凭据或地址：" + "、".join(missing) + "。"
            f"示例：export {ENV_BASE_URL}=https://platform.example.gov.cn "
            f"{ENV_TOKEN}=<平台令牌>。"
        ))

    _section("依赖检查")
    for name, required in (("openpyxl", True), ("httpx", True), ("yaml", True), ("typer", True), ("oracledb", False)):
        installed = importlib.util.find_spec(name) is not None
        flag = "已装" if installed else ("缺失" if required else "可选未装")
        console.print(f"  {name}: {flag}")
        if required and not installed:
            raise typer.Exit(code=EXIT_CONFIG)

    _section("取数形态")
    console.print("  文件投递：可用（openpyxl + csv）")
    console.print(
        "  HIS Oracle 只读视图："
        + ("凭据已配置" if os.environ.get("HIS_DB_DSN") else "未配置 $HIS_DB_DSN（可选）")
    )
    console.print(
        "  医保平台 GET："
        + ("凭据已配置" if os.environ.get(ENV_TOKEN) else "未配置")
    )

    _section("规则集指纹")
    try:
        rs_dir = _ruleset_dir(ruleset)
        check = check_ruleset(rs_dir)
        console.print(f"  {rs_dir}：{'通过' if check.passed else '未通过'}（{check.rule_count} 条规则）")
        for item in check.failures:
            console.print(f"    - [{item.name}] {item.detail}")
        if not check.passed:
            raise typer.Exit(code=EXIT_VALIDATION)
    except ConfigError as exc:
        console.print(f"  {exc}")

    _section("模型与出站连通性")
    if os.environ.get("MED_AUDIT_DOCTOR_MODEL_PROBE", "") == "1":
        console.print("  模型探测：已开启（由 ModelGateway 执行）")
    else:
        console.print("  模型探测：未开启；设置 MED_AUDIT_DOCTOR_MODEL_PROBE=1 后探测")
    if os.environ.get("MED_AUDIT_DOCTOR_NETWORK", "") == "1":
        try:
            config = PlatformConfig.from_env()
            import httpx

            response = httpx.get(config.base_url, timeout=3.0)
            console.print(f"  出站连通性：HTTP {response.status_code}")
        except Exception as exc:  # noqa: BLE001 - 自检失败给提示，不打堆栈
            console.print(f"  出站连通性：失败 {exc}")
            raise typer.Exit(code=EXIT_REPORT) from None
    else:
        console.print("  出站连通性：未开启；设置 MED_AUDIT_DOCTOR_NETWORK=1 后探测")

    _section("下一步")
    console.print(f"python -m med_insurance_audit ruleset-check --ruleset {ruleset or '<规则集目录>'}")


@app.command(name="ruleset-check")
def ruleset_check(
    ruleset: Optional[Path] = typer.Option(None, "--ruleset", help="规则集目录"),
) -> None:
    """规则集自检：可编译 / 版本 bump / 字典版本 / 依据锚点。"""
    try:
        rs_dir = _ruleset_dir(ruleset)
        result = check_ruleset(rs_dir)
    except AuditError as exc:
        _fail(exc)

    _section("规则集自检")
    for item in result.items:
        flag = "通过" if item.passed else "失败"
        detail = f"（{item.rule_id}）" if item.rule_id else ""
        console.print(f"  [{flag}] {item.name}{detail}：{item.detail}")
    if not result.passed:
        raise typer.Exit(code=EXIT_VALIDATION)
    console.print(f"规则集 {rs_dir} 自检通过，共 {result.rule_count} 条规则。")


def main(argv: Optional[list[str]] = None) -> None:
    """供 __main__.py 调用。"""
    app(args=argv)


if __name__ == "__main__":  # pragma: no cover
    main()
