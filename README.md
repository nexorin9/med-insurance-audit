# 医保结算清单受控审核系统

> 把某结算月的结算清单与医疗费用明细放进投递目录，跑一条命令，得到一份逐条带政策条款原文、可点回原始行号、按「明确违规 / 可疑 / 不可判定」分级的结论导出包；原始清单与患者标识留在院内，只按授权放行结论字段。

医保办审核员在医保局下发智能审核规则后，需要在 3–5 个工作日内对整个结算月的费用做一次全量回溯初筛，再把结论交给人工复核。本系统承担初筛这一段：把政策条款编译成可执行的判定算子，批量跑完费用明细，产出的每一条结论都写清「按哪一条判的」「凭哪一行数据判的」，审核员在离线复核表上逐条勾选后才进入对外交付。

## 适用场景 / 目标岗位

| 岗位 | 什么时候用 | 得到什么 |
|------|------------|----------|
| 医保办审核员 | 医保局下发新规则后，对某结算月做全量回溯初筛 | 一份逐条带政策条款原文、可点回原始行号的分级结论，加一张可离线勾选的复核表 |
| 医保办政策岗 | 规则集季度更新，要确认条款与判定算子的对应是否齐全 | 规则集版本与指纹，以及「哪一版规则判出了哪些条」的对应关系 |
| 编码员 / 临床科室 | 拿到结论后核对自家病例 | 只有被授权的字段；原始清单明细与患者标识不可见 |
| 信息科 | 规则集升级、接口变更、上报失败补报 | 环境自检结果与幂等补报，同一结算月重复跑不覆盖既有结论包 |

## 能力要点

- **一条命令跑完一个结算月**：投递目录放材料，命令跑完直接产出可核对的结论明细，不用逐条翻目录字典。
- **每条结论都带政策条款原文**：结论里写明依据文件、条款号与原文摘录，审核员不用再翻政策文件核对。
- **点回原始行号**：每条结论都记着它来自费用明细的第几行，复核时可直接翻原表比对。
- **三级定级不混用**：政策类规则直接判「明确违规」；语义类最多判「可疑」并标需人工复核；缺字段或口径冲突判「不可判定」，绝不写成「合规」。
- **脏数据不静默丢弃**：金额为空、清单号缺失、日期无法解析的行单独列成取数问题清单，逐行给出文件名与行号。
- **原始材料不出院**：结算清单与费用明细只落院内目录，导出包只放授权放行的结论字段。

## 快速开始

### 依赖

- Python ≥ 3.10
- 依赖：typer、rich、openpyxl、httpx、pyyaml（测试另需 pytest）
- 无需数据库、无需端口、无需外网（除出站上报外）

### 安装

```bash
cd med-insurance-audit

# 方式一：虚拟环境（推荐）
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

# 方式二：已装依赖时可直接跑
pip install -r requirements.txt
```

### 配置

所有路径与凭据都从环境变量读，命令行参数优先。缺项会打可执行报错并以退出码 1 退出，不会打堆栈。

| 配置项 | 默认值 | 说明 |
|--------|--------|------|
| `MED_AUDIT_PERIOD` | 无（必填） | 结算月，如 `2026-03`；也可用 `--period` 指定 |
| `MED_AUDIT_INBOX` | 无（必填） | 投递目录，结算清单与费用明细放这里；也可用 `--inbox` |
| `MED_AUDIT_RULESET_DIR` | 无（必填） | 规则集目录，内含 `ruleset.yaml`；也可用 `--ruleset` |
| `MED_AUDIT_OUT_DIR` | `out` | 导出根目录；也可用 `--out` |
| `HIS_DB_DSN` / `HIS_DB_USER` / `HIS_DB_PASSWORD` | 无 | HIS 只读视图取数凭据（本轮为接入 HIS 取数形态时必填） |
| `NHSA_PLATFORM_BASE_URL` / `NHSA_PLATFORM_TOKEN` | 无 | 医保平台接口地址与令牌（本轮出站上报时必填） |
| `MODEL_BASE_URL` / `MODEL_API_KEY` / `MODEL_NAME` | 无 | 语义层模型端点（本轮为规则判定层落地后接入） |

