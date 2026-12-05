"""结论生命周期状态机（id43）。

五态严格单向：pending（已收件）→ reviewed（已审）→ ruled（已判定）
→ confirmed（已人工复核）→ reported（已上报）。非法跃迁一律拒绝，
报错同时给出当前状态与目标状态，便于审核员定位卡在哪一步。
"""

from __future__ import annotations

from enum import Enum

from ..errors import AuditError

STATE_PENDING = "pending"
STATE_REVIEWED = "reviewed"
STATE_RULED = "ruled"
STATE_CONFIRMED = "confirmed"
STATE_REPORTED = "reported"

# 上报失败后的恢复态不属于主链五态：它保留在快照与回执上，
# 补报仍从 confirmed 推进到 reported，不引入第六条合法迁移。
PENDING_REPORT = "pending_report"


class State(str, Enum):
    PENDING = STATE_PENDING
    REVIEWED = STATE_REVIEWED
    RULED = STATE_RULED
    CONFIRMED = STATE_CONFIRMED
    REPORTED = STATE_REPORTED

    def __str__(self) -> str:  # pragma: no cover - 显示友好
        return self.value


ALLOWED_TRANSITIONS: dict[State, State] = {
    State.PENDING: State.REVIEWED,
    State.REVIEWED: State.RULED,
    State.RULED: State.CONFIRMED,
    State.CONFIRMED: State.REPORTED,
}


class InvalidTransitionError(AuditError):
    """非法状态跃迁；报错带当前状态与目标状态。"""

    exit_code = 3

    def __init__(self, current: State | str, target: State | str) -> None:
        self.current = str(current)
        self.target = str(target)
        super().__init__(
            f"非法状态跃迁：当前状态 {self.current} → 目标状态 {self.target}；"
            f"允许的路径是 {' → '.join(s.value for s in State)}"
        )


def next_state(current: State | str) -> State | None:
    """返回当前状态的唯一合法后继；终态返回 None。"""
    try:
        state = State(current)
    except ValueError as exc:
        raise InvalidTransitionError(current, STATE_REVIEWED) from exc
    return ALLOWED_TRANSITIONS.get(state)


def assert_transition(current: State | str, target: State | str) -> State:
    """校验迁移合法；非法时抛错并报出当前状态与目标状态。"""
    allowed = next_state(current)
    try:
        wanted = State(target)
    except ValueError as exc:
        raise InvalidTransitionError(current, target) from exc
    if allowed is None or allowed is not wanted:
        raise InvalidTransitionError(current, wanted)
    return wanted
