"""出站错误分类。

配置缺失沿用退出码 1；上报过程失败沿用退出码 4。
鉴权失败（401/403）单独成类，重试策略直接判不重试。
"""

from __future__ import annotations

from typing import Any

from ..errors import AuditError, ConfigError


class PlatformConfigError(ConfigError):
    """出站凭据或地址缺失。"""


class PlatformError(AuditError):
    """上报阶段失败。"""

    exit_code = 4


class PlatformHttpError(PlatformError):
    """平台返回非 2xx；保留状态码与响应体。"""

    def __init__(self, status: int, body: str = "") -> None:
        self.status = int(status)
        self.body = body
        super().__init__(f"医保平台上报失败，HTTP {self.status}：{body[:200]}")


class PlatformAuthError(PlatformHttpError):
    """401/403 鉴权失败，不重试。"""

    def __init__(self, status: int, body: str = "") -> None:
        super().__init__(status, body)


class RetryExhaustedError(PlatformError):
    """可重试错误超过次数上限。"""

    def __init__(
        self,
        last_error: BaseException,
        *,
        attempts: int,
        delays: list[float] | None = None,
    ) -> None:
        self.last_error = last_error
        self.attempts = attempts
        self.delays = list(delays or [])
        detail = f"最后错误：{type(last_error).__name__}: {last_error}"
        super().__init__(
            f"出站上报重试 {len(self.delays)} 次后仍失败（共 {attempts} 次尝试）；{detail}"
        )


def error_status(error: Any) -> int | None:
    """从多种异常形态里取 HTTP 状态码。"""
    status = getattr(error, "status", None)
    if isinstance(status, int):
        return status
    response = getattr(error, "response", None)
    code = getattr(response, "status_code", None)
    return int(code) if isinstance(code, int) else None
