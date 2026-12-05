"""医保平台出站上报客户端（id45）。

真实出站路径：POST {base_url}/api/v1/medical-insurance/audit-reports
Bearer $NHSA_PLATFORM_TOKEN，请求头带 Idempotency-Key: {period}:{ruleset_fingerprint}。
凭据只从环境变量读，仓库内无硬编码密钥。本模块有真实 httpx 调用；
测试用本地协议替身，不断言真实医保平台端点可用。
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping

import httpx

from ..engine.findings import (
    VERDICT_SUSPECT,
    VERDICT_UNDECIDABLE,
    VERDICT_VIOLATION,
    Finding,
)
from .errors import PlatformAuthError, PlatformConfigError, PlatformHttpError

ENV_BASE_URL = "NHSA_PLATFORM_BASE_URL"
ENV_TOKEN = "NHSA_PLATFORM_TOKEN"
REPORT_PATH = "/api/v1/medical-insurance/audit-reports"
DEFAULT_TIMEOUT = 10.0


@dataclass(frozen=True)
class PlatformConfig:
    base_url: str
    token: str

    @classmethod
    def from_env(
        cls,
        *,
        env: Mapping[str, str] | None = None,
        base_url: str | None = None,
        token: str | None = None,
    ) -> "PlatformConfig":
        environ = env if env is not None else os.environ
        resolved_base = (base_url or environ.get(ENV_BASE_URL, "")).strip().rstrip("/")
        resolved_token = (token or environ.get(ENV_TOKEN, "")).strip()
        missing: list[str] = []
        if not resolved_base:
            missing.append(f"${ENV_BASE_URL}")
        if not resolved_token:
            missing.append(f"${ENV_TOKEN}")
        if missing:
            raise PlatformConfigError(
                "缺少医保平台上报凭据或地址：" + "、".join(missing) + "。"
                f"示例：export {ENV_BASE_URL}=https://platform.example.gov.cn "
                f"{ENV_TOKEN}=<平台令牌>。"
            )
        return cls(base_url=resolved_base, token=resolved_token)


def idempotency_key(period: str, ruleset_fingerprint: str) -> str:
    """出站幂等键：结算月 + 规则集指纹；补报复用同一个键。"""
    return f"{period}:{ruleset_fingerprint}"


def count_verdicts(findings: list[Finding]) -> dict[str, int]:
    """三级结论计数；三级都出现，缺项写 0，便于平台逐项对账。"""
    counts = {
        VERDICT_VIOLATION: 0,
        VERDICT_SUSPECT: 0,
        VERDICT_UNDECIDABLE: 0,
    }
    for finding in findings:
        if finding.verdict in counts:
            counts[finding.verdict] += 1
    return counts


def build_report_payload(
    *,
    period: str,
    ruleset_fingerprint: str,
    findings: list[Finding],
    uncovered_rule_count: int = 0,
    review_stats: Mapping[str, Any] | None = None,
    report_status: str = "",
) -> dict[str, Any]:
    """按 spec.md §6 逐项组装上报体；字段齐全、不落患者标识。"""
    stats = dict(review_stats or {})
    status = report_status or ("partial" if uncovered_rule_count else "complete")
    return {
        "结算月": period,
        "规则集指纹": ruleset_fingerprint,
        "三级结论计数": count_verdicts(findings),
        "逐条结论摘要": [
            {
                "清单号": finding.list_no,
                "收费序号": finding.charge_seq,
                "费用类别码": finding.fee_category_code or "",
                "金额": finding.amount or "",
                "规则id": finding.rule_id,
                "结论等级": finding.verdict,
                "条款锚点": finding.basis_anchor,
            }
            for finding in findings
        ],
        "未覆盖规则数": int(uncovered_rule_count),
        "复核统计": {
            "结论条数": int(stats.get("结论条数", len(findings))),
            "确认条数": int(stats.get("确认条数", 0)),
            "驳回条数": int(stats.get("驳回条数", 0)),
            "复核人": str(stats.get("复核人", "")),
            "复核表指纹": str(stats.get("复核表指纹", "")),
        },
        "上报状态": status,
    }


class _DefaultClientFactory:
    """默认 httpx 客户端工厂；测试可换成协议替身。"""

    def __call__(self, *, timeout: float) -> httpx.Client:
        return httpx.Client(timeout=timeout)


def post_report(
    payload: Mapping[str, Any],
    *,
    period: str,
    ruleset_fingerprint: str,
    config: PlatformConfig | None = None,
    client: Any | None = None,
    timeout: float = DEFAULT_TIMEOUT,
    _client_factory: Any | None = None,
) -> dict[str, Any]:
    """向医保平台 POST 结论摘要；真实端点只在配置齐备时调用。"""
    resolved = config or PlatformConfig.from_env()
    key = idempotency_key(period, ruleset_fingerprint)
    url = f"{resolved.base_url}{REPORT_PATH}"
    headers = {
        "Authorization": f"Bearer {resolved.token}",
        "Idempotency-Key": key,
        "Content-Type": "application/json",
    }

    if client is not None:
        response = client.post(url, headers=headers, json=dict(payload), timeout=timeout)
        status = int(getattr(response, "status_code", 0))
        body = getattr(response, "text", "")
    else:
        factory = _client_factory or _DefaultClientFactory()
        owned = factory(timeout=timeout)
        try:
            response = owned.post(url, headers=headers, json=dict(payload), timeout=timeout)
            status = int(getattr(response, "status_code", 0))
            body = getattr(response, "text", "")
        finally:
            close = getattr(owned, "close", None)
            if callable(close):
                close()

    if 200 <= status < 300:
        return {
            "status": status,
            "body": body,
            "idempotency_key": key,
            "url": url,
        }
    if status in (401, 403):
        raise PlatformAuthError(status, body)
    raise PlatformHttpError(status, body)


def write_report_receipt(receipt_path: Path, report_result: Mapping[str, Any]) -> Path:
    """把上报结果写回回执：reported / unreported 显式落盘。"""
    import json

    receipt_path.parent.mkdir(parents=True, exist_ok=True)
    receipt: dict[str, Any] = {}
    if receipt_path.is_file():
        try:
            receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            receipt = {}
    receipt["report_status"] = "reported"
    receipt["report"] = dict(report_result)
    receipt_path.write_text(
        json.dumps(receipt, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return receipt_path


def write_unreported_receipt(
    receipt_path: Path,
    *,
    period: str,
    error_code: str,
    error: str,
) -> Path:
    """失败不静默：回执标 unreported，记错误码与时间。"""
    import json
    from datetime import datetime, timezone

    receipt_path.parent.mkdir(parents=True, exist_ok=True)
    receipt: dict[str, Any] = {}
    if receipt_path.is_file():
        try:
            receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            receipt = {}
    receipt["report_status"] = "unreported"
    receipt["report"] = {
        "结算月": period,
        "错误码": error_code,
        "错误": error[:500],
        "时间": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    receipt_path.write_text(
        json.dumps(receipt, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return receipt_path
