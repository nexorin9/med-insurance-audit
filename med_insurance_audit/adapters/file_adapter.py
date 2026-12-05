"""文件投递适配器：把 file_drop 的读取函数包成统一 Adapter 协议。

真实形态（xlsx 多表头、合并单元格、GB18030 生僻字、脏行）的解析在
file_drop.py；本文件只负责按结算月定位投递目录并产出统一 AdapterResult。
"""

from __future__ import annotations

from pathlib import Path

from ..errors import IngestError
from .base import AdapterResult, build_error, ErrorCategory, to_result
from .file_drop import (
    discover_inbox,
    read_charge_lines,
    read_settlement_list,
)


class FileDropAdapter:
    """文件投递形态适配器。"""

    kind = "file_drop"

    def load(self, period: str, ctx: dict) -> AdapterResult:
        inbox_dir = Path(ctx.get("inbox") or ctx.get("inbox_dir") or ".")
        inbox = discover_inbox(inbox_dir)
        if inbox.settlement_path is None:
            raise IngestError(
                f"投递目录 {inbox_dir} 里没有找到结算清单文件"
                "（文件名需含「结算清单」且为 .xlsx）。"
            )
        if inbox.charge_path is None:
            raise IngestError(
                f"投递目录 {inbox_dir} 里没有找到医疗费用明细文件"
                "（文件名需含「费用明细」且为 .csv）。"
            )
        settlements, list_issues = read_settlement_list(inbox.settlement_path)
        charges, charge_issues = read_charge_lines(inbox.charge_path)
        return to_result(settlements, charges, list(list_issues) + list(charge_issues))
