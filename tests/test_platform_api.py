"""医保平台 GET 适配器测试（本地协议替身，明确标注非真实端点）。

覆盖：分页两页、字段缺失、新增未知字段、401、429、单页超时、六页中第五页失败。
"""

from __future__ import annotations

import pytest

from med_insurance_audit.adapters.base import ErrorCategory
from med_insurance_audit.adapters.platform_api import (
    ENV_BASE_URL, ENV_TOKEN, PlatformApiAdapter,
)
from med_insurance_audit.errors import ConfigError

ENV = {ENV_BASE_URL: "http://127.0.0.1:9", ENV_TOKEN: "test-token"}

ITEM = {
    "list_no": "<EX-L-1>", "diag_seq": "1", "admit_date": "2026-03-01",
    "discharge_date": "2026-03-10", "stay_days": 9, "discharge_type": "1",
    "total_amount": "500.00",
    "charges": [{"charge_seq": "1", "fee_category_code": "0101",
                 "fee_category_name": "床位费", "amount": "500.00", "charge_date": "2026-03-02"}],
}


def _page(items, *, next_page=None, total_pages=1):
    return {"items": items, "next_page": next_page, "total_pages": total_pages}


def test_pagination_two_pages():
    seen_pages = []

    def fetch(url, params, headers):
        assert headers["Authorization"] == "Bearer test-token"
        seen_pages.append(params["page"])
        if params["page"] == 1:
            return 200, _page([ITEM], next_page=2, total_pages=2)
        return 200, _page([dict(ITEM, list_no="<EX-L-2>")], total_pages=2)

    result = PlatformApiAdapter(fetch_page=fetch, env=ENV).load("2026-03")
    assert seen_pages == [1, 2]
    assert len(result.settlements) == 2
    assert not result.partial


def test_missing_required_field():
    bad = dict(ITEM)
    del bad["admit_date"]
    result_holder = {}

    def fetch(url, params, headers):
        return 200, _page([bad])

    with pytest.raises(Exception) as exc:
        PlatformApiAdapter(fetch_page=fetch, env=ENV).load("2026-03")
    assert "admit_date" in str(exc.value)
    assert getattr(exc.value, "category", None) == ErrorCategory.SCHEMA_MISMATCH


def test_unknown_field_warned_not_failed():
    extra = dict(ITEM, new_field_from_region="x")

    def fetch(url, params, headers):
        return 200, _page([extra])

    result = PlatformApiAdapter(fetch_page=fetch, env=ENV).load("2026-03")
    assert len(result.settlements) == 1
    assert any("new_field_from_region" in w for w in result.warnings)


@pytest.mark.parametrize("status", [401, 403])
def test_auth_failure_no_retry(status):
    calls = []

    def fetch(url, params, headers):
        calls.append(1)
        return status, {}

    with pytest.raises(Exception):
        PlatformApiAdapter(fetch_page=fetch, env=ENV).load("2026-03")
    assert len(calls) == 1  # 鉴权失败不重试


def test_429_retryable_classification():
    def fetch(url, params, headers):
        return 429, {}

    with pytest.raises(Exception) as exc:
        PlatformApiAdapter(fetch_page=fetch, env=ENV).load("2026-03")
    assert getattr(exc.value, "category", None) == ErrorCategory.ENDPOINT_ERROR
    assert "429" in str(exc.value)


def test_single_page_timeout():
    def fetch(url, params, headers):
        raise TimeoutError("read timeout")

    result = PlatformApiAdapter(fetch_page=fetch, env=ENV).load("2026-03")
    assert result.partial
    assert result.partial_pages == (1,)


def test_partial_failure_on_page_five():
    def fetch(url, params, headers):
        page = params["page"]
        if page == 5:
            raise TimeoutError("page 5 timeout")
        return 200, _page([ITEM], next_page=page + 1, total_pages=6)

    result = PlatformApiAdapter(fetch_page=fetch, env=ENV).load("2026-03")
    assert result.partial is True
    assert 5 in result.partial_pages
    assert len(result.settlements) == 4  # 前四页已取到，不假装完整


def test_missing_credentials():
    with pytest.raises(ConfigError, match=ENV_TOKEN):
        PlatformApiAdapter(fetch_page=lambda *a: (200, {}), env={ENV_BASE_URL: "http://x"}).load("2026-03")
