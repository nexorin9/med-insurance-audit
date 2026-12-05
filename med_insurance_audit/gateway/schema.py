"""模型结构化输出 schema 校验（id32）。

固定的响应 schema：{rule_id, verdict, basis_clause, basis_quote,
evidence_fields[], confidence, need_human_review}。请求带
response_format=json_schema，端点不支持时降级 json_object。
校验失败 → 重试 1 次 → 仍失败则该条降级「不可判定」，绝不猜。
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any

from ..engine.findings import VERDICT_LEVELS

REQUIRED_RESPONSE_FIELDS = (
    "rule_id", "verdict", "basis_clause", "basis_quote",
    "evidence_fields", "confidence", "need_human_review",
)

# 请求给模型的 json_schema（OpenAI-compatible）
RESPONSE_JSON_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "rule_id": {"type": "string"},
        "verdict": {"type": "string", "enum": list(VERDICT_LEVELS)},
        "basis_clause": {"type": "string"},
        "basis_quote": {"type": "string"},
        "evidence_fields": {"type": "object"},
        "confidence": {"type": "number"},
        "need_human_review": {"type": "boolean"},
    },
    "required": list(REQUIRED_RESPONSE_FIELDS),
}


class SchemaValidationError(ValueError):
    """模型响应不满足固定 schema。"""


@dataclass(frozen=True)
class ValidatedResponse:
    rule_id: str
    verdict: str
    basis_clause: str
    basis_quote: str
    evidence_fields: dict[str, str]
    confidence: float
    need_human_review: bool


def build_request(messages: list[dict[str, str]], *, model: str, json_schema: bool = True) -> dict[str, Any]:
    """构造 chat/completions 请求体；端点不支持 json_schema 时调用方改 json_object。"""
    body: dict[str, Any] = {"model": model, "messages": messages, "temperature": 0}
    if json_schema:
        body["response_format"] = {
            "type": "json_schema",
            "json_schema": {"name": "audit_verdict", "strict": True, "schema": RESPONSE_JSON_SCHEMA},
        }
    else:
        body["response_format"] = {"type": "json_object"}
    return body


def parse_response(raw: str) -> dict[str, Any]:
    """从模型文本里解析 JSON（容忍 ```json 代码块包裹）。"""
    text = raw.strip()
    if text.startswith("```"):
        text = text.split("```", 2)[1]
        if text.startswith("json"):
            text = text[4:]
        text = text.strip()
    return json.loads(text)


def validate_response(raw: str) -> ValidatedResponse:
    """校验响应 schema；失败抛 SchemaValidationError。"""
    try:
        data = parse_response(raw)
    except (json.JSONDecodeError, ValueError) as exc:
        raise SchemaValidationError(f"响应不是合法 JSON：{exc}") from exc
    if not isinstance(data, dict):
        raise SchemaValidationError("响应顶层必须是对象")
    missing = [f for f in REQUIRED_RESPONSE_FIELDS if f not in data]
    if missing:
        raise SchemaValidationError("响应缺字段：" + "、".join(missing))
    verdict = data["verdict"]
    if verdict not in VERDICT_LEVELS:
        raise SchemaValidationError(f"verdict 取值非法：{verdict}")
    try:
        confidence = float(data["confidence"])
    except (TypeError, ValueError) as exc:
        raise SchemaValidationError(f"confidence 非法：{data['confidence']}") from exc
    evidence = data["evidence_fields"]
    if not isinstance(evidence, dict):
        raise SchemaValidationError("evidence_fields 必须是对象")
    return ValidatedResponse(
        rule_id=str(data["rule_id"]),
        verdict=verdict,
        basis_clause=str(data["basis_clause"] or ""),
        basis_quote=str(data["basis_quote"] or ""),
        evidence_fields={str(k): str(v) for k, v in evidence.items()},
        confidence=confidence,
        need_human_review=bool(data["need_human_review"]),
    )


def fallback_undecidable(rule_id: str) -> ValidatedResponse:
    """校验两次都失败 → 该条降级不可判定，绝不猜。"""
    return ValidatedResponse(
        rule_id=rule_id, verdict="不可判定",
        basis_clause="", basis_quote="模型响应校验失败，降级不可判定",
        evidence_fields={}, confidence=0.0, need_human_review=True,
    )