```bash
export MED_AUDIT_PERIOD=2026-03
export MED_AUDIT_INBOX=/data/inbox/2026-03
export MED_AUDIT_RULESET_DIR=rulesets/nhsa-2026Q3
```

### 构建与验证

```bash
# 跑测试
python3 -m pytest tests/ -q

# 用随仓库的样例跑一遍竖切，确认能出带条款锚点的结论
python3 -m med_insurance_audit run \
  --period 示例月 \
  --inbox tests/samples/ \
  --ruleset rulesets/nhsa-2026Q3/

# 检查产物：至少 1 行、条款锚点非空、原始行号可回指
python3 -c "
import csv
rows=list(csv.DictReader(open('out/示例月/verdicts.csv',encoding='utf-8-sig')))
assert rows, '没有结论'
print('结论条数', len(rows), '| 首条条款锚点', rows[0]['条款锚点'], '| 原始行号', rows[0]['原始行号'])
"
```

### 主命令速查

```bash
# 跑一个结算月：取数 → 判定 → 落盘结论明细
python -m med_insurance_audit run --period 2026-03 --inbox /data/inbox/2026-03 --ruleset rulesets/nhsa-2026Q3/

# 看命令帮助
python -m med_insurance_audit --help
python -m med_insurance_audit run --help
```

## 命令 / API / 配置说明

### 关键配置项

| 配置项 | 默认值 | 说明 |
|--------|--------|------|
| `MED_AUDIT_PERIOD` | 无 | 结算月标识，决定导出目录名 `out/<结算月>/` |
| `MED_AUDIT_INBOX` | 无 | 投递目录。目录内按文件名识别输入：含「结算清单」的 `.xlsx`、含「费用明细」的 `.csv`、含「目录」或「字典」的 `.csv` |
| `MED_AUDIT_RULESET_DIR` | 无 | 规则集目录，内含 `ruleset.yaml`（条款原文 → 判定算子 → 所需字段 → 结论等级） |
| `MED_AUDIT_OUT_DIR` | `out` | 导出根目录 |
| `MODEL_BASE_URL` | 无 | OpenAI-compatible 模型网关地址；语义类规则需要 |
| `MODEL_API_KEY` | 无 | 模型网关凭据 |
| `MODEL_NAME` | 无 | 模型名称 |
| `MODEL_TIMEOUT` | `30` | 模型调用超时秒数 |
| `MODEL_MAX_RETRIES` | `2` | 模型网关重试次数 |
| `NHSA_PLATFORM_BASE_URL` | 无 | 医保平台地址；出站上报与入站 GET 共用 |
| `NHSA_PLATFORM_TOKEN` | 无 | 医保平台 Bearer 令牌 |
| `NHSA_MAX_RETRIES` | `3` | 出站上报重试次数，不含首次调用 |
| `NHSA_RETRY_BASE_DELAY` | `1.0` | 出站退避起始秒数 |
| `NHSA_RETRY_MAX_DELAY` | `8.0` | 出站退避上限秒数 |
| `HIS_DB_DSN` / `HIS_DB_USER` / `HIS_DB_PASSWORD` | 无 | HIS Oracle 只读视图凭据，仅在选用视图取数形态时需要 |
| `MED_AUDIT_DOCTOR_MODEL_PROBE` | 未设置 | 设为 `1` 时 doctor 执行模型探测 |
| `MED_AUDIT_DOCTOR_NETWORK` | 未设置 | 设为 `1` 时 doctor 执行出站连通性探测 |
| `MED_AUDIT_*` 与命令行参数 | 命令行优先 | 命令行参数覆盖同名环境变量；凭据只从环境变量读 |

### CLI 子命令 / 接口端点

