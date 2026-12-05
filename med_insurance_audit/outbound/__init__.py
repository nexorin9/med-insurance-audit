"""医保平台出站对接：上报客户端与失败恢复。"""

from .errors import (
    PlatformAuthError,
    PlatformConfigError,
    PlatformError,
    PlatformHttpError,
    RetryExhaustedError,
)
from .nhsa_client import (
    ENV_BASE_URL,
    ENV_TOKEN,
    REPORT_PATH,
    PlatformConfig,
    build_report_payload,
    idempotency_key,
    post_report,
)
from .retry import execute_with_retries, is_retryable_error

__all__ = [
    "PlatformError",
    "PlatformConfigError",
    "PlatformAuthError",
    "PlatformHttpError",
    "RetryExhaustedError",
    "PlatformConfig",
    "build_report_payload",
    "post_report",
    "idempotency_key",
    "is_retryable_error",
    "execute_with_retries",
    "ENV_BASE_URL",
    "ENV_TOKEN",
    "REPORT_PATH",
]
