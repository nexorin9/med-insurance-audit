#!/usr/bin/env python3
"""合成结算数据集生成器（id48）。

院内真实结算数据不可得。先尝试拉公开 Synthea 合成病历样例 CSV；网络不可达、
端点拒绝或超时则自动降级到本地确定性合成，并在 stderr 打印降级原因。
两路都产出同构的结算清单 xlsx + 费用明细 csv + 目录限定字典 csv，
只落 tests/stress/ 与基准输入目录，不进金标准。

用法：
  python scripts/gen_synthetic_settlement.py --source synthetic --period 2026-03 \
      --scale 3200 --seed 20260301 --out tests/stress/synthetic
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import os
import random
import sys
import time
import zipfile
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Callable

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from openpyxl import Workbook  # noqa: E402

SYNTHEA_URL = (
    "https://raw.githubusercontent.com/synthetichealth/synthea/master/"
    "src/test/resources/csv_exporter_test/export_csv/hospitals.csv"
)
FEE_CATEGORIES = (
    ("0101", "床位费"),
    ("0201", "诊察费"),
    ("0301", "化验费"),
    ("0401", "检查费"),
    ("0501", "治疗费"),
    ("0601", "手术费"),
    ("0701", "卫生材料费"),
    ("1501", "西药费"),
)
RARE_NAMES = ("𠮷", "鿫", "𬀩")


class SyntheaUnavailable(RuntimeError):
    """公开样例拉取失败，触发本地降级。"""


def fetch_synthea(
    *,
    timeout: float = 3.0,
    retries: int = 1,
    sleep: Callable[[float], None] = time.sleep,
) -> bytes:
    """拉公开合成样例；带超时与一次重试，失败即抛 SyntheaUnavailable。"""
    import httpx

    last_error: Exception | None = None
    for attempt in range(retries + 1):
        try:
            response = httpx.get(SYNTHEA_URL, timeout=timeout)
            response.raise_for_status()
            if not response.content:
                raise SyntheaUnavailable("公开样例返回空内容")
            return response.content
        except Exception as exc:  # noqa: BLE001 - 任何网络异常都降级
            last_error = exc
            if attempt < retries:
                sleep(0.2)
    raise SyntheaUnavailable(f"{type(last_error).__name__}: {last_error}")


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _normalize_xlsx_timestamps(path: Path) -> None:
    """把 xlsx 内部 zip 时间戳固定，保证同种子产物 sha256 一致。"""
    fixed = (1980, 1, 1, 0, 0, 0)
    payload = path.read_bytes()
    tmp = path.with_suffix(".xlsx.tmp")
    import io

    buffer = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(payload), "r") as source:
        with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED) as target:
            for info in source.infolist():
                new_info = zipfile.ZipInfo(info.filename, date_time=fixed)
                new_info.compress_type = zipfile.ZIP_DEFLATED
                new_info.external_attr = info.external_attr
                target.writestr(new_info, source.read(info.filename))
    tmp.write_bytes(buffer.getvalue())
    tmp.replace(path)


def _money(value: float) -> str:
    return f"{value:.2f}"


def _add_days(day: date, offset: int) -> str:
    return (day + timedelta(days=offset)).isoformat()


def _write_settlement(
    path: Path,
    period: str,
    visits: list[dict],
    *,
    rng: random.Random,
) -> None:
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "结算清单"
    fixed_stamp = datetime(2000, 1, 1, 0, 0, 0)
    workbook.properties.created = fixed_stamp
    workbook.properties.modified = fixed_stamp

    sheet.append(["医疗保障基金结算清单"])
    sheet.append(["结算月份", None, period, "统筹区", None, "<SYNTHETIC-REGION>"])
    sheet.append([
        "身份信息", None, None, "住院信息", None, None, None,
        "医疗收费信息", None, None, None, None, None, None,
        None, None, None, None, None, None, None, "费用分类",
    ])
    header = [
        "清单号", "诊断序号", "住院号", "入院日期", "出院日期", "实际住院天数",
        "离院方式", "床位费", "诊察费", "检查费", "化验费", "治疗费", "手术费",
        "护理费", "卫生材料费", "西药费", "中药饮片费", "中成药费",
        "一般诊疗费", "挂号费", "其他费", "金额合计", "甲类金额", "乙类金额",
        "自费金额", "其他金额",
    ]
    sheet.append(header)

    start_row = sheet.max_row + 1
    for visit in visits:
        amounts = {name: 0.0 for _code, name in FEE_CATEGORIES}
        for code, name in FEE_CATEGORIES:
            amounts[name] = round(rng.uniform(10, 800), 2)
        total = round(sum(amounts.values()), 2)
        for seq in (1, 2):
            sheet.append([
                visit["list_no"] if seq == 1 else None,
                str(seq),
                visit["visit_no"],
                visit["admit"],
                visit["discharge"],
                visit["days"],
                rng.choice(("1", "2", "3")),
                amounts["床位费"], amounts["诊察费"], amounts["检查费"],
                amounts["化验费"], amounts["治疗费"], amounts["手术费"], 0,
                amounts["卫生材料费"], amounts["西药费"], 0, 0, 0, 0, 0,
                total, round(total * 0.6, 2), round(total * 0.3, 2),
                round(total * 0.1, 2), 0,
            ])
        # 合并清单号，模拟平台导出的跨诊断序号合并单元格
        sheet.merge_cells(start_row=start_row, start_column=1, end_row=start_row + 1, end_column=1)
        start_row += 2

    path.parent.mkdir(parents=True, exist_ok=True)
    workbook.save(path)
    _normalize_xlsx_timestamps(path)


def _write_charges(path: Path, period: str, rows: list[list[str]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="gb18030", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow([
            "清单号", "收费序号", "费用类别码", "费用类别名称", "金额",
            "费用发生日期", "执行科室码",
        ])
        writer.writerows(rows)


def _write_catalog(path: Path, period: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["项目码", "限定备注", "目录版本", "有效期"])
        writer.writerow(["0101", "无限定", "2026Q1", "2026-01-01至2026-12-31"])
        writer.writerow(["0301", "限二级及以上医疗机构", "2026Q1", "2026-01-01至2026-12-31"])
        writer.writerow(["0701", "限二线", "2026Q1", "2026-01-01至2026-12-31"])
        writer.writerow(["1501", "限定频次 3次/月", "2026Q1", "2026-01-01至2026-12-31"])


def generate(
    *,
    period: str,
    scale: int,
    seed: int,
    out: Path,
    source: str,
    upstream_digest: str = "",
) -> dict[str, object]:
    """生成一套同构输入；scale 是费用明细目标行数。"""
    rng = random.Random(f"{seed}|{source}|{upstream_digest}")
    target = Path(out) / period
    target.mkdir(parents=True, exist_ok=True)

    charges_per_visit = 8
    visits_count = max(1, (scale + charges_per_visit - 1) // charges_per_visit)
    base_day = date(int(period[:4]), int(period[5:7]), 1)
    visits: list[dict] = []
    charge_rows: list[list[str]] = []
    dirty = {"missing_list_no": 0, "empty_amount": 0, "overlong": 0, "out_of_stay": 0, "duplicate": 0}

    for visit_idx in range(visits_count):
        admit_offset = visit_idx % 20
        stay_days = 5 + (visit_idx % 12)
        visit = {
            "list_no": f"<SYN-LIST-{period}-{visit_idx + 1:05d}>",
            "visit_no": f"<SYN-VISIT-{visit_idx + 1:05d}>",
            "admit": _add_days(base_day, admit_offset),
            "discharge": _add_days(base_day, admit_offset + stay_days),
            "days": stay_days,
        }
        visits.append(visit)

        for seq in range(1, charges_per_visit + 1):
            code, name = FEE_CATEGORIES[(visit_idx + seq) % len(FEE_CATEGORIES)]
            if seq % 7 == 0:
                name = f"{name}含{rng.choice(RARE_NAMES)}成分"
            row = [
                visit["list_no"], str(seq), code, name,
                _money(rng.uniform(0, 1200)),
                _add_days(base_day, admit_offset + rng.randint(0, stay_days)),
                f"<SYN-DEPT-{rng.randint(1, 12):02d}>",
            ]
            marker = (visit_idx * charges_per_visit + seq) % 97
            if marker == 0:
                row[0] = ""
                dirty["missing_list_no"] += 1
            elif marker == 1:
                row[4] = ""
                dirty["empty_amount"] += 1
            elif marker == 2:
                row[3] = name * 40
                dirty["overlong"] += 1
            elif marker == 3:
                row[5] = _add_days(base_day, admit_offset + stay_days + 9)
                dirty["out_of_stay"] += 1
            elif marker == 4:
                row[4] = "0.00"  # 边界值
            charge_rows.append(row)
            if marker == 5:
                charge_rows.append(list(row))
                dirty["duplicate"] += 1

    settlement_path = target / f"结算清单-{period}.xlsx"
    charge_path = target / f"费用明细-{period}.csv"
    catalog_path = target / f"目录限定字典-{period}.csv"
    _write_settlement(settlement_path, period, visits, rng=rng)
    _write_charges(charge_path, period, charge_rows)
    _write_catalog(catalog_path, period)

    return {
        "source": source,
        "period": period,
        "seed": seed,
        "scale": scale,
        "visits": len(visits),
        "charge_rows": len(charge_rows),
        "dirty": dirty,
        "files": {
            "结算清单": str(settlement_path),
            "费用明细": str(charge_path),
            "目录限定字典": str(catalog_path),
        },
        "sha256": {
            name: _sha256(Path(path)) for name, path in {
                "结算清单": settlement_path,
                "费用明细": charge_path,
                "目录限定字典": catalog_path,
            }.items()
        },
    }


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="合成结算数据集生成器")
    parser.add_argument("--source", choices=("synthea", "synthetic"), default="synthetic")
    parser.add_argument("--period", default="2026-03")
    parser.add_argument("--scale", type=int, default=3200)
    parser.add_argument("--seed", type=int, default=20260301)
    parser.add_argument("--out", default="tests/stress/synthetic")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    upstream_digest = ""
    source = args.source
    if args.source == "synthea":
        try:
            payload = fetch_synthea()
            upstream_digest = hashlib.sha256(payload).hexdigest()[:16]
        except Exception as exc:  # noqa: BLE001 - 断网降级不中断
            print(
                f"[降级] 公开 Synthea 样例拉取失败（{exc}）；改用本地确定性合成。",
                file=sys.stderr,
            )
            source = "synthetic"
    summary = generate(
        period=args.period, scale=args.scale, seed=args.seed,
        out=Path(args.out), source=source, upstream_digest=upstream_digest,
    )
    import json

    manifest = Path(args.out) / args.period / "manifest.json"
    manifest.write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(f"来源 {source} · 费用行 {summary['charge_rows']} · 种子 {args.seed}")
    print(f"产物目录 {Path(args.out) / args.period}")
    print(f"清单清单 sha256 {summary['sha256']['结算清单'][:16]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