| 命令或路径 | 用途 | 关键参数 |
|------------|------|----------|
| `python -m med_insurance_audit run` | 跑一个结算月：取数、逐条判定、出待复核包 | `--period` 结算月；`--inbox` 投递目录；`--ruleset` 规则集目录；`--out` 导出根目录 |
| `python -m med_insurance_audit review` | 读回复核表，勾选写 confirmed，驳回剔除并留原因 | `--period`；`--out`；`--review-csv` 可选；`--pack-dir` 可选 |
| `python -m med_insurance_audit report` | 按 confirmed 重新出包，未确认条目不进对外文件 | `--period`；`--ruleset`；`--out`；`--review-csv` 可选；`--pack-dir` 可选 |
| `python -m med_insurance_audit report-to-platform` | 带幂等键上报医保平台，失败标 unreported 可补报 | `--period`；`--ruleset`；`--out`；`--pack-dir` 可选 |
| `python -m med_insurance_audit doctor` | 自检凭据、依赖、取数形态、规则集指纹、模型与出站连通性 | `--ruleset` 可选；`--out` |
| `python -m med_insurance_audit ruleset-check` | 自检规则可编译、版本已 bump、字典版本已登记、依据锚点非空 | `--ruleset` 可选 |
| `POST {NHSA_PLATFORM_BASE_URL}/api/v1/medical-insurance/audit-reports` | 出站上报结论摘要，真实 httpx POST | Bearer `$NHSA_PLATFORM_TOKEN`；`Idempotency-Key: {结算月}:{规则集指纹}` |
| `GET {NHSA_PLATFORM_BASE_URL}/api/v1/medical-insurance/settlement-lists?period=` | 从医保平台拉取结算清单，支持分页 | Bearer `$NHSA_PLATFORM_TOKEN`；未知字段告警 |
| `SELECT LIST_NO, CHARGE_SEQ, … FROM v_his_charge_detail WHERE PERIOD = :period` | HIS Oracle 只读视图取数，参数化查询 | `$HIS_DB_DSN` / `$HIS_DB_USER` / `$HIS_DB_PASSWORD` |

统一退出码：`0` 正常，`1` 配置或凭据缺失，`2` 取数失败，`3` 判定或校验失败，`4` 上报失败。

### 错误与降级

| 场景 | 表现 | 处理方式 |
|------|------|----------|
| 缺运行参数（结算月 / 投递目录 / 规则集） | 打印缺哪一项并给出完整命令示例 | 退出码 1，不产出任何文件 |
| 投递目录不存在或不是目录 | 报错写明目录路径 | 退出码 2 |
| 投递目录里找不到结算清单或费用明细 | 报错写明缺哪类文件、文件名须含什么关键词 | 退出码 2 |
| 结算清单表头无法定位 | 报错说明没找到含「清单号 / 入院日期 / 出院日期」的表头行 | 退出码 2 |
| 结算清单缺必需列 | 报错写明缺哪几列、文件路径与字段名行在第几行 | 退出码 2 |
| 费用明细列缺失 | 报错写明缺哪几列与实际表头 | 退出码 2 |
| 文件编码无法判定 | 报错写明已尝试的编码（UTF-8 / UTF-8-SIG / GB18030）与文件路径 | 退出码 2 |
| 关键字段为空的脏行 | 单列进取数问题清单，标注文件名与行号 | 不中断整批；该行不参与判定 |
| 规则集缺必填字段 / 结论等级非法 / 规则 id 重复 | 报错写明规则 id 与 ruleset.yaml 行号 | 退出码 3，不产出结论包 |
| 规则引用了未注册的判定算子 | 报错写明算子名与已注册算子清单 | 退出码 3 |
| 结论缺少依据锚点 | 该结论不进产物 | 拦截并计入 `未判定项.csv`，不允许出现「判了但说不出依据」 |
| 复核表缺列或审核结论取值非法 | 报错指出列名与行号 | 退出码 3，不写 confirmed 记录 |
| 复核表驳回未写原因 | 报错指出行号与「驳回原因」列 | 退出码 3，驳回必须留原因 |
| 没有 confirmed 记录就上报或出对外包 | 报错提示先跑 review | 退出码 3，状态不推进 |
| 医保平台返回 401 / 403 | 判鉴权失败，不重试 | 退出码 4，回执标 unreported，修令牌后幂等补报 |
| 医保平台返回 500 / 502 / 503 / 429 或传输错误 | 指数退避重试，上限由环境变量配置 | 超次回执标 unreported，落 `pending_report.json`，可按同一幂等键补报 |
| 模型不可达 | 只保留确定性层结论 | 报告页显著标注未覆盖规则数，上报体 `上报状态` 置 `partial` |

### 对接现有系统

