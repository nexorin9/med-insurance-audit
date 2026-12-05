"""ModelGateway 协议兼容性测试（本地协议替身，明确非真实端点）。

覆盖：正常响应、连接超时、429 限流、4xx 鉴权失败、模型不可达五类。
"""

from __future__ import annotations

import httpx
import pytest

from med_insurance_audit.errors import ConfigError
from med_insurance_audit.gateway.model_gateway import (
    ENV_API_KEY, ENV_BASE_URL, ENV_MODEL,
    GatewayConfig, GatewayStatus, ModelGateway, is_retryable_status,
)

ENV = {ENV_BASE_URL: "http://127.0.0.1:9/v1", ENV_API_KEY: "key", ENV_MODEL: "qwen3"}

OK_BODY = {"choices": [{"message": {"content": "hello"}}],
           "usage": {"prompt_tokens": 10, "completion_tokens": 5}}


def test_config_missing():
    with pytest.raises(ConfigError, match=ENV_API_KEY):
        GatewayConfig.from_env({ENV_BASE_URL: "http://x", ENV_MODEL: "m"})


def test_error_classification():
    assert is_retryable_status(429) and is_retryable_status(500) and is_retryable_status(503)
    assert not is_retryable_status(401) and not is_retryable_status(400)


def test_normal_response():
    def transport(url, body, headers, timeout):
        assert "/v1/chat/completions" in url
        assert headers["Authorization"] == "Bearer key"
        return 200, OK_BODY
    gw = ModelGateway(transport=transport, env=ENV)
    resp = gw.chat([{"role": "user", "content": "hi"}])
    assert resp.ok
    assert resp.content == "hello"
    assert resp.prompt_tokens == 10


def test_health_status():
    gw = ModelGateway(transport=lambda *a: (200, OK_BODY), env=ENV)
    h = gw.health()
    assert h["status"] == "ready" and h["model"] == "qwen3"


def test_timeout():
    def transport(url, body, headers, timeout):
        raise httpx.TimeoutException("timeout")
    gw = ModelGateway(transport=transport, env=ENV)
    resp = gw.chat([{"role": "user", "content": "hi"}], max_retries=0)
    assert resp.status == GatewayStatus.TIMEOUT


def test_429_then_success_with_retry():
    calls = []
    def transport(url, body, headers, timeout):
        calls.append(1)
        return (200, OK_BODY) if len(calls) >= 2 else (429, {})
    gw = ModelGateway(transport=transport, env=ENV, sleep_fn=lambda s: None)
    resp = gw.chat([{"role": "user", "content": "hi"}], max_retries=2)
    assert resp.ok
    assert len(calls) == 2


def test_401_no_retry():
    calls = []
    def transport(url, body, headers, timeout):
        calls.append(1)
        return 401, {}
    gw = ModelGateway(transport=transport, env=ENV)
    resp = gw.chat([{"role": "user", "content": "hi"}], max_retries=3)
    assert resp.status == GatewayStatus.MODEL_UNREACHABLE
    assert len(calls) == 1  # 4xx 不重试


def test_unreachable_exhausted():
    def transport(url, body, headers, timeout):
        return 503, {}
    gw = ModelGateway(transport=transport, env=ENV, sleep_fn=lambda s: None)
    resp = gw.chat([{"role": "user", "content": "hi"}], max_retries=2)
    assert resp.status == GatewayStatus.MODEL_UNREACHABLE
    assert "503" in resp.error
