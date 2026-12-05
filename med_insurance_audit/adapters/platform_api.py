"""取数适配层 · 医保平台 GET。

GET {base_url}/api/v1/medical-insurance/settlement-lists?period=&page=
Bearer $NHSA_PLATFORM_TOKEN；base_url 从 $NHSA_PLATFORM_BASE_URL 读。
真实接口会分页、字段增删、回错误码、超时、部分成功，五类都有确定行为。

测试用本地协议替身（callable），明确标注非真实端点。
"""

from __future__ import annotations

import os
from typing import Any, Callable, Optional, Sequence

import httpx

from ..errors import ConfigError
from ..models import ChargeLine, SettlementList
from .base import AdapterResult, ErrorCategory, build_error, to_result

ENV_BASE_URL = "NHSA_PLATFORM_BASE_URL"
ENV_TOKEN = "NHSA_PLATFORM_TOKEN"
PATH = "/api/v1/medical-insurance/settlement-lists"
MAX_PAGE_SIZE = 500

REQUIRED_FIELDS = ("list_no", "admit_date", "discharge_date")

# 替身：接收 (url, params, headers) 返回 (status_code, json_body) 或抛异常
FetchPage = Callable[[str, dict[str, Any], dict[str, str]], tuple[int, dict[str, Any]]]


def _credentials(env: Optional[dict[str, str]] = None) -> tuple[str, str]:
    source = env or os.environ
    missing = [n for n in (ENV_BASE_URL, ENV_TOKEN) if not source.get(n)]
    if missing:
        raise ConfigError(
            "缺少环境变量：" + "、".join(missing) + "。"
            "医保平台 GET 取数需要这两个凭据；可改用文件投递形态。"
        )
    return source[ENV_BASE_URL].rstrip("/"), source[ENV_TOKEN]


class PlatformApiAdapter:
    """医保平台 GET 适配器。"""

    kind = "platform_api"

    def __init__(self, fetch_page: Optional[FetchPage] = None, *, env: Optional[dict[str, str]] = None):
        """fetch_page 为本地协议替身（非真实端点）；生产路径为 None 走 httpx。"""
        self._fetch_page = fetch_page
        self._env = env

    def _get_page(self, url: str, params: dict, headers: dict, timeout: float):
        if self._fetch_page is not None:
            return self._fetch_page(url, params, headers)
        try:
            response = httpx.get(url, params=params, headers=headers, timeout=timeout)
        except httpx.TimeoutException:
            raise build_error("platform_api", url, ErrorCategory.TIMEOUT, f"单页请求超时：{url}") from None
        except httpx.RequestError as exc:
            raise build_error("platform_api", url, ErrorCategory.CONNECTION_FAILED, f"连接失败：{exc}") from None
        return response.status_code, (response.json() if response.content else {})

    def load(self, period: str, ctx: dict | None = None) -> AdapterResult:
        base_url, token = _credentials(self._env)
        url = base_url + PATH
        headers = {"Authorization": f"Bearer {token}"}
        timeout = float((ctx or {}).get("timeout", 10.0))

        settlements: list[SettlementList] = []
        charges: list[ChargeLine] = []
        warnings: list[str] = []
        failed_pages: list[int] = []
        page = 1
        while True:
            try:
                status, body = self._get_page(
                    url, {"period": period, "page": page, "page_size": MAX_PAGE_SIZE}, headers, timeout
                )
            except Exception as exc:
                failed_pages.append(page)
                warnings.append(f"第 {page} 页取数失败：{exc}")
                break  # 部分成功：返回已取到的页，不假装完整

            if status in (401, 403):
                raise build_error(
                    "platform_api", url, ErrorCategory.CREDENTIAL_MISSING,
                    f"鉴权失败（HTTP {status}）。请检查 $NHSA_PLATFORM_TOKEN 是否有效；不重试。",
                )
            if status == 404:
                raise build_error(
                    "platform_api", url, ErrorCategory.ENDPOINT_ERROR,
                    f"路径或口径不对（HTTP 404）：{url}。请核对统筹区接口开通口径。",
                )
            if status == 429 or 500 <= status < 600:
                raise build_error(
                    "platform_api", url, ErrorCategory.ENDPOINT_ERROR,
                    f"端点错误（HTTP {status}），可重试。",
                )
            if status >= 400:
                raise build_error("platform_api", url, ErrorCategory.ENDPOINT_ERROR, f"HTTP {status}")

            items = body.get("items") or body.get("data") or []
            # 字段增删：缺必需字段报错；未知字段忽略但计入告警
            known = set(REQUIRED_FIELDS) | {
                "diag_seq", "patient_age", "patient_gender", "hospital_level",
                "charges", "fee_amounts", "total_amount", "receiving_org_name",
                "receiving_org_code", "homepage_primary_diagnosis",
            }
            for idx, item in enumerate(items):
                missing = [f for f in REQUIRED_FIELDS if f not in item]
                if missing:
                    raise build_error(
                        "platform_api", url, ErrorCategory.SCHEMA_MISMATCH,
                        f"响应缺必需字段：{'、'.join(missing)}（第 {page} 页第 {idx + 1} 条）；"
                        "该统筹区返回口径可能不同。",
                        row=idx + 1,
                    )
                unknown = set(item) - known
                if unknown:
                    warnings.append(f"第 {page} 页第 {idx + 1} 条出现未知字段：{'、'.join(sorted(unknown))}")
                settlements.append(_item_to_settlement(item, page, idx + 1))
                for cidx, charge in enumerate(item.get("charges") or []):
                    charges.append(_item_charge_to_charge(charge, item["list_no"], page, cidx + 1))

            if not items or not body.get("next_page") and page >= (body.get("total_pages") or page):
                break
            page += 1
            if page > 100:  # 单页上限写死，防止死循环
                warnings.append("分页超过 100 页上限，已停止")
                failed_pages.append(page)
                break

        return to_result(
            settlements, charges,
            partial=bool(failed_pages),
            partial_pages=tuple(failed_pages),
            warnings=tuple(warnings),
        )