| 对端 | 方向 | 形态 | 凭据位 |
|------|------|------|--------|
| 医保平台结算清单导出 | 入站读 | 文件投递目录（`.xlsx` 多表头 + 合并单元格，`.csv` GB18030） | 无（本地目录） |
| HIS 只读视图 | 入站读 | Oracle 只读视图 + 参数化 SQL，字段改名与权限不足分别报错 | `$HIS_DB_DSN` / `$HIS_DB_USER` / `$HIS_DB_PASSWORD` |
| 医保平台 | 入站读 | HTTP GET + 分页，401 / 403 不重试 | `$NHSA_PLATFORM_BASE_URL` / `$NHSA_PLATFORM_TOKEN` |
| 医保平台审核回执接口 | 出站写 | HTTP POST + `Idempotency-Key` 头，失败退避重试并幂等补报 | `$NHSA_PLATFORM_BASE_URL` / `$NHSA_PLATFORM_TOKEN` |

凭据一律从环境变量读取，仓库内不出现任何密钥；院内材料只落院内目录，导出包是唯一可带走的产物。

## 典型场景

### 场景 1：医保办审核员做结算月全量初筛

医保局 7 月下发新版智能审核规则，审核员要对 6 月结算数据做一次全量回溯。

1. 把医保平台导出的结算清单 xlsx 与 HIS 导出的费用明细 csv 放进投递目录 `inbox/2026-06/`。
2. 跑一条命令，指定该结算月与规则集版本。
3. 得到 `out/2026-06/结论包-<幂等键>/`：七类产物齐全，结论明细逐条带条款锚点、原始行号与证据字段。

```bash
python -m med_insurance_audit run \
  --period 2026-06 \
  --inbox inbox/2026-06 \
  --ruleset rulesets/nhsa-2026Q3

# 看命中了哪几条规则、各多少条
python3 - <<'PY'
import csv, glob
path = sorted(glob.glob('out/2026-06/结论包-*/结论明细.csv'))[-1]
rows = list(csv.DictReader(open(path, encoding='utf-8-sig')))
from collections import Counter
print(Counter((row['规则id'], row['结论等级']) for row in rows))
PY
```

### 场景 2：审核员在复核表上逐条勾选

初筛结论有几条拿不准，审核员需要点开原表核对后再决定留不留。

1. 打开结论明细，用「原始行号」列直接翻到费用明细对应行核对。
2. 在复核表上逐条填「通过 / 驳回 + 驳回原因」。
3. 驳回条目从对外文件剔除并保留原因，供复核说明。

```bash
# 复核表列：结论id / 结论等级 / 依据摘要 / 审核结论 / 驳回原因 / 审核人 / 审核日期
# 审核结论取「勾选」「确认」「通过」表示留用，取「驳回」「剔除」表示剔除
python -m med_insurance_audit review --period 2026-06 --out out

# 只导出已确认条目；驳回条目保留原因并标注已剔除
python -m med_insurance_audit report --period 2026-06 \
  --ruleset rulesets/nhsa-2026Q3 --out out
```

### 场景 3：信息科核对环境与接口连通性

规则集刚升级，出站上报接口地址也换了，信息科先自检再让审核员跑。

```bash
export NHSA_PLATFORM_BASE_URL=https://platform.example.gov.cn
export NHSA_PLATFORM_TOKEN=<平台令牌>

# 环境自检：缺凭据退出码 1 并打印变量名；网络探测按需开启
MED_AUDIT_DOCTOR_NETWORK=1 python -m med_insurance_audit doctor \
  --ruleset rulesets/nhsa-2026Q3

# 规则集自检：条款到算子的对应是否齐全、版本是否已升、字典版本是否已登记
python -m med_insurance_audit ruleset-check --ruleset rulesets/nhsa-2026Q3

# 上报：失败按同一幂等键补报
python -m med_insurance_audit report-to-platform --period 2026-06 \
  --ruleset rulesets/nhsa-2026Q3 --out out
```

## 输出样例

### 结论明细 CSV

`out/<结算月>/verdicts.csv`（UTF-8 BOM，Excel 双击直接打开不乱码）。以下为样例数据脱敏后的真实片段：

