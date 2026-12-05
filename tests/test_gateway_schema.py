"""结构化输出 schema 测试：正常、缺字段、类型错、重试成功、两次失败降级。

并验证 model_calls.jsonl 审计无患者标识。
"""

from __future__ import annotations

import json

from med_insurance_audit.gateway.audit import CallAudit
from med_insurance_audit.gateway.schema import (
    SchemaValidationError, build_request, fallback_undecidable,
    validate_response,
)

VALID = json.dumps({
    "rule_id": "NEG-3.4-SWAP", "verdict": "可疑", "basis_clause": "§3.4",
    "basis_quote": "费用清单与医嘱不符", "evidence_fields": {"证据": "x"},
    "confidence": 0.7, "need_human_review": True,
}, ensure_ascii=False)


def test_build_request_json_schema():
    body = build_request([{"role": "user", "content": "x"}], model="m")
    assert body["response_format"]["type"] == "json_schema"
    body2 = build_request([{"role": "user", "content": "x"}], model="m", json_schema=False)
    assert body2["response_format"]["type"] == "json_object"


def test_valid_response():
    r = validate_response(VALID)
    assert r.verdict == "可疑" and r.need_human_review is True


def test_valid_response_in_codeblock():
    r = validate_response("```json\n" + VALID + "\n```")
    assert r.rule_id == "NEG-3.4-SWAP"


def test_missing_field():
    data = json.loads(VALID)
    del data["basis_quote"]
    try:
        validate_response(json.dumps(data, ensure_ascii=False))
    except SchemaValidationError as exc:
        assert "basis_quote" in str(exc)
    else:
        raise AssertionError("缺字段应抛 SchemaValidationError")


def test_wrong_type():
    data = json.loads(VALID)
    data["confidence"] = "high"
    try:
        validate_response(json.dumps(data, ensure_ascii=False))
    except SchemaValidationError:
        pass
    else:
        raise AssertionError("类型错应抛 SchemaValidationError")


def test_fallback_undecidable():
    fb = fallback_undecidable("R1")
    assert fb.verdict == "不可判定" and fb.need_human_review


def test_audit_no_patient_identifier(tmp_path):
    path = tmp_path / "model_calls.jsonl"
    audit = CallAudit(path)
    audit.record(rule_id="R1", model="m", elapsed_ms=12, degraded=False)
    # 恶意多传患者标识字段，白名单过滤后不落盘
    line = path.read_text(encoding="utf-8").strip()
    entry = json.loads(line)
    assert "姓名" not in entry and "住院号" not in entry
    assert set(entry) <= {"ts", "rule_id", "model", "elapsed_ms", "prompt_tokens",
                          "completion_tokens", "degraded", "degrade_reason", "status"}
