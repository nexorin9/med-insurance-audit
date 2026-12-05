"""模型调用审计 model_calls.jsonl（id32）。

每次调用落：时间 / 规则 id / 模型名 / 耗时 / token 数 / 是否降级 / 降级原因。
写盘前过字段白名单，患者标识字段（姓名 / 证件号 / 住院号等）一律不落盘。
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

# 允许的审计字段白名单（不在白名单的一律不落盘）
AUDIT_WHITELIST = (
    "ts", "rule_id", "model", "elapsed_ms", "prompt_tokens", "completion_tokens",
    "degraded", "degrade_reason", "status",
)

# 患者标识字段黑名单：即使误传进来也拦截
PATIENT_IDENTIFIER_KEYS = frozenset({
    "姓名", "患者姓名", "证件号", "身份证号", "住院号", "就诊号", "病案号",
    "name", "patient_name", "id_card", "patient_id", "visit_no", "admit_no",
})


def _redact(value: Any) -> Any:
    if isinstance(value, dict):
        return {k: _redact(v) for k, v in value.items() if k not in PATIENT_IDENTIFIER_KEYS}
    if isinstance(value, list):
        return [_redact(v) for v in value]
    return value


class CallAudit:
    """单次运行的调用审计器，按行追加写 model_calls.jsonl。"""

    def __init__(self, path: Path):
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def record(
        self,
        *,
        rule_id: str,
        model: str,
        elapsed_ms: int,
        prompt_tokens: int = 0,
        completion_tokens: int = 0,
        degraded: bool = False,
        degrade_reason: str = "",
        status: str = "ok",
    ) -> dict[str, Any]:
        entry = {
            "ts": datetime.now(timezone.utc).isoformat(),
            "rule_id": rule_id,
            "model": model,
            "elapsed_ms": elapsed_ms,
            "prompt_tokens": prompt_tokens,
            "completion_tokens": completion_tokens,
            "degraded": degraded,
            "degrade_reason": degrade_reason,
            "status": status,
        }
        safe = {k: _redact(v) for k, v in entry.items() if k in AUDIT_WHITELIST}
        with self.path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(safe, ensure_ascii=False) + "\n")
        return safe