```csv
清单号,收费序号,费用类别码,费用类别名称,金额,规则id,结论等级,条款锚点,条款原文,依据文件,结论说明,原始行号,原始文件
<EXAMPLE-LIST-2026-03-001>,2,0301,化验费（常规生化全套）,560.00,NEG-4.6-CHARGE-DATE,明确违规,domain/rules/医保违规负面清单.md §4.6,费用日期不在住院期间：费用发生日期超出住院日期范围，或一次性补传费用明细；,domain/rules/医保违规负面清单.md,费用发生日期 2026-03-15 晚于出院日期（住院期间 2026-03-01 ~ 2026-03-10，越界 5 天）,3,费用明细-示例月.csv
```

对应的原始行（费用明细第 3 行），复核时可直接翻到这里比对：

```csv
<EXAMPLE-LIST-2026-03-001>,2,0301,化验费（常规生化全套）,560.00,2026-03-15,<EXAMPLE-DEPT-02>
```

### 终端会话输出

```text
读入摘要
结算月 2026-03 · 规则集 2026Q3.1（3 条规则）
结算清单 800 条 · 费用明细 3201 条
取数问题 32 行：已记入问题清单，未静默丢弃

判定统计
┏━━━━━━━━━━┳━━━━━━┓
┃ 结论等级 ┃ 条数 ┃
┡━━━━━━━━━━╇━━━━━━┩
│ 明确违规 │   33 │
└──────────┴──────┘

产物清单
  model_calls.jsonl / 回执.json / 复核表.csv / 未判定项.csv
  结论明细.csv / 结论明细.html / 规则集指纹.json
```

### 取数问题清单

关键字段为空的行不会被静默丢弃。run 在终端逐条打印文件名与行号，判定层面「判不了」的条目进入 `结论包-<幂等键>/未判定项.csv`：

```csv
清单号,收费序号,规则id,原因,原始行号
<EXAMPLE-LIST-2026-03-001>,2,NEG-4.2-LIMIT-INDICATION,目录版本未登记,3
```

复核表样例（审核结论留空表示未审）：

```csv
结论id,结论等级,依据摘要,审核结论,驳回原因,审核人,审核日期
<EXAMPLE-LIST-2026-03-001>|2|NEG-4.6-CHARGE-DATE,明确违规,domain/rules/医保违规负面清单.md §4.6,勾选,,医保办-审核员甲,2026-03-03 10:20:00
```

回执 JSON 摘要（字段按 parties / consent / policy / execution / dataset 分段）：

```json
{
  "parties": {"复核人": "医保办-审核员甲", "接收方角色": "医保平台"},
  "consent": {"放行字段": ["清单号", "收费序号", "金额"], "拦截字段": ["患者姓名", "证件号", "住院号"]},
  "policy": {"规则集指纹": "eeb7abab15bbedef…", "未覆盖规则数": 0},
  "execution": {"执行层": ["结构层", "字典层", "勾稽层", "人工复核"]},
  "dataset": {"结算月": "2026-03", "结论条数": 28, "未判定条数": 0},
  "report_status": "unreported"
}
```

## 概念 / 实测对照

### 视觉目标

视觉目标卡见 [`docs/concepts/visual-goal.md`](docs/concepts/visual-goal.md)：三个状态（起始态 / 首个可用瞬间 / 成形态）的画面描述、具体配色值、信息层级与必须可达的约束。本产品只有两处界面 —— 终端会话与导出包内的静态报告页 —— 因此视觉目标集中在「一眼看懂结论等级分布」与「复核时能直接点回原始行号」两件事上。

### 实测证据

采集前先跑全量回归与金标准矩阵：249 条测试全绿，precision 1.00、recall 1.00、拒判率 0.16，均高于门槛。随后在 3200 行合成数据上真跑 run → review → report，截图全部来自这次运行的产物与终端日志。

终端会话：

| 截图 | 内容 | 对应实测 |
|------|------|----------|
| ![终端 run](docs/screenshots/terminal-run.png) | `terminal-run.png` | run 的读入摘要、三级结论统计、七类产物清单与下一步提示 |
| ![终端 review 与 report](docs/screenshots/terminal-review-report.png) | `terminal-review-report.png` | 复核回写 28 条确认、2 条驳回，以及按 confirmed 重新出包 |

报告页四视口：

