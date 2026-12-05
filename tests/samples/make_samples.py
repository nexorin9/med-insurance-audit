"""生成 tests/samples/ 下的真实形态样例。

样例刻意带院内导出常见的毛病，用来守住取数层与判定层的边界：

* 结算清单 xlsx —— 标题行 + 多表头分区行 + 字段名行三层表头，数据区有合并单元格
  （清单号跨两个诊断序号合并），以及金额类字段的两位小数；
* 费用明细 csv —— GB18030 编码，含 GBK 无法表示的生僻字（𠮷 / 鿫），
  另有金额为空的脏行与清单号为空的脏行；
* 目录限定字典 csv —— 带目录版本与有效期的外置字典。

清单号、住院号、执行科室码全部使用占位值，不含任何真实患者标识。

用法（在项目子目录下）::

    python tests/samples/make_samples.py
"""

from __future__ import annotations

import csv
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

HERE = Path(__file__).resolve().parent

FEE_CATEGORIES = [
    "床位费",
    "诊察费",
    "检查费",
    "化验费",
    "治疗费",
    "手术费",
    "护理费",
    "卫生材料费",
    "西药费",
    "中药饮片费",
    "中成药费",
    "一般诊疗费",
    "挂号费",
    "其他费",
]

LIST_NO_1 = "<EXAMPLE-LIST-2026-03-001>"
LIST_NO_2 = "<EXAMPLE-LIST-2026-03-002>"

# 身份信息 3 列 + 住院信息 4 列 + 14 类费用 + 合计 1 列 + 分类 4 列 = 26 列（A..Z）
FIELD_COLUMNS = (
    ["清单号", "诊断序号", "住院号"]
    + ["入院日期", "出院日期", "实际住院天数", "离院方式"]
    + FEE_CATEGORIES
    + ["金额合计", "甲类金额", "乙类金额", "自费金额", "其他金额"]
)

HEADER_ROW = 4  # 字段名所在行（第 1 行标题、第 2 行结算信息、第 3 行分区表头）
FIRST_DATA_ROW = 5


def _fee_row(values: dict[str, float]) -> list[float]:
    return [values.get(name, 0.0) for name in FEE_CATEGORIES]


def build_settlement_list(path: Path) -> None:
    """写出多表头 + 合并单元格的结算清单 xlsx。"""
    wb = Workbook()
    ws = wb.active
    ws.title = "结算清单"

    # 第 1 行：标题（合并 A1:Z1）
    ws.cell(row=1, column=1, value="医疗保障基金结算清单")
    ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=len(FIELD_COLUMNS))
    ws.cell(row=1, column=1).font = Font(bold=True, size=14)
    ws.cell(row=1, column=1).alignment = Alignment(horizontal="center")

    # 第 2 行：结算信息（合并 A2:C2 与 D2:F2）
    ws.cell(row=2, column=1, value="结算月份")
    ws.merge_cells(start_row=2, start_column=1, end_row=2, end_column=2)
    ws.cell(row=2, column=3, value="2026-03")
    ws.cell(row=2, column=4, value="统筹区")
    ws.merge_cells(start_row=2, start_column=4, end_row=2, end_column=5)
    ws.cell(row=2, column=6, value="<EXAMPLE-REGION>")

    # 第 3 行：分区表头（多表头）
    groups = [
        (1, 3, "身份信息"),
        (4, 7, "住院信息"),
        (8, 21, "医疗收费信息"),
        (22, 26, "费用分类"),
    ]
    for start_col, end_col, label in groups:
        ws.cell(row=3, column=start_col, value=label)
        if end_col > start_col:
            ws.merge_cells(start_row=3, start_column=start_col, end_row=3, end_column=end_col)
        cell = ws.cell(row=3, column=start_col)
        cell.font = Font(bold=True)
        cell.alignment = Alignment(horizontal="center")
        cell.fill = PatternFill("solid", fgColor="EEEEEE")

    # 第 4 行：字段名
    for idx, name in enumerate(FIELD_COLUMNS, start=1):
        cell = ws.cell(row=HEADER_ROW, column=idx, value=name)
        cell.font = Font(bold=True)
        cell.fill = PatternFill("solid", fgColor="F7F7F7")

    fees_1 = {
        "床位费": 300.00,
        "诊察费": 120.00,
        "检查费": 450.00,
        "化验费": 560.00,
        "治疗费": 900.00,
        "护理费": 180.00,
        "卫生材料费": 1200.00,
        "西药费": 860.50,
        "中成药费": 45.80,
    }
    fees_2 = {
        "床位费": 330.00,
        "诊察费": 80.00,
        "检查费": 320.00,
        "化验费": 260.00,
        "治疗费": 540.00,
        "护理费": 220.00,
        "卫生材料费": 600.00,
        "西药费": 740.00,
    }

    # 第 5 行：清单 1 的第一个诊断序号（清单号写在这里）
    row = FIRST_DATA_ROW
    values = [
        LIST_NO_1,
        "1",
        "<EXAMPLE-VISIT-0001>",
        "2026-03-01",
        "2026-03-10",
        10,
        "1",
    ]
    values += _fee_row(fees_1)
    values += [4616.30, 3000.00, 1300.00, 200.00, 116.30]
    for col, value in enumerate(values, start=1):
        ws.cell(row=row, column=col, value=value)

    # 第 6 行：清单 1 的第二个诊断序号，清单号沿用合并单元格
    row = FIRST_DATA_ROW + 1
    values = ["", "2", "<EXAMPLE-VISIT-0001>", "2026-03-01", "2026-03-10", 10, "1"]
    values += _fee_row({})
    values += [0.00, 0.00, 0.00, 0.00, 0.00]
    for col, value in enumerate(values, start=1):
        ws.cell(row=row, column=col, value=value)
    # 清单号跨两个诊断序号合并 —— 读表时必须按左上角值回填
    ws.merge_cells(
        start_row=FIRST_DATA_ROW,
        start_column=1,
        end_row=FIRST_DATA_ROW + 1,
        end_column=1,
    )

    # 第 7 行：清单 2
    row = FIRST_DATA_ROW + 2
    values = [
        LIST_NO_2,
        "1",
        "<EXAMPLE-VISIT-0002>",
        "2026-02-20",
        "2026-03-02",
        11,
        "1",
    ]
    values += _fee_row(fees_2)
    values += [3090.00, 2000.00, 900.00, 100.00, 90.00]
    for col, value in enumerate(values, start=1):
        ws.cell(row=row, column=col, value=value)

    widths = {1: 30, 2: 10, 3: 22}
    for col in range(1, len(FIELD_COLUMNS) + 1):
        ws.column_dimensions[get_column_letter(col)].width = widths.get(col, 12)

    wb.save(path)


