"""取数适配层 · 文件投递形态。

院内拿到的第一手材料通常不是接口，而是医保平台导出的 xlsx 与 HIS 导出的
csv：多表头、合并单元格、GB18030 生僻字、空值脏行都真实存在。本模块把
这些形态读成统一内部结构，并保留每行的原始行号。
"""

from __future__ import annotations

import csv
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any, Iterable, Optional

from openpyxl import load_workbook

from ..errors import IngestError
from ..models import (
    FEE_CATEGORIES,
    ChargeLine,
    Diagnosis,
    IngestIssue,
    SettlementList,
)

SETTLEMENT_KEYWORDS = ("结算清单", "settlement", "list")
CHARGE_KEYWORDS = ("费用明细", "收费明细", "charge", "detail")
CATALOG_KEYWORDS = ("目录", "字典", "catalog")

# 表头探测：这几个字段名同时出现的行即视为字段名行
HEADER_PROBE = ("清单号", "诊断序号", "入院日期", "出院日期", "金额合计")

ENCODINGS = ("utf-8", "utf-8-sig", "gb18030")

MAX_FIELD_LENGTH = 512  # 单字段超长阈值：截断并告警，原始长度与位置写入问题清单


@dataclass
class Inbox:
    """投递目录里识别到的输入文件。"""

    settlement_path: Optional[Path] = None
    charge_path: Optional[Path] = None
    catalog_path: Optional[Path] = None
    extra_paths: tuple[Path, ...] = ()


def _matches(name: str, keywords: Iterable[str]) -> bool:
    lowered = name.lower()
    return any(keyword.lower() in lowered for keyword in keywords)


def discover_inbox(inbox_dir: Path) -> Inbox:
    """按文件名关键词识别投递目录里的三类输入。"""
    if not inbox_dir.is_dir():
        raise IngestError(
            f"投递目录不存在或不是目录：{inbox_dir}。"
            "请确认 --inbox / $MED_AUDIT_INBOX 指向实际投递位置。"
        )
    inbox = Inbox()
    extra: list[Path] = []
    for path in sorted(inbox_dir.iterdir()):
        if not path.is_file() or path.name.startswith("."):
            continue
        if path.suffix.lower() in (".xlsx", ".xlsm") and _matches(path.name, SETTLEMENT_KEYWORDS):
            inbox.settlement_path = inbox.settlement_path or path
        elif path.suffix.lower() == ".csv" and _matches(path.name, CHARGE_KEYWORDS):
            inbox.charge_path = inbox.charge_path or path
        elif path.suffix.lower() == ".csv" and _matches(path.name, CATALOG_KEYWORDS):
            inbox.catalog_path = inbox.catalog_path or path
        else:
            extra.append(path)
    inbox.extra_paths = tuple(extra)
    return inbox


def _normalize_header(text: Any) -> str:
    """表头归一：去空白、全角转半角，便于同一字段多种写法都能命中。"""
    if text is None:
        return ""
    value = str(text).strip()
    value = value.replace("　", "")
    value = "".join(
        chr(ord(ch) - 0xFEE0) if 0xFF01 <= ord(ch) <= 0xFF5E else ch for ch in value
    )
    return value.replace(" ", "")


def _parse_date(value: Any) -> Optional[date]:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    text = str(value).strip()
    if not text:
        return None
    text = text.replace("/", "-").replace(".", "-")
    parts = text.split("-")
    try:
        if len(parts) >= 3:
            return date(int(parts[0]), int(parts[1]), int(parts[2]))
    except ValueError:
        return None
    return None


def _parse_amount(value: Any) -> Optional[Decimal]:
    if value is None:
        return None
    if isinstance(value, Decimal):
        return value.quantize(Decimal("0.01"))
    text = str(value).strip().replace(",", "")
    if not text or text in {"-", "--"}:
        return None
    try:
        return Decimal(text).quantize(Decimal("0.01"))
    except InvalidOperation:
        return None


def _parse_int(value: Any) -> Optional[int]:
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    try:
        return int(float(text))
    except ValueError:
        return None


def _read_grid(path: Path) -> tuple[list[list[Any]], dict[tuple[int, int], Any]]:
    """读 xlsx 为二维网格，并展开合并单元格的左上角值。"""
    try:
        workbook = load_workbook(path, data_only=True)
    except Exception as exc:  # noqa: BLE001 - 现场文件损坏要可执行报错
        raise IngestError(f"结算清单打不开：{path}（{exc}）") from exc
    sheet = workbook.active
    grid = [[cell.value for cell in row] for row in sheet.iter_rows()]
    merged: dict[tuple[int, int], Any] = {}
    for region in sheet.merged_cells.ranges:
        top_left = sheet.cell(row=region.min_row, column=region.min_col).value
        for row_idx in range(region.min_row, region.max_row + 1):
            for col_idx in range(region.min_col, region.max_col + 1):
                merged[(row_idx, col_idx)] = top_left
    return grid, merged