| 截图 | 视口 | 核查点 |
|------|------|--------|
| ![报告页 1440](docs/screenshots/report-1440.png) | 1440 × 1100 | 主屏满数据，统计卡片、粘性表头、结论表格与回执区同屏可读 |
| ![报告页 1024](docs/screenshots/report-1024.png) | 1024 × 900 | 汇总卡片两列，表格未塌 |
| ![报告页 768](docs/screenshots/report-768.png) | 768 × 1000 | 卡片两列，表头与数值列保持对齐 |
| ![报告页 390](docs/screenshots/report-390.png) | 390 × 900 | 隐藏次要列，保留结论等级、清单号、金额、条款与原始行号 |

状态反馈：

| 截图 | 状态 | 实测含义 |
|------|------|----------|
| ![空态](docs/screenshots/report-empty.png) | `data-state="empty"` | 本月零命中时给文案与下一步动作，不给空白页 |
| ![错态](docs/screenshots/report-error.png) | `data-state="error"` | 模型不可达时写明未覆盖规则数，未判定不计入合规 |
| ![加载态](docs/screenshots/report-loading.png) | `data-state="loading"` | 骨架屏与状态文本，动效支持降级 |

无头 Chrome 的最小 CSS 视口是 500px，390 截图在源 HTML 中强制应用同一套 `@media (max-width: 480px)` 规则，避免把窗口裁切误判为布局稳定。

### 规模实测

`reports/benchmark.json` 由 `scripts/run_benchmark.py` 真跑三次取中位数生成，输入为同一种子合成的 3233 行费用明细：

| 指标 | 实测值 | 口径 |
|------|--------|------|
| 行数 | 3233 | 合成数据，不进金标准 |
| 机器总耗时 | 0.4674 秒 | 三次完整 CLI 运行的中位数 |
| 吞吐 | 6916.99 行/秒 | 行数 ÷ 中位耗时 |
| 三次偏差 | 0.49% | 最大单次与中位数之差 ÷ 中位数，低于 20% 门槛 |
| 人工基线 | 48 小时 | 1 名审核员逐条初筛约 2 天，院内经验估算，非实测 |
| 对照倍率 | 369704.75 倍 | 人工估算秒数 ÷ 机器实测秒数，仅作量级对照 |

分层耗时与语义层可达、不可达两种情形均写在 `reports/benchmark.json` 的 `layer_breakdown` 中。实测优于「4 分钟」的口头口径，报告不把估算写成实测，也不把合成数据结果写成金标准准确率。

> **诚实标注**：视觉目标卡描述的是成形态的完整界面，实测截图反映当前实现。两者之间的差距不靠事后效果图抹平。

## 架构与数据流

```
院内输入                 取数适配层                 判定内核
文件投递 xlsx/csv  ─┐
HIS Oracle 只读视图 ─┼─→ 统一内部结构 ─→ 规则集编译 ─→ 结构层 / 字典层 / 勾稽层
医保平台 GET       ─┘   SettlementList    指纹护栏      语义层经 ModelGateway
                         ChargeLine       目录字典      三级结论 + 依据锚点
                              │                              │
                              │                              ▼
                              │                    授权裁剪 + 字段默认拒
                              │                    患者标识全局拦截
                              │                              │
                              │                              ▼
                              │                    out/<结算月>/结论包-<幂等键>/
                              │                    结论明细.csv / .html
                              │                    复核表.csv / 回执.json
                              │                    未判定项.csv / model_calls.jsonl
                              │                    规则集指纹.json
                              │                              │
                              ▼                              ▼
                    state.sqlite3                     review 子命令读回复核表
                    pending → reviewed               勾选 → confirmed
                             → ruled                 驳回 → 剔除并留原因
                             → confirmed ────────────┘
                             → reported                     │
                                                            ▼
                                                  report-to-platform
                                                  Bearer + Idempotency-Key
                                                  退避重试 / 幂等补报
                                                            │
                                                            ▼
                                                  医保平台 audit-reports
```

结论状态只有一条合法路径，任一跳步或回迁都会被拒绝并报当前状态与目标状态：

```
┌─────────┐   ┌──────────┐   ┌───────┐   ┌───────────┐   ┌──────────┐
│ pending │ → │ reviewed │ → │ ruled │ → │ confirmed │ → │ reported │
└─────────┘   └──────────┘   └───────┘   └───────────┘   └──────────┘
```

