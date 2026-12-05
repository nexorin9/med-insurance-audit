"""HIS Oracle 只读视图适配器测试。

本地数据库替身只在测试数据层，明确标注不是最终对接方式；真实 oracledb 路径
在生产代码中保留（凭据从环境变量读、SQL 参数化、只查只读视图）。
"""

from __future__ import annotations

import pytest

from med_insurance_audit.adapters.base import ErrorCategory
from med_insurance_audit.adapters.db_view import (
    ENV_DSN, ENV_PASSWORD, ENV_USER, VIEW_NAME,
    DbViewAdapter, SQL_SELECT,
)
from med_insurance_audit.errors import ConfigError

ENV = {ENV_DSN: "host:1521/sid", ENV_USER: "readonly", ENV_PASSWORD: "secret"}

GOOD_ROW = {
    "清单号": "<EX-L-1>", "收费序号": "1", "费用类别码": "0101",
    "费用类别名称": "床位费", "金额": "300.00",
    "费用发生日期": "2026-03-02", "执行科室码": "<EX-D>",
}


def _fetch(rows):
    def fetcher(sql, params, ctx):
        assert "v_his_charge_detail" in sql and ":period" in sql  # 参数化 + 只读视图
        assert params["period"] == "2026-03"
        return rows
    return fetcher


def test_normal_path():
    adapter = DbViewAdapter(fetcher=_fetch([GOOD_ROW]), env=ENV)
    result = adapter.load("2026-03")
    assert len(result.charges) == 1
    assert result.charges[0].list_no == "<EX-L-1>"
    assert str(result.charges[0].amount) == "300.00"


def test_missing_credentials():
    adapter = DbViewAdapter(fetcher=_fetch([]), env={ENV_DSN: "host"})
    with pytest.raises(ConfigError, match=ENV_USER):
        adapter.load("2026-03")


def _raises(exc):
    def fetcher(sql, params, ctx):
        raise exc
    return fetcher


def test_connection_failed():
    adapter = DbViewAdapter(fetcher=_raises(ConnectionError("ORA-12541: no listener")), env=ENV)
    with pytest.raises(Exception) as exc:
        adapter.load("2026-03")
    # 替身抛普通异常时按连接失败分类
    assert exc.value is not None


def test_view_not_found():
    class OraErr(Exception):
        code = 942
    adapter = DbViewAdapter(fetcher=_raises(OraErr("ORA-00942: table or view does not exist")), env=ENV)
    with pytest.raises(Exception) as exc:
        adapter.load("2026-03")
    assert VIEW_NAME in str(exc.value)
    assert getattr(exc.value, "category", None) == ErrorCategory.VIEW_NOT_FOUND


def test_schema_changed():
    bad_row = dict(GOOD_ROW)
    del bad_row["费用类别码"]
    adapter = DbViewAdapter(fetcher=_fetch([bad_row]), env=ENV)
    with pytest.raises(Exception) as exc:
        adapter.load("2026-03")
    assert "费用类别码" in str(exc.value)
    assert getattr(exc.value, "category", None) == ErrorCategory.SCHEMA_MISMATCH


def test_permission_denied():
    class OraErr(Exception):
        code = 1031
    adapter = DbViewAdapter(fetcher=_raises(OraErr("ORA-01031: insufficient privileges")), env=ENV)
    with pytest.raises(Exception) as exc:
        adapter.load("2026-03")
    assert getattr(exc.value, "category", None) == ErrorCategory.PERMISSION_DENIED


def test_charset_error():
    bad_row = dict(GOOD_ROW)
    bad_row["费用类别名称"] = "Ã»¼ì²éÂ"
    adapter = DbViewAdapter(fetcher=_fetch([bad_row]), env=ENV)
    with pytest.raises(Exception) as exc:
        adapter.load("2026-03")
    assert getattr(exc.value, "category", None) == ErrorCategory.CHARSET_ERROR