def _cell_value(
    grid: list[list[Any]],
    merged: dict[tuple[int, int], Any],
    row_idx: int,
    col_idx: int,
) -> Any:
    """取单元格值；为空则回落到合并区域左上角值。"""
    row = grid[row_idx] if row_idx < len(grid) else []
    value = row[col_idx] if col_idx < len(row) else None
    if value is None:
        return merged.get((row_idx + 1, col_idx + 1))
    return value


def _locate_header(grid: list[list[Any]]) -> int:
    """找字段名行：命中关键词最多的那一行。"""
    best_row = -1
    best_score = 0
    for idx, row in enumerate(grid):
        names = {_normalize_header(value) for value in row if value is not None}
        score = len(names & set(HEADER_PROBE))
        if score > best_score:
            best_row, best_score = idx, score
    if best_score < 3:
        raise IngestError(
            "结算清单表头无法定位：未找到含「清单号 / 入院日期 / 出院日期」等字段名的表头行，"
            "请确认导出文件是否为结算清单原始格式。"
        )
    return best_row


def read_settlement_list(path: Path) -> tuple[list[SettlementList], list[IngestIssue]]:
    """读结算清单 xlsx，返回清单集合与问题行。"""
    grid, merged = _read_grid(path)
    header_row = _locate_header(grid)
    header = [_normalize_header(value) for value in grid[header_row]]

    def column_of(*names: str) -> Optional[int]:
        for name in names:
            if name in header:
                return header.index(name)
        return None

    col_list_no = column_of("清单号", "清单编号")
    col_diag_seq = column_of("诊断序号")
    col_visit_no = column_of("住院号", "就诊号")
    col_primary_name = column_of("主要诊断名称", "主要诊断")
    col_primary_code = column_of("主要诊断代码", "主要诊断编码")
    col_admit = column_of("入院日期", "入院时间")
    col_discharge = column_of("出院日期", "出院时间")
    col_stay_days = column_of("实际住院天数", "住院天数")
    col_discharge_type = column_of("离院方式")
    col_total = column_of("金额合计", "合计金额")
    col_class_a = column_of("甲类金额", "甲类")
    col_class_b = column_of("乙类金额", "乙类")
    col_self_pay = column_of("自费金额", "自费")
    col_other = column_of("其他金额", "其他")

    missing = [
        label
        for label, col in (
            ("清单号", col_list_no),
            ("诊断序号", col_diag_seq),
            ("入院日期", col_admit),
            ("出院日期", col_discharge),
        )
        if col is None
    ]
    if missing:
        raise IngestError(
            f"结算清单缺少必需列：{'、'.join(missing)}（文件 {path}，"
            f"字段名行在第 {header_row + 1} 行）。请与医保平台确认导出口径。"
        )

    fee_cols = {
        name: column_of(name) for name in FEE_CATEGORIES
    }

    lists: list[SettlementList] = []
    issues: list[IngestIssue] = []

    for row_idx in range(header_row + 1, len(grid)):
        def value_at(col: Optional[int]) -> Any:
            if col is None:
                return None
            return _cell_value(grid, merged, row_idx, col)

        list_no_raw = value_at(col_list_no)
        diag_seq_raw = value_at(col_diag_seq)
        if list_no_raw is None and diag_seq_raw is None:
            continue  # 空行
        list_no = str(list_no_raw).strip() if list_no_raw is not None else ""
        diag_seq = str(diag_seq_raw).strip() if diag_seq_raw is not None else ""
        if not list_no:
            issues.append(
                IngestIssue(
                    source_file=path.name,
                    source_row=row_idx + 1,
                    reason="清单号为空",
                    detail="该行无法与费用明细绑定，已跳过判定",
                )
            )
            continue

        primary_name = value_at(col_primary_name)
        primary_code = value_at(col_primary_code)
        diagnoses = (
            Diagnosis(
                seq_no=diag_seq,
                is_primary=True,
                name=str(primary_name).strip() if primary_name else None,
                code=str(primary_code).strip() if primary_code else None,
                source_row=row_idx + 1,
            ),
        )

        fee_amounts: dict[str, Decimal] = {}
        for name, col in fee_cols.items():
            if col is None:
                continue
            amount = _parse_amount(value_at(col))
            if amount is not None:
                fee_amounts[name] = amount

        visit_no = value_at(col_visit_no)
        lists.append(
            SettlementList(
                list_no=list_no,
                diag_seq=diag_seq,
                visit_no=str(visit_no).strip() if visit_no else None,
                diagnoses=diagnoses,
                admit_date=_parse_date(value_at(col_admit)),
                discharge_date=_parse_date(value_at(col_discharge)),
                stay_days=_parse_int(value_at(col_stay_days)),
                discharge_type=(
                    str(value_at(col_discharge_type)).strip()
                    if value_at(col_discharge_type) is not None
                    else None
                ),
                fee_amounts=fee_amounts,
                total_amount=_parse_amount(value_at(col_total)),
                class_a_amount=_parse_amount(value_at(col_class_a)),
                class_b_amount=_parse_amount(value_at(col_class_b)),
                self_pay_amount=_parse_amount(value_at(col_self_pay)),
                other_amount=_parse_amount(value_at(col_other)),
                source_row=row_idx + 1,
                source_file=path.name,
            )
        )
    return lists, issues


