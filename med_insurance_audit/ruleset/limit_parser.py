"""目录限定备注解析：把 catalog.csv 的限定备注解析成结构化限定条件。

支持五类：限二线 / 限二级及以上 / 限儿童 / 限性别 / 限定频次。
解析不了抛 UnparseableLimit（调用方据此处「不可判定」，不猜）。
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Optional


@dataclass(frozen=True)
class UnparseableLimit(Exception):
    note: str

    def __str__(self) -> str:
        return f"限定备注无法解析：{self.note}"


@dataclass(frozen=True)
class LimitCondition:
    kind: str  # second_line / hospital_level / pediatric / gender / frequency
    value: str
    raw_note: str


def parse_limit(note: str) -> LimitCondition:
    """解析单条限定备注；无法解析即抛 UnparseableLimit。"""
    text = (note or "").strip()
    if not text or "按统筹区另行规定" in text or "解析不出" in text:
        raise UnparseableLimit(text or "<空>")

    if "限二线" in text:
        return LimitCondition("second_line", "二线及以上", text)
    if "限二级及以上" in text or "限二级" in text:
        return LimitCondition("hospital_level", "二级及以上", text)
    if "限儿童" in text or "限新生儿" in text:
        value = "新生儿" if "限新生儿" in text else "儿童"
        return LimitCondition("pediatric", value, text)
    if "限女性" in text or "限男性" in text:
        return LimitCondition("gender", "女" if "限女性" in text else "男", text)
    if "限适应症" in text:
        match = re.search(r"限适应症[:：]\s*([^,，;；]+)", text)
        return LimitCondition("indication", match.group(1).strip() if match else "", text)
    if "限定频次" in text or "限频次" in text:
        match = re.search(r"(\d+)\s*次", text)
        if not match:
            raise UnparseableLimit(text)
        return LimitCondition("frequency", match.group(1), text)

    raise UnparseableLimit(text)