def _date(value: Any):
    if not value:
        return None
    try:
        from datetime import date
        return date.fromisoformat(str(value)[:10])
    except (ValueError, TypeError):
        return None


def _item_to_settlement(item: dict, page: int, idx: int) -> SettlementList:
    from decimal import Decimal

    fees = {k: Decimal(str(v)) for k, v in (item.get("fee_amounts") or {}).items()}
    return SettlementList(
        list_no=str(item["list_no"]),
        diag_seq=str(item.get("diag_seq") or "1"),
        visit_no=str(item["visit_no"]) if item.get("visit_no") is not None else None,
        admit_date=_date(item.get("admit_date")),
        discharge_date=_date(item.get("discharge_date")),
        stay_days=int(item["stay_days"]) if item.get("stay_days") is not None else None,
        discharge_type=str(item["discharge_type"]) if item.get("discharge_type") is not None else None,
        receiving_org_name=item.get("receiving_org_name"),
        receiving_org_code=item.get("receiving_org_code"),
        patient_age=item.get("patient_age"),
        patient_gender=item.get("patient_gender"),
        hospital_level=item.get("hospital_level"),
        homepage_primary_diagnosis=item.get("homepage_primary_diagnosis"),
        fee_amounts=fees,
        total_amount=Decimal(str(item["total_amount"])) if item.get("total_amount") is not None else None,
        source_row=idx,
        source_file=f"{PATH}?page={page}",
    )


def _item_charge_to_charge(charge: dict, list_no: str, page: int, idx: int) -> ChargeLine:
    from decimal import Decimal

    return ChargeLine(
        list_no=list_no,
        charge_seq=str(charge.get("charge_seq") or idx),
        fee_category_code=str(charge["fee_category_code"]) if charge.get("fee_category_code") is not None else None,
        fee_category_name=charge.get("fee_category_name"),
        amount=Decimal(str(charge["amount"])) if charge.get("amount") is not None else None,
        charge_date=_date(charge.get("charge_date")),
        dept_code=charge.get("dept_code"),
        source_row=idx,
        source_file=f"{PATH}?page={page}",
    )