def detect_encoding(path: Path) -> str:
    """按 utf-8 → utf-8-sig → gb18030 顺序探测编码。"""
    raw = path.read_bytes()
    for encoding in ENCODINGS:
        try:
            raw.decode(encoding)
        except UnicodeDecodeError:
            continue
        return encoding
    raise IngestError(
        f"文件编码无法判定：{path}。已尝试 {'、'.join(ENCODINGS)}，"
        "请让信息科按 UTF-8 或 GB18030 重新导出。"
    )


def read_charge_lines(path: Path) -> tuple[list[ChargeLine], list[IngestIssue]]:
    """读医疗费用明细 csv，返回费用行与问题行。"""
    encoding = detect_encoding(path)
    try:
        handle = path.open("r", encoding=encoding, newline="")
    except OSError as exc:
        raise IngestError(f"费用明细打不开：{path}（{exc}）") from exc

    lines: list[ChargeLine] = []
    issues: list[IngestIssue] = []
    with handle:
        reader = csv.reader(handle)
        try:
            header = next(reader)
        except StopIteration:
            raise IngestError(f"费用明细为空文件：{path}") from None
        names = [_normalize_header(value) for value in header]
        idx = {name: pos for pos, name in enumerate(names)}

        def col_of(*candidates: str) -> Optional[int]:
            for candidate in candidates:
                if candidate in idx:
                    return idx[candidate]
            return None

        col_list_no = col_of("清单号", "清单编号")
        col_seq = col_of("收费序号", "序号")
        col_code = col_of("费用类别码", "费用类别代码", "费用码")
        col_name = col_of("费用类别名称", "费用类别")
        col_amount = col_of("金额", "费用金额")
        col_date = col_of("费用发生日期", "费用日期", "发生日期")
        col_dept = col_of("执行科室码", "科室码")

        missing = [
            label
            for label, position in (
                ("清单号", col_list_no),
                ("收费序号", col_seq),
                ("费用发生日期", col_date),
            )
            if position is None
        ]
        if missing:
            raise IngestError(
                f"费用明细缺少必需列：{'、'.join(missing)}（文件 {path}，表头："
                f"{'、'.join(header)}）。请与 HIS 确认导出口径。"
            )

        for row in reader:
            physical_line = reader.line_num
            if not row or all(not value.strip() for value in row):
                continue

            def value_at(position: Optional[int], *, label: str = "") -> str:
                if position is None or position >= len(row):
                    return ""
                raw = row[position].strip()
                if len(raw) > MAX_FIELD_LENGTH:
                    issues.append(
                        IngestIssue(
                            source_file=path.name,
                            source_row=physical_line,
                            reason="超长字段已截断",
                            detail=(
                                f"字段「{label or position}」原始长度 {len(raw)} "
                                f"> 阈值 {MAX_FIELD_LENGTH}，自第 {MAX_FIELD_LENGTH + 1} 字符截断"
                            ),
                        )
                    )
                    return raw[:MAX_FIELD_LENGTH]
                return raw

            list_no = value_at(col_list_no, label="清单号")
            charge_seq = value_at(col_seq)
            if not list_no or not charge_seq:
                issues.append(
                    IngestIssue(
                        source_file=path.name,
                        source_row=physical_line,
                        reason="清单号或收费序号为空",
                        detail="该行无法定位到具体费用，已跳过判定",
                    )
                )
                continue

            raw_date = value_at(col_date)
            charge_date = _parse_date(raw_date)
            if raw_date and charge_date is None:
                issues.append(
                    IngestIssue(
                        source_file=path.name,
                        source_row=physical_line,
                        reason="费用发生日期无法解析",
                        detail=f"原始值：{raw_date}",
                    )
                )

            amount_text = value_at(col_amount)
            amount = _parse_amount(amount_text) if amount_text else None
            if amount_text and amount is None:
                issues.append(
                    IngestIssue(
                        source_file=path.name,
                        source_row=physical_line,
                        reason="金额无法解析",
                        detail=f"原始值：{amount_text}",
                    )
                )

            fee_code = value_at(col_code)
            fee_name = value_at(col_name)
            dept_code = value_at(col_dept)
            lines.append(
                ChargeLine(
                    list_no=list_no,
                    charge_seq=charge_seq,
                    fee_category_code=fee_code or None,
                    fee_category_name=fee_name or None,
                    amount=amount,
                    charge_date=charge_date,
                    dept_code=dept_code or None,
                    source_row=physical_line,
                    source_file=path.name,
                )
            )
    return lines, issues
