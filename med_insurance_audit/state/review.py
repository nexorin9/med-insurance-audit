"""确认回写（id44）：复核表读回 → confirmed 记录 → 上报前校验。

审核员在 复核表.csv 上逐条勾选或驳回并写原因；本模块把勾选写进
confirmed 状态，把驳回剔除并保留原因。任何缺列、非法取值、原因缺失、
日期格式错误都报出列名与行号，不静默跳过。
"""

from __future__ import annotations

import csv
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from ..errors import AuditError, FindingError
from ..export.idempotency import review_fingerprint
from ..export.tables import REVIEW_COLUMNS
from .machine import State
from .store import StateStore

CONFIRM_WORDS = frozenset({"勾选", "确认", "通过"})
REJECT_WORDS = frozenset({"驳回", "剔除"})


class ReviewValidationError(AuditError):
    """复核表格式或取值错误。"""

    exit_code = 3


@dataclass(frozen=True)
class ReviewRecord:
    verdict_id: str
    decision: str
    reviewer: str
    reviewed_at: str
    reason: str = ""
    row_no: int = 0


@dataclass
class ReviewResult:
    records: list[ReviewRecord] = field(default_factory=list)
    confirmed_ids: list[str] = field(default_factory=list)
    rejected_ids: list[str] = field(default_factory=list)
    review_fp: str = "no-review"

    @property
    def confirmed_count(self) -> int:
        return len(self.confirmed_ids)

    @property
    def rejected_count(self) -> int:
        return len(self.rejected_ids)

    def stats(self) -> dict[str, int | str]:
        return {
            "结论条数": len(self.records),
            "确认条数": self.confirmed_count,
            "驳回条数": self.rejected_count,
            "复核表指纹": self.review_fp,
        }


def _parse_review_time(raw: str, *, row_no: int) -> str:
    """校验并归一化审核时间；非法即报行号。"""
    value = raw.strip()
    if not value:
        raise ReviewValidationError(
            f"复核表第 {row_no} 行「审核日期」为空；勾选或驳回必须填写审核日期。"
        )
    candidate = value[:-1] + "+00:00" if value.endswith("Z") else value
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d", "%Y/%m/%d"):
        try:
            return datetime.strptime(candidate, fmt).isoformat(timespec="seconds")
        except ValueError:
            continue
    try:
        parsed = datetime.fromisoformat(candidate)
        return parsed.isoformat(timespec="seconds")
    except ValueError as exc:
        raise ReviewValidationError(
            f"复核表第 {row_no} 行「审核日期」格式非法：{value}；"
            "请用 YYYY-MM-DD 或 YYYY-MM-DD HH:MM:SS。"
        ) from exc


def read_review_table(path: str | Path) -> ReviewResult:
    """读回复核表并逐行校验；空审核结论表示未审，直接跳过。"""
    csv_path = Path(path)
    if not csv_path.is_file():
        raise ReviewValidationError(
            f"复核表不存在：{csv_path}；先跑 report 生成 复核表.csv。"
        )

    with csv_path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        header = reader.fieldnames or []
        missing = [column for column in REVIEW_COLUMNS if column not in header]
        if missing:
            raise ReviewValidationError(
                f"复核表 {csv_path} 缺列：{'、'.join(missing)}；"
                f"应有列：{'、'.join(REVIEW_COLUMNS)}。"
            )

        result = ReviewResult(review_fp=review_fingerprint(csv_path))
        seen: set[str] = set()
        for offset, row in enumerate(reader, start=2):
            verdict_id = (row.get("结论id") or "").strip()
            if not verdict_id:
                raise ReviewValidationError(
                    f"复核表第 {offset} 行「结论id」为空；不能静默跳过。"
                )
            if verdict_id in seen:
                raise ReviewValidationError(
                    f"复核表第 {offset} 行「结论id」重复：{verdict_id}。"
                )
            seen.add(verdict_id)

            decision = (row.get("审核结论") or "").strip()
            if not decision:
                continue
            if decision in CONFIRM_WORDS:
                canonical = "确认"
            elif decision in REJECT_WORDS:
                canonical = "驳回"
            else:
                raise ReviewValidationError(
                    f"复核表第 {offset} 行「审核结论」取值非法：{decision}；"
                    f"只允许 {'、'.join(sorted(CONFIRM_WORDS | REJECT_WORDS))}。"
                )

            reviewer = (row.get("审核人") or "").strip()
            if not reviewer:
                raise ReviewValidationError(
                    f"复核表第 {offset} 行「审核人」为空；确认或驳回必须写明审核人。"
                )
            reviewed_at = _parse_review_time(row.get("审核日期") or "", row_no=offset)
            reason = (row.get("驳回原因") or "").strip()
            if canonical == "驳回" and not reason:
                raise ReviewValidationError(
                    f"复核表第 {offset} 行「驳回原因」为空；驳回必须写明原因。"
                )

            record = ReviewRecord(
                verdict_id=verdict_id,
                decision=canonical,
                reviewer=reviewer,
                reviewed_at=reviewed_at,
                reason=reason,
                row_no=offset,
            )
            result.records.append(record)
            if canonical == "确认":
                result.confirmed_ids.append(verdict_id)
            else:
                result.rejected_ids.append(verdict_id)

    return result


def apply_review(store: StateStore, result: ReviewResult, *, actor: str = "review") -> ReviewResult:
    """把复核结果写进状态库；确认走 ruled→confirmed，驳回只留原因不改状态。"""
    for record in result.records:
        current = store.state_of(record.verdict_id)
        if current is None:
            raise FindingError(
                f"结论 {record.verdict_id} 未登记，不能回写复核结果；先跑 run 生成结论。"
            )
        if record.decision == "确认" and current in (State.RULED, State.CONFIRMED):
            if current is State.RULED:
                store.transition(
                    record.verdict_id, State.CONFIRMED,
                    actor=actor or record.reviewer, at=record.reviewed_at,
                )
        store.record_review(
            record.verdict_id,
            decision=record.decision,
            reviewer=record.reviewer,
            reviewed_at=record.reviewed_at,
            reason=record.reason,
            review_fingerprint=result.review_fp,
        )
    return result


def require_confirmed(store: StateStore, period: str) -> list[dict[str, str]]:
    """上报前校验：没有 confirmed 记录就拒绝执行，并给可执行提示。"""
    confirmed = store.confirmed(period)
    if not confirmed:
        raise FindingError(
            f"结算月 {period} 没有 confirmed 记录，拒绝上报。"
            "先审核 复核表.csv 的「审核结论」列，再跑 review 子命令。"
        )
    return confirmed
