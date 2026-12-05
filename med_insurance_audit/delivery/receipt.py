"""交付面 · 交付回执（id37）：谁复核 / 哪版规则集 / 放行拦截字段 / 未覆盖规则数 / 上报结果。

字段沿用参考实现回执分段语义（parties / consent / policy / execution / dataset），
本轮不签名（签名需密钥体系），但分段语义与字段含义对齐。
失败不静默：回执生成失败落 export_error.txt。
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ..errors import ReportError


@dataclass
class ReceiptBuilder:
    """交付回执构建器，五段逐项填充。"""

    period: str
    ruleset_version: str
    ruleset_fingerprint: str
    reviewer: str = ""
    recipient_role: str = ""
    allowed_fields: list[str] = field(default_factory=list)
    denied_fields: list[str] = field(default_factory=list)
    denial_basis: list[str] = field(default_factory=list)
    uncovered_rule_count: int = 0
    executed_layers: list[str] = field(default_factory=list)
    model_degraded: bool = False
    total_charges: int = 0
    finding_count: int = 0
    undecidable_count: int = 0
    report_status: str = "unreported"

    def build(self) -> dict[str, Any]:
        return {
            "parties": {
                "复核人": self.reviewer or "（未复核）",
                "接收方角色": self.recipient_role or "医保办",
                "生成时间": datetime.now(timezone.utc).isoformat(),
            },
            "consent": {
                "放行字段": list(self.allowed_fields),
                "拦截字段": list(self.denied_fields),
                "拦截依据": list(self.denial_basis),
                "默认策略": "命中不到授权规则即拒",
            },
            "policy": {
                "规则集版本": self.ruleset_version,
                "规则集指纹": self.ruleset_fingerprint,
                "未覆盖规则数": self.uncovered_rule_count,
            },
            "execution": {
                "执行层": list(self.executed_layers),
                "模型是否降级": self.model_degraded,
            },
            "dataset": {
                "结算月": self.period,
                "费用行总数": self.total_charges,
                "结论条数": self.finding_count,
                "未判定条数": self.undecidable_count,
            },
            "report_status": self.report_status,
        }


def write_receipt(receipt: dict[str, Any], path: Path, *, error_path: Path | None = None) -> Path:
    """写回执；失败落 export_error.txt 而不是静默不发回执。"""
    error_path = error_path or path.parent / "export_error.txt"
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(receipt, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    except OSError as exc:
        error_path.parent.mkdir(parents=True, exist_ok=True)
        error_path.write_text(f"回执生成失败：{exc}\n", encoding="utf-8")
        raise ReportError(f"回执生成失败：{exc}") from exc
    return path
