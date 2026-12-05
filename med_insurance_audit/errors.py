"""错误分类与 fail fast 语义。

参照院内运维习惯：配置或凭据缺失是操作员错误，不是程序缺陷 —— 打可执行报错、
给退出码，不打 traceback。退出码约定：

====  ==========================================================
码    含义
====  ==========================================================
0     正常结束
1     配置或凭据缺失
2     取数失败
3     判定或校验失败
4     上报失败
====  ==========================================================
"""

from __future__ import annotations

import sys
from typing import NoReturn


class AuditError(Exception):
    """本产品所有可预期错误的基类。"""

    exit_code = 1


class ConfigError(AuditError):
    """配置或凭据缺失 / 非法。"""

    exit_code = 1


class IngestError(AuditError):
    """取数失败：文件缺失、缺列、表头错位、编码不可判定等。"""

    exit_code = 2


class RulesetError(AuditError):
    """规则集装载或校验失败。"""

    exit_code = 3


class FindingError(AuditError):
    """判定阶段失败。"""

    exit_code = 3


class ReportError(AuditError):
    """导出 / 上报阶段失败。"""

    exit_code = 4


def fail_fast(message: str, exit_code: int = 1) -> NoReturn:
    """打印可执行报错并退出，不抛 traceback。"""
    print(f"[错误] {message}", file=sys.stderr)
    raise SystemExit(exit_code)
