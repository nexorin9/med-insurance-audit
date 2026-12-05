"""语义层测试：模型可达出可疑草稿、不可达出确定性层结论且带未覆盖计数、产物无合规误标。"""

from __future__ import annotations

import json

from med_insurance_audit.engine.findings import VERDICT_SUSPECT, VERDICT_UNDECIDABLE
from med_insurance_audit.engine.semantic import SemanticEvaluator, is_semantic_rule
from med_insurance_audit.gateway.model_gateway import (
    ENV_API_KEY, ENV_BASE_URL, ENV_MODEL, GatewayConfig, ModelGateway,
)

ENV = {ENV_BASE_URL: "http://x/v1", ENV_API_KEY: "k", ENV_MODEL: "m"}


def _gateway(content):
    def transport(url, body, headers, timeout):
        return 200, {"choices": [{"message": {"content": content}}], "usage": {}}
    return ModelGateway(GatewayConfig.from_env(ENV), transport=transport)


def _verdict_json(verdict="可疑"):
    return json.dumps({
        "rule_id": "NEG-3.4-SWAP", "verdict": verdict, "basis_clause": "§3.4",
        "basis_quote": "费用清单与医嘱不符", "evidence_fields": {"e": "v"},
        "confidence": 0.8, "need_human_review": True,
    }, ensure_ascii=False)


def test_semantic_rule_detection():
    assert is_semantic_rule("NEG-3.4-SWAP")
    assert not is_semantic_rule("NEG-4.6-CHARGE-DATE")


def test_model_reachable_suspect_draft():
    ev = SemanticEvaluator(_gateway(_verdict_json()))
    out = ev.evaluate("NEG-3.4-SWAP", "§3.4", "串换", {"诊断": "肺炎"})
    assert out.verdict == VERDICT_SUSPECT
    assert out.need_human_review is True
    assert ev.uncovered_count == 0


def test_model_forced_violation_downgraded_to_suspect():
    ev = SemanticEvaluator(_gateway(_verdict_json("明确违规")))
    out = ev.evaluate("NEG-3.4-SWAP", "§3.4", "串换", {})
    assert out.verdict == VERDICT_SUSPECT  # 语义类只到可疑


def test_model_unreachable_undecidable_with_count():
    def transport(url, body, headers, timeout):
        return 503, {}
    gw = ModelGateway(GatewayConfig.from_env(ENV), transport=transport, sleep_fn=lambda s: None)
    ev = SemanticEvaluator(gw)
    out = ev.evaluate("NEG-3.4-SWAP", "§3.4", "串换", {})
    assert out.verdict == VERDICT_UNDECIDABLE
    assert out.degraded is True
    assert ev.uncovered_count == 1
    assert "不计入合规" in out.basis_quote


def test_no_gateway_degrade():
    ev = SemanticEvaluator(None)
    out = ev.evaluate("NEG-3.1-SPLIT-STAY", "§3.1", "分解住院", {})
    assert out.verdict == VERDICT_UNDECIDABLE
    assert ev.uncovered_count == 1


def test_no_compliant_mislabel_on_degrade():
    ev = SemanticEvaluator(None)
    out = ev.evaluate("NEG-3.6-FABRICATE", "§3.6", "虚构", {})
    assert out.verdict != "合规"
