"""判定内核 · 语义层（id33）：医疗类合理使用 / 行为模式 + 模型不可达降级。

只对分解住院 / 挂床 / 串换 / 虚构 / 过度诊疗这类需要把政策条款语义与该条
费用诊疗上下文做比对归因的规则调用 ModelGateway。结论固定为「可疑」草稿并
置 need_human_review=true；模型不可达时只出确定性层结论，显式写明未覆盖
规则数，未判项写「未判定」而非「合规」，状态不被误推进。

负例保护：fraud-002（正常转科）证明纯时间规则会误伤，语义层输出仍须落
到「可疑」并交人工复核（凡模型给出了违规倾向，都只到可疑）。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Optional

from ..gateway.model_gateway import GatewayStatus, ModelGateway
from ..gateway.schema import (
    SchemaValidationError, build_request, fallback_undecidable, validate_response,
)
from .findings import (
    VERDICT_COMPLIANT, VERDICT_SUSPECT, VERDICT_UNDECIDABLE, OperatorResult,
)
from .operators import RuleContext, register_operator

SEMANTIC_RULE_PREFIXES = ("NEG-3.1", "NEG-3.2", "NEG-3.4", "NEG-3.5", "NEG-3.6")


def is_semantic_rule(rule_id: str) -> bool:
    return any(rule_id.startswith(prefix) for prefix in SEMANTIC_RULE_PREFIXES)


@dataclass
class SemanticOutcome:
    """语义层一条判定结果。"""

    rule_id: str
    verdict: str
    basis_quote: str
    evidence: dict[str, str] = field(default_factory=dict)
    need_human_review: bool = True
    degraded: bool = False


class SemanticEvaluator:
    """语义层判定器：经单一 ModelGateway 调用模型，固定可疑草稿。"""

    def __init__(self, gateway: ModelGateway | None, *, max_schema_retries: int = 1):
        self.gateway = gateway
        self.max_schema_retries = max_schema_retries
        self.uncovered_count = 0  # 未执行（模型不可达）的规则数

    def evaluate(
        self,
        rule_id: str,
        clause: str,
        quote: str,
        context: dict[str, Any],
    ) -> SemanticOutcome:
        """对一条语义类规则判定；模型不可达 → 不可判定且计入未覆盖。"""
        if self.gateway is None:
            return self._degrade(rule_id, "模型网关未配置")

        messages = [
            {"role": "system", "content": (
                "你是医保基金结算清单审核助手。按给定政策条款与该条费用的诊疗上下文做语义比对，"
                "只输出结构化结论。语义类结论最多为「可疑」，不得直接判「明确违规」。"
                "依据不足时输出「不可判定」并说明缺什么。"
            )},
            {"role": "user", "content": (
                f"规则：{rule_id}\n条款：{clause}\n原文：{quote}\n"
                f"诊疗上下文：{_safe_context(context)}\n"
                "请输出 JSON：{rule_id, verdict, basis_clause, basis_quote, "
                "evidence_fields, confidence, need_human_review}"
            )},
        ]
        response = self.gateway.chat(
            messages,
            response_format={"type": "json_object"},
            max_retries=2,
        )
        if not response.ok:
            return self._degrade(rule_id, f"模型不可达：{response.error or response.status.value}")

        for attempt in range(self.max_schema_retries + 1):
            try:
                validated = validate_response(response.content)
                if validated.verdict == "明确违规":
                    validated = validated.__class__(**{
                        **validated.__dict__, "verdict": VERDICT_SUSPECT, "need_human_review": True,
                    })
                return SemanticOutcome(
                    rule_id=rule_id,
                    verdict=validated.verdict,
                    basis_quote=validated.basis_quote or quote,
                    evidence=validated.evidence_fields,
                    need_human_review=True,
                )
            except (SchemaValidationError, ValueError):
                if attempt >= self.max_schema_retries:
                    self.uncovered_count += 1
                    fb = fallback_undecidable(rule_id)
                    return SemanticOutcome(rule_id, fb.verdict, fb.basis_quote, degraded=True)
                # 重试 1 次：重新请求模型
                response = self.gateway.chat(messages, response_format={"type": "json_object"}, max_retries=1)
                if not response.ok:
                    return self._degrade(rule_id, "校验重试时模型不可达")
        return self._degrade(rule_id, "语义层未产出结论")

    def _degrade(self, rule_id: str, reason: str) -> SemanticOutcome:
        self.uncovered_count += 1
        return SemanticOutcome(
            rule_id=rule_id, verdict=VERDICT_UNDECIDABLE,
            basis_quote=f"{reason}；该规则未执行，未判定不计入合规",
            need_human_review=False, degraded=True,
        )


def _safe_context(context: dict[str, Any]) -> str:
    """传给模型的上下文去掉患者标识（姓名/证件号/住院号），只留诊疗要素。"""
    blocked = {"姓名", "患者姓名", "证件号", "身份证号", "住院号", "name", "id_card", "patient_id", "visit_no"}
    safe = {k: v for k, v in (context or {}).items() if k not in blocked}
    import json
    return json.dumps(safe, ensure_ascii=False, default=str)
