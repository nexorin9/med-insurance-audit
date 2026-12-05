"""出站退避重试与幂等补报（id46）。"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from med_insurance_audit.outbound import (
    PlatformConfig,
    PlatformHttpError,
    RetryExhaustedError,
    execute_with_retries,
    is_retryable_error,
    post_report,
)
from med_insurance_audit.outbound.retry import backoff_delays


class FakeClient:
    def __init__(self, statuses: list[int]) -> None:
        self.statuses = list(statuses)
        self.calls: list[dict] = []

    def post(self, url, *, headers, json, timeout):  # noqa: A002
        self.calls.append({"url": url, "headers": dict(headers), "json": json})
        status = self.statuses.pop(0)
        return SimpleNamespace(status_code=status, text=f"status-{status}")


def test_429_retries_then_succeeds_with_backoff_assertion():
    sleeps: list[float] = []
    attempts: list[int] = []

    def action():
        attempts.append(1)
        if len(attempts) == 1:
            raise PlatformHttpError(429, "rate limited")
        return "ok"

    value = execute_with_retries(
        action, max_retries=3, base_delay=1.0, max_delay=8.0,
        sleep=sleeps.append, env={},
    )
    assert value == "ok"
    assert len(attempts) == 2
    assert sleeps == [1.0]
    assert backoff_delays(3, base_delay=1.0, max_delay=8.0) == [1.0, 2.0, 4.0]


def test_500_exhausted_marks_retryable_failure():
    sleeps: list[float] = []
    attempts: list[int] = []

    def action():
        attempts.append(1)
        raise PlatformHttpError(500, "server error")

    with pytest.raises(RetryExhaustedError) as exc:
        execute_with_retries(
            action, max_retries=2, base_delay=1.0, max_delay=8.0,
            sleep=sleeps.append, env={},
        )
    assert exc.value.attempts == 3
    assert exc.value.delays == [1.0, 2.0]
    assert sleeps == [1.0, 2.0]
    assert is_retryable_error(exc.value.last_error)


def test_400_is_not_retried():
    attempts: list[int] = []

    def action():
        attempts.append(1)
        raise PlatformHttpError(400, "bad request")

    with pytest.raises(PlatformHttpError):
        execute_with_retries(action, max_retries=3, sleep=lambda _: None, env={})
    assert len(attempts) == 1


def test_idempotent_retry_uses_same_key():
    config = PlatformConfig(base_url="https://platform.example.gov.cn", token="t")
    first = FakeClient([503, 503, 503])
    sleeps: list[float] = []

    def first_attempt():
        return post_report(
            {"结算月": "2026-03"}, period="2026-03", ruleset_fingerprint="fp-9",
            config=config, client=first,
        )

    with pytest.raises(RetryExhaustedError):
        execute_with_retries(
            first_attempt, max_retries=2, base_delay=1.0,
            sleep=sleeps.append, env={},
        )
    assert sleeps == [1.0, 2.0]

    second = FakeClient([200])
    result = post_report(
        {"结算月": "2026-03"}, period="2026-03", ruleset_fingerprint="fp-9",
        config=config, client=second,
    )
    assert result["idempotency_key"] == "2026-03:fp-9"
    first_keys = [call["headers"]["Idempotency-Key"] for call in first.calls]
    second_keys = [call["headers"]["Idempotency-Key"] for call in second.calls]
    assert first_keys == ["2026-03:fp-9"] * 3
    assert second_keys == ["2026-03:fp-9"]
    assert len(second.calls) == 1
