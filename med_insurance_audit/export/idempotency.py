"""交付面 · 结论包只增不改 + 幂等键（id38）。

幂等键 = 结算月 + 规则集指纹 + 复核表指纹。命中同键目录 → 不覆盖，
打印「已存在，不覆盖」并以退出码 0 正常结束（合法幂等行为）。
复核表变更 → 指纹变化 → 走新目录不覆盖旧包。

复用语义：github_ref/PySyft/.../export_release_artifact.py 的
「已存在则不覆盖，写入即冻结」。
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from pathlib import Path
from typing import Any


def fingerprint_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def review_fingerprint(review_csv: Path | None) -> str:
    """复核表指纹：不存在或空表返回固定值（未复核态）。"""
    if review_csv is None or not review_csv.is_file():
        return "no-review"
    return fingerprint_bytes(review_csv.read_bytes())


def package_id(period: str, ruleset_fingerprint: str, review_fp: str = "no-review") -> str:
    """幂等键：结算月 + 规则集指纹 + 复核表指纹。"""
    raw = f"{period}|{ruleset_fingerprint}|{review_fp}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


@dataclass(frozen=True)
class PackageState:
    exists: bool
    directory: Path
    package_key: str

    def sha256_of(self, filename: str) -> str:
        path = self.directory / filename
        return fingerprint_bytes(path.read_bytes()) if path.is_file() else ""


def plan_package(
    out_root: Path,
    period: str,
    ruleset_fingerprint: str,
    review_csv: Path | None = None,
) -> PackageState:
    """计算幂等键与目标目录；同键目录已存在即标记 exists=True（不覆盖）。"""
    rfp = review_fingerprint(review_csv)
    key = package_id(period, ruleset_fingerprint, rfp)
    directory = out_root / period / f"结论包-{key}"
    return PackageState(directory.exists(), directory, key)