### 关键不变量

- **判定在院内跑**：原始清单与费用明细只落院内目录，导出包只放授权放行的字段，患者标识列在任何角色的可放行集合里都不出现。
- **结论必须带依据**：缺条款号或条款原文的结论不进产物，改进未判定项，不允许出现「判了但说不出依据」的条目。
- **不可判定不等于合规**：缺字段、口径冲突、字典版本未登记一律写「不可判定」，未判项不计入合规。
- **失败不静默**：取数问题逐行落清单；规则集装载失败指出规则 id 与行号；导出失败落错误文件而不是不产出回执。
- **幂等键 = 结算月 + 规则集指纹 + 复核表指纹**：同键重复跑不覆盖既有结论包；出站幂等键 = 结算月 + 规则集指纹，补报复用同一个键。
- **状态单向推进**：`pending → reviewed → ruled → confirmed → reported`，未复核不上报，未判定不确认，回迁一律拒绝并报当前状态与目标状态。
- **未确认不对外**：模型判出的条目在 confirmed 之前只留在本地待复核包；对外包只含 confirmed 记录，驳回条目留原因但不进结论明细。

## 安全与合规边界

- 本产品只做**文书与数据层面的初筛**：判定依据是政策条款与目录字典的比对，不输出诊断结论，不给治疗建议，不替代医保办审核员的最终认定。
- 每一级结论都停在「草稿」：政策类可直判「明确违规」，语义类最多「可疑」并标需人工复核；模型输出不得直接推进扣款或写回院内业务系统状态。
- 原始清单、费用明细与患者标识留在院内；对外交付只放授权放行的字段，交付回执记录放行与拦截范围。

## 验收与自检

| 验收项 | 命令 | 期望结果 |
|--------|------|----------|
| 竖切跑通并落出结论 | `python -m med_insurance_audit run --period 示例月 --inbox tests/samples/ --ruleset rulesets/nhsa-2026Q3/` | 生成 `out/示例月/verdicts.csv` 与七类结论包产物，至少 1 行带条款锚点 |
| 结论带依据锚点 | `python3 -c "import csv;rows=list(csv.DictReader(open('out/示例月/verdicts.csv',encoding='utf-8-sig')));print(rows[0]['条款锚点'])"` | 输出 `domain/rules/医保违规负面清单.md §4.6` |
| 原始行号可回指 | `sed -n '3p' tests/samples/费用明细-示例月.csv` | 显示与结论行相同的清单号与收费序号 |
| 金标准矩阵 | `python3 tests/eval/matrix_runner.py` | precision ≥ 0.90、recall ≥ 0.85，实测均为 1.00 |
| 全量测试 | `python3 -m pytest tests/ -q` | 249 passed |
| 规模基准 | `python3 scripts/run_benchmark.py --scale 3200 --seed 20260301` | 生成 `reports/benchmark.json`，三次偏差 ≤ 20% |
| 目录与二维码就位 | `test -f qrcode.jpg && grep -q '## 关注我们' README.md` | 退出码 0 |

## 项目结构

