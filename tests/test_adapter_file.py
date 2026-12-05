"""文件投递适配器：正常路径 + 五类失败路径（缺列 / 编码不可判定 / 表头错位 / 脏行 / 超长字段）。"""

from __future__ import annotations

import csv
from pathlib import Path

import pytest
from openpyxl import Workbook, load_workbook

from med_insurance_audit.adapters.file_drop import (
    detect_encoding,
    read_charge_lines,
    read_settlement_list,
)
from med_insurance_audit.errors import IngestError

SAMPLES = Path(__file__).parent / "samples"


def test_normal_settlement():
    listings, issues = read_settlement_list(SAMPLES / "结算清单-示例月.xlsx")
    assert len(listings) >= 2
    first = listings[0]
    assert first.list_no == "<EXAMPLE-LIST-2026-03-001>"
    assert first.source_row > 0
    assert first.stay_days == 10
    # 合并单元格回填：第二个诊断序号沿用同一清单号
    assert any(item.list_no == "<EXAMPLE-LIST-2026-03-001>" and item.diag_seq == "2" for item in listings)


def test_normal_charge_gb18030_rare_chars():
    path = SAMPLES / "费用明细-示例月.csv"
    assert detect_encoding(path) in ("gb18030", "utf-8", "utf-8-sig")
    charges, issues = read_charge_lines(path)
    joined = "".join(c.fee_category_name or "" for c in charges)
    assert "𠮷" in joined and "鿫" in joined  # 生僻字不丢
    assert any(c.charge_date is not None and c.charge_date.isoformat() == "2026-03-15" for c in charges)
    # 脏行进取数问题清单，不静默丢弃
    assert any("清单号" in issue.reason or "金额" in issue.reason for issue in issues)


def test_missing_column(tmp_path):
    """缺列：报错写明缺哪几列与文件路径。"""
    wb = Workbook()
    ws = wb.active
    # 表头探测字段齐（清单号/入院日期/出院日期/金额合计），但缺必需列「诊断序号」
    ws.append(["标题行"])
    ws.append(["清单号", "入院日期", "出院日期", "金额合计"])
    ws.append(["<EX-L-1>", "2026-03-01", "2026-03-10", "100.00"])
    path = tmp_path / "结算清单-缺列.xlsx"
    wb.save(path)
    with pytest.raises(IngestError) as exc:
        read_settlement_list(path)
    text = str(exc.value)
    assert "缺" in text and "诊断序号" in text
    assert path.name in text


def test_header_misalign(tmp_path):
    """表头错位：报错写明实际列数与疑似表头行号。"""
    wb = Workbook()
    ws = wb.active
    ws.append(["说明行"])  # 无任何可识别表头
    ws.append(["另一行"])
    path = tmp_path / "结算清单-错位.xlsx"
    wb.save(path)
    with pytest.raises(IngestError) as exc:
        read_settlement_list(path)
    text = str(exc.value)
    assert "表头" in text and "行" in text


def test_encoding_undetermined(tmp_path):
    """编码不可判定：三种编码都失败的二进制字节。"""
    path = tmp_path / "费用明细-乱码.csv"
    path.write_bytes(b"\xff\xfe\x80\x81\x82\x83\x00\xfe\xff")
    with pytest.raises(IngestError, match="编码无法判定|utf-8") as exc:
        detect_encoding(path)
    assert path.name in str(exc.value)


def test_dirty_rows_not_silent(tmp_path):
    """脏行与空值：单列问题清单，不中断整批。"""
    header = ["清单号", "收费序号", "费用类别码", "费用类别名称", "金额", "费用发生日期", "执行科室码"]
    rows = [
        header,
        ["<EX-L-1>", "1", "0101", "床位费", "100.00", "2026-03-02", "<EX-D>"],
        ["", "2", "0101", "诊察费", "50.00", "2026-03-02", "<EX-D>"],  # 清单号空
    ]
    path = tmp_path / "费用明细-脏行.csv"
    with path.open("w", encoding="utf-8", newline="") as fh:
        csv.writer(fh).writerows(rows)
    charges, issues = read_charge_lines(path)
    assert len(charges) == 1
    assert issues and "清单号" in issues[0].reason


def test_overlong_field_truncated_with_warning(tmp_path):
    """超长字段：截断并告警，原始长度与截断位置写入问题清单。"""
    header = ["清单号", "收费序号", "费用类别码", "费用类别名称", "金额", "费用发生日期", "执行科室码"]
    long_name = "化" * 600
    rows = [header, ["<EX-L-1>", "1", "0301", long_name, "100.00", "2026-03-02", "<EX-D>"]]
    path = tmp_path / "费用明细-超长.csv"
    with path.open("w", encoding="utf-8", newline="") as fh:
        csv.writer(fh).writerows(rows)
    charges, issues = read_charge_lines(path)
    assert len(charges) == 1
    assert len(charges[0].fee_category_name) == 512
    assert any("超长" in issue.reason and "600" in issue.detail for issue in issues)
