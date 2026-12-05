"""单一 OpenAI-compatible ModelGateway（id11）。

业务层不 import 厂商 SDK，只经本网关访问模型。配置项全走环境变量：
MODEL_BASE_URL / MODEL_API_KEY / MODEL_NAME / MODEL_TIMEOUT / MODEL_MAX_RETRIES，
缺失即给可执行报错并退出码 1（不打 traceback）。

协议：POST {base_url}/v1/chat/completions。响应结构化校验见 schema.py，
调用审计见 audit.py。模型不可达有明确状态语义（对齐参考实现 503 语义）。

测试用本地协议替身（明确标注非真实端点）；生产路径走 httpx。
"""

from __future__ import annotations

import os
import time
from dataclasses import dataclass
from enum import Enum
from typing import Any, Callable, Optional

import httpx

from ..errors import ConfigError

ENV_BASE_URL = "MODEL_BASE_URL"
ENV_API_KEY = "MODEL_API_KEY"
ENV_MODEL = "MODEL_NAME"
ENV_TIMEOUT = "MODEL_TIMEOUT"
ENV_RETRIES = "MODEL_MAX_RETRIES"

RETRYABLE_STATUS = frozenset({429, 500, 502, 503, 504})


class GatewayStatus(str, Enum):
    OK = "ok"
    MODEL_UNREACHABLE = "模型不可达"
    TIMEOUT = "超时"
    SCHEMA_REJECTED = "schema 拒绝"


@dataclass(frozen=True)
class GatewayResponse:
    status: GatewayStatus
    content: str = ""
    prompt_tokens: int = 0
    completion_tokens: int = 0
    elapsed_ms: int = 0
    error: str = ""

    @property
    def ok(self) -> bool:
        return self.status == GatewayStatus.OK and bool(self.content)


# 替身：接收 (url, body, headers, timeout) 返回 (status_code, json_body)
Transport = Callable[[str, dict[str, Any], dict[str, str], float], tuple[int, dict[str, Any]]]


def is_retryable_status(status: int) -> bool:
    """可重试错误分类（对齐参考实现 is_retryable_error：429/5xx）。"""
    return status in RETRYABLE_STATUS


@dataclass(frozen=True)
class GatewayConfig:
    base_url: str
    api_key: str
    model: str
    timeout: float
    max_retries: int

    @classmethod
    def from_env(cls, env: Optional[dict[str, str]] = None) -> "GatewayConfig":
        source = env if env is not None else os.environ
        missing = [n for n in (ENV_BASE_URL, ENV_API_KEY, ENV_MODEL) if not source.get(n)]
        if missing:
            raise ConfigError(
                "缺少环境变量：" + "、".join(missing) + "。"
                "模型网关需要这三个配置项；语义类规则在模型不可达时会降级为确定性层结论，"
                "但网关配置本身不得静默跳过。"
                f"示例：export {ENV_BASE_URL}=http://127.0.0.1:8888/v1 "
                f"{ENV_API_KEY}=xxx {ENV_MODEL}=qwen3"
            )
        return cls(
            base_url=source[ENV_BASE_URL].rstrip("/"),
            api_key=source[ENV_API_KEY],
            model=source[ENV_MODEL],
            timeout=float(source.get(ENV_TIMEOUT, "30")),
            max_retries=int(source.get(ENV_RETRIES, "2")),
        )


class ModelGateway:
    """OpenAI-compatible 单一网关。"""

    def __init__(self, config: GatewayConfig | None = None, *, transport: Optional[Transport] = None,
                 env: Optional[dict[str, str]] = None, sleep_fn: Optional[Callable[[float], None]] = None):
        self.config = config or GatewayConfig.from_env(env)
        self._transport = transport
        self._sleep = sleep_fn or time.sleep

    def health(self) -> dict[str, Any]:
        """模型健康状态查询（对齐参考实现 /model-status 语义）。"""
        return {
            "status": "ready",
            "model": self.config.model,
            "base_url": self.config.base_url,
            "note": "配置就绪；实际可达性以 chat 调用返回状态为准",
        }

    def chat(
        self,
        messages: list[dict[str, str]],
        *,
        response_format: Optional[dict[str, Any]] = None,
        max_retries: Optional[int] = None,
    ) -> GatewayResponse:
        """调用 chat/completions；错误分类与退避重试在网关内完成。"""
        url = f"{self.config.base_url}/v1/chat/completions"
        body: dict[str, Any] = {
            "model": self.config.model,
            "messages": messages,
            "temperature": 0,
        }
        if response_format is not None:
            body["response_format"] = response_format
        headers = {
            "Authorization": f"Bearer {self.config.api_key}",
            "Content-Type": "application/json",
        }
        retries = self.config.max_retries if max_retries is None else max_retries
        started = time.monotonic()

        for attempt in range(retries + 1):
            try:
                status, payload = self._do_request(url, body, headers)
            except httpx.TimeoutException as exc:
                if attempt < retries and is_retryable_status(408):
                    self._sleep(0.01 * (2 ** attempt))
                    continue
                return GatewayResponse(GatewayStatus.TIMEOUT, error=str(exc),
                                       elapsed_ms=int((time.monotonic() - started) * 1000))
            except httpx.RequestError as exc:
                if attempt < retries:
                    self._sleep(0.01 * (2 ** attempt))
                    continue
                return GatewayResponse(GatewayStatus.MODEL_UNREACHABLE, error=str(exc),
                                       elapsed_ms=int((time.monotonic() - started) * 1000))

            if status == 200:
                try:
                    content = payload["choices"][0]["message"]["content"] or ""
                except (KeyError, IndexError, TypeError) as exc:
                    return GatewayResponse(GatewayStatus.SCHEMA_REJECTED, error=f"响应结构非法：{exc}",
                                           elapsed_ms=int((time.monotonic() - started) * 1000))
                usage = payload.get("usage") or {}
                return GatewayResponse(
                    GatewayStatus.OK, content=str(content),
                    prompt_tokens=int(usage.get("prompt_tokens", 0)),
                    completion_tokens=int(usage.get("completion_tokens", 0)),
                    elapsed_ms=int((time.monotonic() - started) * 1000),
                )

            if status in (401, 403, 400, 404):
                return GatewayResponse(GatewayStatus.MODEL_UNREACHABLE,
                                       error=f"HTTP {status}（鉴权/参数/schema 拒绝，不重试）",
                                       elapsed_ms=int((time.monotonic() - started) * 1000))
            if is_retryable_status(status):
                if attempt < retries:
                    self._sleep(0.01 * (2 ** attempt))  # 注：生产环境用真实退避，测试注入 sleep
                    continue
                return GatewayResponse(GatewayStatus.MODEL_UNREACHABLE,
                                       error=f"HTTP {status}（重试 {retries} 次后仍失败）",
                                       elapsed_ms=int((time.monotonic() - started) * 1000))
            return GatewayResponse(GatewayStatus.MODEL_UNREACHABLE, error=f"HTTP {status}",
                                   elapsed_ms=int((time.monotonic() - started) * 1000))

        return GatewayResponse(GatewayStatus.MODEL_UNREACHABLE, error="重试耗尽",
                               elapsed_ms=int((time.monotonic() - started) * 1000))

    def _do_request(self, url: str, body: dict, headers: dict):
        if self._transport is not None:
            return self._transport(url, body, headers, self.config.timeout)
        response = httpx.post(url, json=body, headers=headers, timeout=self.config.timeout)
        return response.status_code, (response.json() if response.content else {})
