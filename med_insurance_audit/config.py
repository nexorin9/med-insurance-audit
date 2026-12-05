"""运行配置：环境变量 + 命令行覆盖。

凭据与路径一律从环境变量读，缺失即 fail fast（可执行报错 + 退出码 1），
不打 traceback —— 医保办审核员与信息科看到的是「该配什么」，不是堆栈。
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from .errors import ConfigError

ENV_INBOX = "MED_AUDIT_INBOX"
ENV_RULESET = "MED_AUDIT_RULESET_DIR"
ENV_OUT = "MED_AUDIT_OUT_DIR"
ENV_PERIOD = "MED_AUDIT_PERIOD"


@dataclass(frozen=True)
class Settings:
    """一次批处理运行所需的全部输入。"""

    period: str
    inbox_dir: Path
    ruleset_dir: Path
    out_dir: Path

    @classmethod
    def from_env(cls) -> "Settings":
        """从环境变量装配配置；缺必填项即报错退出。"""
        missing = [
            name
            for name in (ENV_INBOX, ENV_RULESET, ENV_PERIOD)
            if not os.environ.get(name)
        ]
        if missing:
            raise ConfigError(
                "缺少环境变量：" + "、".join(missing) + "。"
                f"可用 --period / --inbox / --ruleset 命令行参数直接指定；"
                f"示例：export {ENV_INBOX}=/data/inbox {ENV_RULESET}=rulesets/nhsa-2026Q3 {ENV_PERIOD}=2026-03"
            )
        return cls(
            period=os.environ[ENV_PERIOD],
            inbox_dir=Path(os.environ[ENV_INBOX]),
            ruleset_dir=Path(os.environ[ENV_RULESET]),
            out_dir=Path(os.environ.get(ENV_OUT, "out")),
        )

    @classmethod
    def build(
        cls,
        *,
        period: str | None = None,
        inbox: str | Path | None = None,
        ruleset: str | Path | None = None,
        out: str | Path | None = None,
    ) -> "Settings":
        """命令行参数优先，缺项回落到环境变量，再缺即报错退出。"""
        env_period = os.environ.get(ENV_PERIOD)
        env_inbox = os.environ.get(ENV_INBOX)
        env_ruleset = os.environ.get(ENV_RULESET)

        period = period or env_period
        inbox = inbox or env_inbox
        ruleset = ruleset or env_ruleset
        out = out or os.environ.get(ENV_OUT, "out")

        missing = []
        if not period:
            missing.append("--period（或 $%s）" % ENV_PERIOD)
        if not inbox:
            missing.append("--inbox（或 $%s）" % ENV_INBOX)
        if not ruleset:
            missing.append("--ruleset（或 $%s）" % ENV_RULESET)
        if missing:
            raise ConfigError(
                "缺少运行参数：" + "、".join(missing) + "。"
                "示例：python -m med_insurance_audit run "
                "--period 2026-03 --inbox tests/samples/ --ruleset rulesets/nhsa-2026Q3/"
            )
        return cls(
            period=period,
            inbox_dir=Path(inbox),
            ruleset_dir=Path(ruleset),
            out_dir=Path(out),
        )
