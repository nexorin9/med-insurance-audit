"""本地 SQLite 状态存储（id43）。

状态库落在院内 out/<period>/state.sqlite3，不随导出包带走。
每次迁移都记时间、操作者与前后状态；幂等快照按 package_key 只增不改。
"""

from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

from ..errors import AuditError
from .machine import State, assert_transition


class StateStoreError(AuditError):
    """状态库读写失败。"""

    exit_code = 3


@dataclass(frozen=True)
class TransitionRecord:
    conclusion_id: str
    from_state: str
    to_state: str
    actor: str
    at: str


@dataclass(frozen=True)
class SnapshotRecord:
    package_key: str
    period: str
    state: str
    review_fingerprint: str
    package_path: str
    created_at: str


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class StateStore:
    """结论状态与迁移流水；一个结算月一个库。"""

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(str(self.path))
        self._conn.row_factory = sqlite3.Row
        self._create_tables()

    def _create_tables(self) -> None:
        with self._conn:
            self._conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS conclusions (
                    id TEXT PRIMARY KEY,
                    period TEXT NOT NULL,
                    state TEXT NOT NULL,
                    package_key TEXT NOT NULL DEFAULT '',
                    updated_at TEXT NOT NULL,
                    metadata TEXT NOT NULL DEFAULT '{}'
                );
                CREATE TABLE IF NOT EXISTS transitions (
                    seq INTEGER PRIMARY KEY AUTOINCREMENT,
                    conclusion_id TEXT NOT NULL,
                    from_state TEXT NOT NULL,
                    to_state TEXT NOT NULL,
                    actor TEXT NOT NULL,
                    at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS snapshots (
                    package_key TEXT PRIMARY KEY,
                    period TEXT NOT NULL,
                    state TEXT NOT NULL,
                    review_fingerprint TEXT NOT NULL,
                    package_path TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS review_decisions (
                    conclusion_id TEXT PRIMARY KEY,
                    decision TEXT NOT NULL,
                    reviewer TEXT NOT NULL,
                    reviewed_at TEXT NOT NULL,
                    reason TEXT NOT NULL DEFAULT '',
                    review_fingerprint TEXT NOT NULL DEFAULT ''
                );
                CREATE INDEX IF NOT EXISTS idx_conclusions_period
                    ON conclusions(period, state);
                CREATE INDEX IF NOT EXISTS idx_transitions_id
                    ON transitions(conclusion_id, seq);
                """
            )

    def close(self) -> None:
        self._conn.close()

    def __enter__(self) -> "StateStore":
        return self

    def __exit__(self, *args: Any) -> None:
        self.close()

    # ------------------------------------------------------------------
    # 结论登记与迁移
    # ------------------------------------------------------------------
    def register(
        self,
        conclusion_id: str,
        period: str,
        *,
        state: State | str = State.PENDING,
        package_key: str = "",
        metadata: dict[str, Any] | None = None,
    ) -> None:
        """登记一条结论，已存在则保持原状态（幂等）。"""
        target = State(state).value
        with self._conn:
            self._conn.execute(
                "INSERT OR IGNORE INTO conclusions"
                "(id, period, state, package_key, updated_at, metadata) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (
                    conclusion_id, period, target, package_key, utc_now(),
                    json.dumps(metadata or {}, ensure_ascii=False, sort_keys=True),
                ),
            )

    def register_many(
        self,
        conclusion_ids: Iterable[str],
        period: str,
        *,
        package_key: str = "",
    ) -> int:
        """批量登记，返回本次新增条数。"""
        added = 0
        for conclusion_id in conclusion_ids:
            before = self.state_of(conclusion_id)
            self.register(conclusion_id, period, package_key=package_key)
            if before is None:
                added += 1
        return added

    def state_of(self, conclusion_id: str) -> State | None:
        row = self._conn.execute(
            "SELECT state FROM conclusions WHERE id = ?", (conclusion_id,)
        ).fetchone()
        return State(row["state"]) if row else None

    def transition(
        self,
        conclusion_id: str,
        target: State | str,
        *,
        actor: str,
        at: str | None = None,
    ) -> State:
        """迁移一条结论；非法跃迁拒绝并落错，合法迁移记流水。"""
        current = self.state_of(conclusion_id)
        if current is None:
            raise StateStoreError(
                f"结论 {conclusion_id} 未登记，不能迁移到 {target}；先跑 run 生成结论。"
            )
        wanted = assert_transition(current, target)
        stamp = at or utc_now()
        with self._conn:
            self._conn.execute(
                "UPDATE conclusions SET state = ?, updated_at = ? WHERE id = ?",
                (wanted.value, stamp, conclusion_id),
            )
            self._conn.execute(
                "INSERT INTO transitions(conclusion_id, from_state, to_state, actor, at) "
                "VALUES (?, ?, ?, ?, ?)",
                (conclusion_id, current.value, wanted.value, actor, stamp),
            )
        return wanted

    def history(self, conclusion_id: str) -> tuple[TransitionRecord, ...]:
        rows = self._conn.execute(
            "SELECT conclusion_id, from_state, to_state, actor, at "
            "FROM transitions WHERE conclusion_id = ? ORDER BY seq",
            (conclusion_id,),
        ).fetchall()
        return tuple(
            TransitionRecord(
                row["conclusion_id"], row["from_state"], row["to_state"],
                row["actor"], row["at"],
            )
            for row in rows
        )

    def list_period(self, period: str) -> list[str]:
        rows = self._conn.execute(
            "SELECT id FROM conclusions WHERE period = ? ORDER BY id", (period,)
        ).fetchall()
        return [row["id"] for row in rows]

    def count_state(self, period: str, state: State | str) -> int:
        row = self._conn.execute(
            "SELECT COUNT(*) AS n FROM conclusions WHERE period = ? AND state = ?",
            (period, State(state).value),
        ).fetchone()
        return int(row["n"])

    def ids_in_state(self, period: str, state: State | str) -> list[str]:
        rows = self._conn.execute(
            "SELECT id FROM conclusions WHERE period = ? AND state = ? ORDER BY id",
            (period, State(state).value),
        ).fetchall()
        return [row["id"] for row in rows]

    # ------------------------------------------------------------------
    # 复核决定与幂等快照
    # ------------------------------------------------------------------
    def record_review(
        self,
        conclusion_id: str,
        *,
        decision: str,
        reviewer: str,
        reviewed_at: str,
        reason: str = "",
        review_fingerprint: str = "",
    ) -> None:
        with self._conn:
            self._conn.execute(
                "INSERT INTO review_decisions"
                "(conclusion_id, decision, reviewer, reviewed_at, reason, review_fingerprint) "
                "VALUES (?, ?, ?, ?, ?, ?) "
                "ON CONFLICT(conclusion_id) DO UPDATE SET "
                "decision=excluded.decision, reviewer=excluded.reviewer, "
                "reviewed_at=excluded.reviewed_at, reason=excluded.reason, "
                "review_fingerprint=excluded.review_fingerprint",
                (
                    conclusion_id, decision, reviewer, reviewed_at, reason,
                    review_fingerprint,
                ),
            )

    def review_of(self, conclusion_id: str) -> dict[str, str] | None:
        row = self._conn.execute(
            "SELECT decision, reviewer, reviewed_at, reason, review_fingerprint "
            "FROM review_decisions WHERE conclusion_id = ?",
            (conclusion_id,),
        ).fetchone()
        return dict(row) if row else None

    def confirmed(self, period: str) -> list[dict[str, str]]:
        rows = self._conn.execute(
            "SELECT c.id, c.state, d.reviewer, d.reviewed_at, d.reason "
            "FROM conclusions c JOIN review_decisions d ON d.conclusion_id = c.id "
            "WHERE c.period = ? AND c.state = ? AND d.decision = ? ORDER BY c.id",
            (period, State.CONFIRMED.value, "确认"),
        ).fetchall()
        return [dict(row) for row in rows]

    def rejected(self, period: str) -> list[dict[str, str]]:
        rows = self._conn.execute(
            "SELECT c.id, c.state, d.reviewer, d.reviewed_at, d.reason "
            "FROM conclusions c JOIN review_decisions d ON d.conclusion_id = c.id "
            "WHERE c.period = ? AND d.decision = ? ORDER BY c.id",
            (period, "驳回"),
        ).fetchall()
        return [dict(row) for row in rows]

    def save_snapshot(
        self,
        package_key: str,
        period: str,
        *,
        path: str | Path,
        state: State | str = State.PENDING,
        review_fingerprint: str = "no-review",
    ) -> None:
        """同键只写一次：既有快照不被覆盖。"""
        with self._conn:
            self._conn.execute(
                "INSERT OR IGNORE INTO snapshots"
                "(package_key, period, state, review_fingerprint, package_path, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (
                    package_key, period, State(state).value, review_fingerprint,
                    str(path), utc_now(),
                ),
            )

    def snapshot(self, package_key: str) -> SnapshotRecord | None:
        row = self._conn.execute(
            "SELECT package_key, period, state, review_fingerprint, package_path, created_at "
            "FROM snapshots WHERE package_key = ?",
            (package_key,),
        ).fetchone()
        return SnapshotRecord(**dict(row)) if row else None