```
med-insurance-audit/
├── README.md                       # 产品说明与实测证据引用
├── requirements.txt                # 运行与测试依赖清单
├── pyproject.toml                  # 打包与 pytest 配置
├── qrcode.jpg                      # 公众号二维码
├── tokens.css                      # 界面令牌，唯一颜色与字号真源
├── .gitignore                      # 排除运行时数据，保留源码与证据
├── docs/
│   ├── concepts/visual-goal.md     # 结构化视觉目标卡
│   └── screenshots/                # 九张真实运行截图与源 HTML
├── med_insurance_audit/
│   ├── __main__.py                 # python -m 入口
│   ├── cli.py                      # 六个子命令与统一退出码
│   ├── config.py                   # 环境变量与命令行参数装配
│   ├── errors.py                   # 错误分类与退出码约定
│   ├── models.py                   # 三种取数形态共用的内部结构
│   ├── runner.py                   # 取数、判定、落盘的批处理主路径
│   ├── workflow.py                 # run / review / report / 上报的闭环装配
│   ├── eval.py                     # 金标准判定器
│   ├── adapters/                   # 文件投递、Oracle 视图、平台 GET 三类取数
│   │   ├── base.py                 # 统一协议与错误分类
│   │   ├── file_drop.py            # xlsx 多表头与 GB18030 csv 读取
│   │   ├── file_adapter.py         # 文件投递统一协议包装
│   │   ├── db_view.py              # HIS 只读视图适配
│   │   └── platform_api.py         # 医保平台 GET 适配
│   ├── ruleset/                    # 规则集装载、编译与自检
│   │   ├── loader.py               # ruleset.yaml 装载与字段校验
│   │   ├── schema.py               # 规则条目 schema
│   │   ├── compiler.py             # Exact / Glob / Template 匹配器
│   │   ├── fingerprint.py          # 指纹计算与版本 bump 护栏
│   │   ├── catalog.py              # 目录限定字典与版本登记
│   │   ├── authorization.py        # 字段段授权树
│   │   ├── limit_parser.py         # 限定备注解析
│   │   └── doctor.py               # 规则集四项自检
│   ├── engine/                     # 四层判定内核
│   │   ├── findings.py             # 三级结论与依据锚点
│   │   ├── operators.py            # 算子注册表与判定上下文
│   │   ├── structural.py           # 结构层算子
│   │   ├── dictionary.py           # 字典层算子
│   │   ├── reconciliation.py       # 金额与分类勾稽
│   │   ├── binding.py              # 实体绑定与歧义拒绝
│   │   ├── semantic.py             # 语义层与模型不可达降级
│   │   └── pipeline.py             # 编排、去重、优先级、无依据拦截
│   ├── gateway/                    # 单一 OpenAI-compatible 模型网关
│   │   ├── model_gateway.py        # 请求、重试、错误语义
│   │   ├── schema.py               # 结构化输出校验
│   │   └── audit.py                # 调用审计，不落患者标识
│   ├── delivery/                   # 交付面授权与回执
│   │   ├── authorize.py            # 角色与字段段匹配
│   │   ├── redaction.py            # 字段裁剪与患者标识拦截
│   │   └── receipt.py              # 五段交付回执
│   ├── export/                     # 七类产物组装
│   │   ├── pack.py                 # 原子出包与七类产物
│   │   ├── tables.py               # 结论明细与复核表 CSV
│   │   ├── html_report.py          # 单文件离线报告页
│   │   ├── idempotency.py          # 包幂等键与快照
│   │   ├── error_codes.py          # 四类错态文案映射
│   │   └── templates/              # 报告页 HTML 与 CSS 模板
│   ├── state/                      # 生命周期状态与确认回写
│   │   ├── machine.py              # 五态迁移与非法跃迁拒绝
│   │   ├── store.py                # SQLite 状态库与迁移流水
│   │   └── review.py               # 复核表读回与上报前校验
│   ├── outbound/                   # 医保平台出站上报
│   │   ├── nhsa_client.py          # 真实 HTTP POST 与幂等键头
│   │   └── retry.py                # 错误分类与指数退避
│   └── gold/loader.py              # 金标准载入与官方锚点校验
├── rulesets/nhsa-2026Q3/
│   ├── ruleset.yaml                # 规则条目与授权段
│   ├── catalog.csv                 # 目录限定字典
│   └── 规则集指纹.json             # 版本与指纹护栏记录
├── scripts/
│   ├── gen_synthetic_settlement.py # 合成数据集生成器，支持断网降级
│   ├── run_benchmark.py            # 三次真跑与分层计时
│   └── capture_screenshots.py      # 真实运行截图采集
├── tests/
│   ├── gold/                       # 人工金标准与官方锚点，不含生成数据
│   ├── samples/                    # 最小可复现实测样例
│   ├── stress/                     # 合成数据集，不参与金标准判定
│   ├── eval/matrix_runner.py       # 混淆矩阵与指标落盘
│   └── test_*.py                   # 分层测试与闭环测试
└── reports/
    ├── gold-matrix.csv             # 金标准逐条矩阵
    ├── gold-metrics.json           # precision / recall / 拒判率
    └── benchmark.json              # 规模实测与人工基线对照
```

## License

MIT

---

## 关注我们

欢迎扫码关注公众号，获取项目更新与交流加群：

![关注我们](qrcode.jpg)