CHARGE_ROWS = [
    # 清单号, 收费序号, 费用类别码, 费用类别名称, 金额, 费用发生日期, 执行科室码
    (LIST_NO_1, "1", "0101", "床位费", "300.00", "2026-03-02", "<EXAMPLE-DEPT-01>"),
    (LIST_NO_1, "2", "0301", "化验费（常规生化全套）", "560.00", "2026-03-15", "<EXAMPLE-DEPT-02>"),
    (LIST_NO_1, "3", "0701", "髋关节置换术（𠮷）", "12000.00", "2026-03-05", "<EXAMPLE-DEPT-03>"),
    (LIST_NO_1, "4", "1501", "中成药（藿香正气口服液，鿫）", "45.80", "2026-03-06", "<EXAMPLE-DEPT-04>"),
    (LIST_NO_2, "1", "0101", "床位费", "330.00", "2026-03-01", "<EXAMPLE-DEPT-01>"),
    (LIST_NO_2, "2", "0201", "诊察费", "80.00", "2026-03-02", "<EXAMPLE-DEPT-05>"),
    # 脏行：金额为空
    (LIST_NO_2, "3", "0401", "检查费（心脏彩超）", "", "2026-03-02", "<EXAMPLE-DEPT-06>"),
    # 脏行：清单号为空
    ("", "4", "0401", "检查费（动态心电图）", "120.00", "2026-03-02", "<EXAMPLE-DEPT-06>"),
]


def build_charge_detail(path: Path) -> None:
    """写出 GB18030 编码的费用明细 csv（含生僻字与两条脏行）。"""
    header = [
        "清单号",
        "收费序号",
        "费用类别码",
        "费用类别名称",
        "金额",
        "费用发生日期",
        "执行科室码",
    ]
    with path.open("w", encoding="gb18030", newline="") as fh:
        writer = csv.writer(fh)
        writer.writerow(header)
        for row in CHARGE_ROWS:
            writer.writerow(list(row))


def build_catalog(path: Path) -> None:
    """写出目录限定字典 csv（带目录版本与有效期）。"""
    header = ["项目或药品码", "限定备注", "目录版本", "有效期"]
    rows = [
        ("<EXAMPLE-CODE-A>", "限二级及以上医疗机构", "2026Q1", "2026-12-31"),
        ("<EXAMPLE-CODE-B>", "限儿童", "2026Q1", "2026-12-31"),
        ("<EXAMPLE-CODE-C>", "限二线治疗用药", "2026Q1", "2026-12-31"),
        ("<EXAMPLE-CODE-D>", "限女性", "2026Q1", "2026-12-31"),
    ]
    with path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.writer(fh)
        writer.writerow(header)
        for row in rows:
            writer.writerow(list(row))


def main() -> None:
    build_settlement_list(HERE / "结算清单-示例月.xlsx")
    build_charge_detail(HERE / "费用明细-示例月.csv")
    build_catalog(HERE / "目录限定字典.csv")
    print("样例已生成：")
    for name in ("结算清单-示例月.xlsx", "费用明细-示例月.csv", "目录限定字典.csv"):
        print(f"  {HERE / name}")


if __name__ == "__main__":
    main()
