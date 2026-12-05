"""结论生命周期状态与本地持久化。"""

from .machine import (
    STATE_CONFIRMED,
    STATE_PENDING,
    STATE_REPORTED,
    STATE_REVIEWED,
    STATE_RULED,
    State,
    InvalidTransitionError,
    assert_transition,
    next_state,
)
from .store import StateStore

__all__ = [
    "State",
    "InvalidTransitionError",
    "assert_transition",
    "next_state",
    "StateStore",
    "STATE_PENDING",
    "STATE_REVIEWED",
    "STATE_RULED",
    "STATE_CONFIRMED",
    "STATE_REPORTED",
]
