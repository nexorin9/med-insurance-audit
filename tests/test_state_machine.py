"""状态机与状态存储（id43）。"""

from __future__ import annotations

import pytest

from med_insurance_audit.state import (
    InvalidTransitionError,
    State,
    StateStore,
    assert_transition,
)


def test_five_legal_transitions_each_pass():
    pairs = [
        (State.PENDING, State.REVIEWED),
        (State.REVIEWED, State.RULED),
        (State.RULED, State.CONFIRMED),
        (State.CONFIRMED, State.REPORTED),
    ]
    for current, target in pairs:
        assert assert_transition(current, target) is target
    # 收件后直接判定完成也走 reviewed 段，不跳步
    assert assert_transition("reviewed", "ruled") is State.RULED


def test_full_lifecycle_records_actor_and_time(tmp_path):
    store = StateStore(tmp_path / "state.sqlite3")
    store.register("c1", "2026-03")
    store.transition("c1", State.REVIEWED, actor="scanner")
    store.transition("c1", State.RULED, actor="engine")
    store.transition("c1", State.CONFIRMED, actor="reviewer", at="2026-03-02T09:00:00+00:00")
    store.transition("c1", State.REPORTED, actor="platform")
    assert store.state_of("c1") is State.REPORTED
    history = store.history("c1")
    assert [(h.from_state, h.to_state) for h in history] == [
        ("pending", "reviewed"),
        ("reviewed", "ruled"),
        ("ruled", "confirmed"),
        ("confirmed", "reported"),
    ]
    assert [h.actor for h in history] == ["scanner", "engine", "reviewer", "platform"]
    assert history[2].at == "2026-03-02T09:00:00+00:00"
    store.close()


def test_report_without_review_is_rejected(tmp_path):
    store = StateStore(tmp_path / "state.sqlite3")
    store.register("c1", "2026-03")
    store.transition("c1", State.REVIEWED, actor="scanner")
    store.transition("c1", State.RULED, actor="engine")
    with pytest.raises(InvalidTransitionError) as exc:
        store.transition("c1", State.REPORTED, actor="platform")
    assert "ruled" in str(exc.value)
    assert "reported" in str(exc.value)
    store.close()


def test_confirm_before_ruled_is_rejected(tmp_path):
    store = StateStore(tmp_path / "state.sqlite3")
    store.register("c1", "2026-03")
    store.transition("c1", State.REVIEWED, actor="scanner")
    with pytest.raises(InvalidTransitionError) as exc:
        store.transition("c1", State.CONFIRMED, actor="reviewer")
    assert "reviewed" in str(exc.value)
    assert "confirmed" in str(exc.value)
    store.close()


def test_backward_transition_is_rejected(tmp_path):
    store = StateStore(tmp_path / "state.sqlite3")
    store.register("c1", "2026-03")
    for target in State:
        if target is State.PENDING:
            continue
        store.transition("c1", target, actor="flow")
    with pytest.raises(InvalidTransitionError) as exc:
        store.transition("c1", State.CONFIRMED, actor="reviewer")
    assert "reported" in str(exc.value)
    assert "confirmed" in str(exc.value)
    store.close()


def test_snapshot_is_immutable(tmp_path):
    store = StateStore(tmp_path / "state.sqlite3")
    store.save_snapshot("key1", "2026-03", path="out/结论包-key1", state=State.RULED)
    store.save_snapshot("key1", "2026-03", path="out/other", state=State.CONFIRMED)
    snapshot = store.snapshot("key1")
    assert snapshot is not None
    assert snapshot.package_path == "out/结论包-key1"
    assert snapshot.state == "ruled"
    store.close()
