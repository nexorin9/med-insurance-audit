"""取数适配层 · HIS Oracle 只读视图。

SQL 参数化、只查只读视图 v_his_charge_detail；凭据只从环境变量读
（HIS_DB_DSN / HIS_DB_USER / HIS_DB_PASSWORD），缺任一即可执行报错退出码 1。
oracledb 是可选依赖，未安装时给安装提示而不是 traceback。

真实取数用 oracledb；测试用本地数据库替身（callable）执行同一段映射逻辑，
替身只在测试数据层，明确标注不是最终对接方式。
"""

from __future__ import annotations

import os
from datetime import date
from decimal import Decimal
from typing import Any, Callable, Optional, Sequence

from ..errors import ConfigError
from ..models import ChargeLine, IngestIssue
from .base import AdapterResult, ErrorCategory, build_error, to_result

VIEW_NAME = "v_his_charge_detail"
ENV_DSN = "HIS_DB_DSN"
ENV_USER = "HIS_DB_USER"
ENV_PASSWORD = "HIS_DB_PASSWORD"

REQUIRED_COLUMNS = (
    "清单号", "收费序号", "费用类别码", "费用类别名称", "金额", "费用发生日期", "执行科室码",
)

# SQL 只查只读视图，全部参数化，禁止拼接用户输入
SQL_SELECT = (
    "SELECT LIST_NO, CHARGE_SEQ, FEE_CODE, FEE_NAME, AMOUNT, CHARGE_DATE, DEPT_CODE "
    f"FROM {VIEW_NAME} WHERE PERIOD = :period"
)

# 替身类型：接收 (sql, params, ctx) 返回行序列；或抛异常模拟现场故障
Fetcher = Callable[[str, dict[str, Any], dict[str, Any]], Sequence[dict[str, Any]]]


def _env_credentials() -> tuple[str, str, str]:
    missing = [name for name in (ENV_DSN, ENV_USER, ENV_PASSWORD) if not os.environ.get(name)]
    if missing:
        raise ConfigError(
            "缺少环境变量：" + "、".join(missing) + "。"
            "HIS 只读视图取数需要这三个凭据；可改用文件投递形态（把 xlsx/csv 放进投递目录）。"
            f"示例：export {ENV_DSN}=host:1521/sid {ENV_USER}=readonly {ENV_PASSWORD}=xxx"
        )
    return os.environ[ENV_DSN], os.environ[ENV_USER], os.environ[ENV_PASSWORD]


def _parse_date(value: Any):
    if value is None or value == "":
        return None
    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(str(value)[:10])
    except (ValueError, TypeError):
        return None


def map_rows_to_charges(rows: Sequence[dict[str, Any]], source: str = VIEW_NAME):
    """把视图行映射成 ChargeLine；缺列 / 乱码按错误分类显式报错。"""
    charges: list[ChargeLine] = []
    issues: list[IngestIssue] = []
    for idx, row in enumerate(rows, start=1):
        present = set(row)
        missing = [c for c in REQUIRED_COLUMNS if c not in present and c.upper() not in present]
        if missing:
            actual = "、".join(sorted(present))
            raise build_error(
                "db_view", source, ErrorCategory.SCHEMA_MISMATCH,
                f"视图列与预期不符：缺列 {'、'.join(missing)}；库中实际列：{actual}",
                row=idx,
            )
        amount_raw = row.get("金额", row.get("AMOUNT"))
        try:
            amount = Decimal(str(amount_raw))
        except Exception:
            issues.append(IngestIssue(source, idx, "金额无法解析", str(amount_raw)))
            amount = None
        charge_date = _parse_date(row.get("费用发生日期", row.get("CHARGE_DATE")))
        name = str(row.get("费用类别名称", row.get("FEE_NAME")) or "")
        if "\ufffd" in name or ("Ã" in name and "Â" in name):
            raise build_error(
                "db_view", source, ErrorCategory.CHARSET_ERROR,
                "取回的中文列出现乱码；数据库字符集须为 UTF-8（AL32UTF8），"
                "请信息科调整视图字符集或改用文件投递形态",
                row=idx,
            )
        charges.append(
            ChargeLine(
                list_no=str(row.get("清单号", row.get("LIST_NO")) or ""),
                charge_seq=str(row.get("收费序号", row.get("CHARGE_SEQ")) or ""),
                fee_category_code=str(row.get("费用类别码", row.get("FEE_CODE")) or "") or None,
                fee_category_name=name or None,
                amount=amount,
                charge_date=charge_date,
                dept_code=str(row.get("执行科室码", row.get("DEPT_CODE")) or "") or None,
                source_row=idx,
                source_file=source,
            )
        )
    return charges, issues


