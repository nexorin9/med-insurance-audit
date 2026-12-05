"""出站退避重试（id46）。

错误分类对齐 github_ref/PySyft/syft/sync/connections/drive/gdrive_retry.py：
{500, 502, 503, 429} 与传输错误可重试，4xx 不重试。
退避按 base × 2^n 增长并设上限；次数与间隔从环境变量读，可注入 sleep 断言。
"""

from __future__ import annotations

import http.client
import os
import socket
import ssl
import time
from collections.abc import Callable, Mapping
from typing import Any, TypeVar

from .errors import RetryExhaustedError, error_status

try:  # httpx 是 requirements 必装项；缺依赖时不让分类函数直接崩
    import httpx
except ImportError:  # pragma: no cover
    httpx = None  # type: ignore[assignment]

RETRYABLE_STATUS_CODES = frozenset({500, 502, 503, 429})

RETRYABLE_TRANSPORT_ERRORS: tuple[type[BaseException], ...] = tuple(
    cls
    for cls in (
        ConnectionResetError,
        ConnectionAbortedError,
        BrokenPipeError,
        TimeoutError,
        socket.timeout,
        ssl.SSLError,
        http.client.RemoteDisconnected,
        http.client.BadStatusLine,
        getattr(httpx, "TransportError", None) if httpx else None,
    )
    if isinstance(cls, type)
)

ENV_MAX_RETRIES = "NHSA_MAX_RETRIES"
ENV_BASE_DELAY = "NHSA_RETRY_BASE_DELAY"
ENV_MAX_DELAY = "NHSA_RETRY_MAX_DELAY"

DEFAULT_MAX_RETRIES = 3
DEFAULT_BASE_DELAY = 1.0
DEFAULT_MAX_DELAY = 8.0
MULTIPLIER = 2.0

T = TypeVar("T")


def is_retryable_error(error: BaseException) -> bool:
    """可重试分类：限定状态码 + 传输错误；其余（含 401/403/400）不重试。"""
    status = error_status(error)
    if status is not None:
        return status in RETRYABLE_STATUS_CODES
    return isinstance(error, RETRYABLE_TRANSPORT_ERRORS)


def backoff_delays(
    max_retries: int,
    *,
    base_delay: float = DEFAULT_BASE_DELAY,
    max_delay: float = DEFAULT_MAX_DELAY,
    multiplier: float = MULTIPLIER,
) -> list[float]:
    """第 1..max_retries 次重试的等待秒数：base × 2^n，封顶 max_delay。"""
    return [
        min(base_delay * (multiplier ** attempt), max_delay)
        for attempt in range(max_retries)
    ]


def _read_int(env: Mapping[str, str], name: str, default: int) -> int:
    raw = env.get(name, "")
    try:
        value = int(raw) if raw.strip() else default
    except ValueError:
        value = default
    return max(0, value)


def _read_float(env: Mapping[str, str], name: str, default: float) -> float:
    raw = env.get(name, "")
    try:
        value = float(raw) if raw.strip() else default
    except ValueError:
        value = default
    return max(0.0, value)


def execute_with_retries(
    action: Callable[[], T],
    *,
    max_retries: int | None = None,
    base_delay: float | None = None,
    max_delay: float | None = None,
    multiplier: float = MULTIPLIER,
    sleep: Callable[[float], None] | None = None,
    env: Mapping[str, str] | None = None,
) -> T:
    """执行动作；可重试错误按指数退避重试，非可重试立即抛。"""
    environ = env if env is not None else os.environ
    retries = _read_int(environ, ENV_MAX_RETRIES, DEFAULT_MAX_RETRIES) if max_retries is None else max(0, max_retries)
    base = _read_float(environ, ENV_BASE_DELAY, DEFAULT_BASE_DELAY) if base_delay is None else base_delay
    cap = _read_float(environ, ENV_MAX_DELAY, DEFAULT_MAX_DELAY) if max_delay is None else max_delay
    sleeper = sleep or time.sleep
    delays = backoff_delays(retries, base_delay=base, max_delay=cap, multiplier=multiplier)

    attempts = 0
    last_error: BaseException | None = None
    for attempt in range(retries + 1):
        attempts = attempt + 1
        try:
            return action()
        except Exception as exc:  # noqa: BLE001 - 分类函数决定重试与否
            last_error = exc
            if not is_retryable_error(exc) or attempt == retries:
                break
            sleeper(delays[attempt])

    assert last_error is not None
    if is_retryable_error(last_error):
        raise RetryExhaustedError(last_error, attempts=attempts, delays=delays)
    raise last_error
