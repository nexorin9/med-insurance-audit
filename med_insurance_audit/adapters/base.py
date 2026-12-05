"""取数适配器协议（三形态统一入口、统一产出、统一失败语义）。

文件投递 / HIS Oracle 只读视图 / 医保平台 GET 三种形态都实现 Adapter 协议，
产出同一套内部结构（SettlementList / ChargeLine），失败都抛 AdapterError
（带形态、来源、行号、错误分类），供上层统一报错与 doctor 自检使用。
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Protocol, Sequence

from ..errors import IngestError
from ..models import ChargeLine, IngestIssue, SettlementList


class ErrorCategory(str, Enum):
    """取数失败分类 —— 上层按此给可执行报错与退出码。"""

    MISSING_COLUMN = "字段缺失"
    ENCODING_UNDETERMINED = "编码不可判定"
    HEADER_MISALIGN = "表头错位"
    DIRTY_ROW = "脏行"
    OVERLONG_FIELD = "超长字段"
    CREDENTIAL_MISSING = "凭据缺失"
    CONNECTION_FAILED = "连接失败"
    PERMISSION_DENIED = "权限不足"
    ENDPOINT_ERROR = "端点错误"
    TIMEOUT = "超时"
    PARTIAL_SUCCESS = "部分成功"
    VIEW_NOT_FOUND = "视图不存在"
    SCHEMA_MISMATCH = "字段改名"
    CHARSET_ERROR = "字符集异常"
    DEPENDENCY_MISSING = "依赖缺失"


class AdapterError(IngestError):
    """统一取数异常：带形态、来源、分类、可选行号。

    继承 IngestError（退出码 2），上层 cli 无需区分具体形态即可统一报错。
    """

    def __init__(
        self,
        message: str,
        *,
        source_kind: str,
        location: str,
        category: ErrorCategory,
        row: int = 0,
    ) -> None:
        super().__init__(message)
        self.source_kind = source_kind  # file_drop / db_view / platform_api
        self.location = location  # 文件路径 / DSN / 端点 URL
        self.category = category
        self.row = row

    def __str__(self) -> str:
        where = f" 第 {self.row} 行" if self.row else ""
        return (
            f"[{self.source_kind}] {self.category.value}：{self.location}{where} "
            f"—— {super().__str__()}"
        )


@dataclass(frozen=True)
class AdapterResult:
    """统一产出：内部结构与取数问题清单分离，问题行不静默丢弃。"""

    settlements: tuple[SettlementList, ...] = ()
    charges: tuple[ChargeLine, ...] = ()
    issues: tuple[IngestIssue, ...] = ()
    partial: bool = False
    partial_pages: tuple[int, ...] = ()
    warnings: tuple[str, ...] = ()

    @property
    def is_empty(self) -> bool:
        return not self.settlements and not self.charges


class Adapter(Protocol):
    """三种取数形态共用的协议。"""

    kind: str

    def load(self, period: str, ctx: dict) -> AdapterResult:
        """按结算月取数，返回统一内部结构。失败抛 AdapterError。"""
        ...


def build_error(
    kind: str,
    location: str,
    category: ErrorCategory,
    message: str,
    *,
    row: int = 0,
) -> AdapterError:
    """构造一个带完整上下文的 AdapterError。"""
    return AdapterError(
        message,
        source_kind=kind,
        location=location,
        category=category,
        row=row,
    )


def to_result(
    settlements: Sequence[SettlementList],
    charges: Sequence[ChargeLine],
    issues: Sequence[IngestIssue] = (),
    **kwargs,
) -> AdapterResult:
    return AdapterResult(
        settlements=tuple(settlements),
        charges=tuple(charges),
        issues=tuple(issues),
        **kwargs,
    )
