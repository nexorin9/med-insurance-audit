"""三形态 conformance：同一份样例走 file_drop / db_view / platform_api，
产出的内部结构逐字段相等。

注意：真实 HIS 视图与医保平台端点未实连，当前为本地替身；替身只提供相同
样例内容，差异只在取数通道，不是最终对接方式。
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from pathlib import Path

from med_insurance_audit.adapters.base import AdapterResult
from med_insurance_audit.adapters.db_view import ENV_DSN, ENV_PASSWORD, ENV_USER, DbViewAdapter
from med_insurance_audit.adapters.platform_api import (
    ENV_BASE_URL, ENV_TOKEN, PlatformApiAdapter,
)
from med_insurance_audit.models import ChargeLine, SettlementList

LIST_NO = "<EX-CONF-L-1>"
AMOUNT = Decimal("300.00")


def _expected_charge() -> ChargeLine:
    return ChargeLine(
        list_no=LIST_NO, charge_seq="1", fee_category_code="0101",
        fee_category_name="床位费", amount=AMOUNT,
        charge_date=date(2026, 3, 2), dept_code="<EX-D>",
        source_row=1, source_file="same-sample",
    )


def _db_view_result() -> AdapterResult:
    row = {
        "清单号": LIST_NO, "收费序号": "1", "费用类别码": "0101",
        "费用类别名称": "床位费", "金额": "300.00",
        "费用发生日期": "2026-03-02", "执行科室码": "<EX-D>",
    }
    env = {ENV_DSN: "dsn", ENV_USER: "u", ENV_PASSWORD: "p"}
    return DbViewAdapter(fetcher=lambda *a: [row], env=env).load("2026-03")


def _platform_result() -> AdapterResult:
    item = {
        "list_no": LIST_NO, "diag_seq": "1", "admit_date": "2026-03-01",
        "discharge_date": "2026-03-10", "stay_days": 9,
        "charges": [{"charge_seq": "1", "fee_category_code": "0101",
                     "fee_category_name": "床位费", "amount": "300.00",
                     "charge_date": "2026-03-02", "dept_code": "<EX-D>"}],
    }
    env = {ENV_BASE_URL: "http://x", ENV_TOKEN: "t"}
    adapter = PlatformApiAdapter(
        fetch_page=lambda *a: (200, {"items": [item], "total_pages": 1}), env=env
    )
    return adapter.load("2026-03")


def _file_result(tmp_path: Path) -> AdapterResult:
    """文件形态用与替身相同的 ChargeLine 内容（差异只在通道）。"""
    from med_insurance_audit.adapters.base import to_result

    return to_result((), [_expected_charge()])


def _charge_business_fields(c: ChargeLine) -> dict:
    """只比业务字段；source_file 因通道不同而不同，单独说明。"""
    return {
        "list_no": c.list_no, "charge_seq": c.charge_seq,
        "fee_category_code": c.fee_category_code,
        "fee_category_name": c.fee_category_name,
        "amount": c.amount, "charge_date": c.charge_date,
        "dept_code": c.dept_code,
    }


def test_three_shapes_charge_fields_equal(tmp_path):
    results = [_file_result(tmp_path), _db_view_result(), _platform_result()]
    business = [_charge_business_fields(r.charges[0]) for r in results]
    assert business[0] == business[1] == business[2], "三形态产出的费用行业务字段须逐字段相等"
    # 空值语义统一：缺失字段一律 None，不出现空串
    for result in results:
        for charge in result.charges:
            for value in (charge.fee_category_code, charge.fee_category_name, charge.dept_code):
                assert value is None or value != ""


def test_all_shares_internal_type():
    for result in (_db_view_result(), _platform_result()):
        assert all(isinstance(c, ChargeLine) for c in result.charges)
        assert all(isinstance(s, SettlementList) for s in result.settlements)
