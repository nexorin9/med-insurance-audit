"""医保平台出站客户端（id45）。

这里只用本地协议替身记录请求，不断言真实医保平台端点可用；
真实 POST 由 nhsa_client.post_report 中的 httpx 调用发起。
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from med_insurance_audit.engine.findings import Finding
from med_insurance_audit.outbound import (
    PlatformAuthError,
    PlatformConfig,
    PlatformConfigError,
    build_report_payload,
    execute_with_retries,
    idempotency_key,
    post_report,
)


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
    )


class FakeClient:
    def __init__(self, status: int = 200, body: str = "ok") -> None:
        self.status = status
        self.body = body
        self.calls: list[dict] = []

    def post(self, url, *, headers, json, timeout):  # noqa: A002 - 对齐 httpx 参数名
        self.calls.append({
            "url": url, "headers": dict(headers), "json": json, "timeout": timeout,
        })
        return SimpleNamespace(status_code=self.status, text=self.body)


def test_missing_credentials_report_variable_names():
    with pytest.raises(PlatformConfigError) as exc:
        PlatformConfig.from_env(env={})
    assert "NHSA_PLATFORM_BASE_URL" in str(exc.value)
    assert "NHSA_PLATFORM_TOKEN" in str(exc.value)
    assert exc.value.exit_code == 1


def test_payload_fields_match_spec_section6():
    payload = build_report_payload(
        period="2026-03",
        ruleset_fingerprint="fp-123",
        findings=[_finding("01"), _finding("02")],
        uncovered_rule_count=2,
        review_stats={"确认条数": 2, "驳回条数": 1, "复核人": "医保办-甲"},
    )
    assert set(payload) == {
        "结算月", "规则集指纹", "三级结论计数", "逐条结论摘要",
        "未覆盖规则数", "复核统计", "上报状态",
    }
    assert payload["结算月"] == "2026-03"
    assert payload["规则集指纹"] == "fp-123"
    assert payload["三级结论计数"] == {"明确违规": 2, "可疑": 0, "不可判定": 0}
    assert payload["逐条结论摘要"][0] == {
        "清单号": "<EXAMPLE-LIST-2026-03-001>",
        "收费序号": "01",
        "费用类别码": "0301",
        "金额": "560.00",
        "规则id": "NEG-4.6-CHARGE-DATE",
        "结论等级": "明确违规",
        "条款锚点": "domain/rules/医保违规负面清单.md §4.6",
    }
    assert payload["未覆盖规则数"] == 2
    assert payload["复核统计"]["确认条数"] == 2
    assert payload["复核统计"]["驳回条数"] == 1
    assert payload["上报状态"] == "partial"


def test_post_report_sends_bearer_and_idempotency_key():
    config = PlatformConfig(base_url="https://platform.example.gov.cn", token="token-local")
    client = FakeClient()
    payload = build_report_payload(
        period="2026-03", ruleset_fingerprint="fp-123", findings=[_finding("01")]
    )
    result = post_report(
        payload, period="2026-03", ruleset_fingerprint="fp-123",
        config=config, client=client,
    )
    assert result["status"] == 200
    call = client.calls[0]
    assert call["url"] == (
        "https://platform.example.gov.cn/api/v1/medical-insurance/audit-reports"
    )
    assert call["headers"]["Authorization"] == "Bearer token-local"
    assert call["headers"]["Idempotency-Key"] == "2026-03:fp-123"
    assert call["headers"]["Content-Type"] == "application/json"
    assert call["json"]["结算月"] == "2026-03"
    assert idempotency_key("2026-03", "fp-123") == "2026-03:fp-123"


def test_401_is_auth_error_and_not_retried():
    config = PlatformConfig(base_url="https://platform.example.gov.cn", token="bad")
    client = FakeClient(status=401, body="unauthorized")
    attempts: list[int] = []

    def action():
        attempts.append(1)
        return post_report(
            {"结算月": "2026-03"}, period="2026-03", ruleset_fingerprint="fp",
            config=config, client=client,
        )

    with pytest.raises(PlatformAuthError):
        execute_with_retries(action, max_retries=3, env={})
    assert len(attempts) == 1
    assert len(client.calls) == 1