class DbViewAdapter:
    """HIS Oracle 只读视图适配器。"""

    kind = "db_view"
    view_name = VIEW_NAME

    def __init__(self, fetcher: Optional[Fetcher] = None, *, env: Optional[dict[str, str]] = None):
        """fetcher 为测试替身；生产路径为 None 时走真实 oracledb。"""
        self._fetcher = fetcher
        self._env = env

    def _credentials(self) -> tuple[str, str, str]:
        if self._env is not None:
            missing = [n for n in (ENV_DSN, ENV_USER, ENV_PASSWORD) if not self._env.get(n)]
            if missing:
                raise ConfigError("缺少环境变量：" + "、".join(missing) + "。HIS 只读视图取数需要这三个凭据。")
            return self._env[ENV_DSN], self._env[ENV_USER], self._env[ENV_PASSWORD]
        return _env_credentials()

    def load(self, period: str, ctx: dict | None = None) -> AdapterResult:
        dsn, user, _ = self._credentials()

        if self._fetcher is not None:
            try:
                rows = self._fetcher(SQL_SELECT, {"period": period}, {"dsn": dsn, "user": user})
            except Exception as exc:
                # 替身也走同一套错误分类，保证现场与测试口径一致
                raise _classify_oracle_error(f"{dsn}/{VIEW_NAME}", exc) from exc
        else:
            rows = self._real_fetch(SQL_SELECT, {"period": period}, dsn, user)

        charges, issues = map_rows_to_charges(rows, source=f"{dsn}/{VIEW_NAME}")
        # 视图是费用明细形态，结算清单仍由文件投递提供
        return to_result((), charges, issues)

    def _real_fetch(self, sql: str, params: dict, dsn: str, user: str):
        try:
            import oracledb  # type: ignore
        except ImportError:
            raise build_error(
                "db_view", dsn, ErrorCategory.DEPENDENCY_MISSING,
                "未安装 oracledb。请执行 pip install oracledb 后重试；"
                "或改用文件投递形态（把费用明细 csv 放进投递目录）。"
            ) from None
        password = self._env[ENV_PASSWORD] if self._env else os.environ[ENV_PASSWORD]
        try:
            conn = oracledb.connect(user=user, password=password, dsn=dsn)
        except Exception as exc:
            raise build_error(
                "db_view", dsn, ErrorCategory.CONNECTION_FAILED,
                f"连接失败（{ENV_DSN}={dsn}）：{exc}。请信息科核对 DSN / 账号 / 网络。",
            ) from exc
        try:
            with conn.cursor() as cursor:
                cursor.execute(sql, params)
                cols = [d[0] for d in cursor.description or []]
                result = [dict(zip(cols, row)) for row in cursor.fetchall()]
            return result
        except Exception as exc:
            raise _classify_oracle_error(dsn, exc) from exc
        finally:
            conn.close()


def _classify_oracle_error(location: str, exc: Exception):
    """把 Oracle 错误码分成可执行报错（id21 五类失败路径）。"""
    text = str(exc)
    code = getattr(exc, "code", None)
    if code == 942 or "ORA-00942" in text:
        return build_error(
            "db_view", location, ErrorCategory.VIEW_NOT_FOUND,
            f"只读视图 {VIEW_NAME} 不存在（ORA-00942）。请信息科确认视图名；"
            f"本产品需要视图列：{'、'.join(REQUIRED_COLUMNS)}。",
        )
    if code == 1031 or "ORA-01031" in text:
        return build_error(
            "db_view", location, ErrorCategory.PERMISSION_DENIED,
            f"只读账号无权限（ORA-01031）。请授予 {ENV_USER} 对 {VIEW_NAME} 的 SELECT 权限。",
        )
    if "ORA-" in text:
        return build_error("db_view", location, ErrorCategory.ENDPOINT_ERROR, f"Oracle 错误：{text}")
    return build_error("db_view", location, ErrorCategory.CONNECTION_FAILED, f"连接或查询失败：{text}")
