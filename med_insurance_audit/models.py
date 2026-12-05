"""内部数据结构：三种取数形态（文件投递 / HIS 只读视图 / 医保平台）共用的同一套。

每条记录都带 ``source_row`` 与 ``source_file``，保证任何一条结论都能点回
原始文件的原始行 —— 审核员复核时不必再翻原始表。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from typing import Optional

# 结算清单的 14 类费用（依据 domain/dictionaries/医保结算清单字段规范.md §1）
FEE_CATEGORIES: tuple[str, ...] = (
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
)


@dataclass(frozen=True)
class Diagnosis:
    """一条诊断记录。"""

    seq_no: Optional[str]
    is_primary: bool
    name: Optional[str]
    code: Optional[str]
    source_row: int

    @property
    def key(self) -> str:
        return f"{self.seq_no or ''}|{self.code or ''}"


@dataclass(frozen=True)
class Procedure:
    """一条手术及操作记录。"""

    seq_no: Optional[str]
    is_primary: bool
    name: Optional[str]
    code: Optional[str]
    op_date: Optional[date]
    source_row: int


@dataclass(frozen=True)
class SettlementList:
    """一条结算清单（清单号 + 诊断序号 为业务主键）。"""

    list_no: str
    diag_seq: str
    visit_no: Optional[str]
    diagnoses: tuple[Diagnosis, ...] = ()
    procedures: tuple[Procedure, ...] = ()
    admit_date: Optional[date] = None
    discharge_date: Optional[date] = None
    stay_days: Optional[int] = None
    discharge_type: Optional[str] = None
    fee_amounts: dict[str, Decimal] = field(default_factory=dict)
    total_amount: Optional[Decimal] = None
    class_a_amount: Optional[Decimal] = None
    class_b_amount: Optional[Decimal] = None
    self_pay_amount: Optional[Decimal] = None
    other_amount: Optional[Decimal] = None
    # 语义层 / 字典层上下文（id6 补全：三形态内部结构逐字段相等）
    patient_age: Optional[int] = None
    patient_gender: Optional[str] = None
    hospital_level: Optional[str] = None
    homepage_primary_diagnosis: Optional[str] = None
    receiving_org_name: Optional[str] = None
    receiving_org_code: Optional[str] = None
    stay_events: tuple[dict, ...] = ()
    source_row: int = 0
    source_file: str = ""

    @property
    def primary_diagnosis(self) -> Optional[Diagnosis]:
        for diagnosis in self.diagnoses:
            if diagnosis.is_primary:
                return diagnosis
        return None


@dataclass(frozen=True)
class ChargeLine:
    """一条医疗费用明细（清单号 + 收费序号 + 费用类别码 为业务主键）。"""

    list_no: str
    charge_seq: str
    fee_category_code: Optional[str] = None
    fee_category_name: Optional[str] = None
    amount: Optional[Decimal] = None
    charge_date: Optional[date] = None
    dept_code: Optional[str] = None
    source_row: int = 0
    source_file: str = ""

    @property
    def charge_key(self) -> str:
        return f"{self.list_no}|{self.charge_seq}|{self.fee_category_code or ''}"


@dataclass(frozen=True)
class IngestIssue:
    """取数过程中发现的问题行：不静默丢弃，也不中断整批。"""

    source_file: str
    source_row: int
    reason: str
    detail: str
