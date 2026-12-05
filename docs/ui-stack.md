# UI 技术选型（Phase 2 研究产出）

> **产品**：医保结算清单受控审核系统（`med-insurance-audit`）
> **交付形态（编排层锁定）**：批处理 CLI + 导出包 —— 本文件描述的「界面」只有两处：**终端会话** 与 **导出包内的静态结论报告页**。
> **无服务界面、无 Web 面板、无常驻进程、无登录体系、无图表驾驶舱。**
> 本文件由 `cf_ui_ref.py --brief` / `--design-system` 生成骨架后逐项填实。六项决策缺一项，Phase 3 的契约检查报 `UI_UNDECLARED`。硬约束见 `uis/UI_BASELINE.md`。

## 场景

- **用户与岗位**：医保办审核员（主办，月度全量初筛 + 周频补跑，日频打开报告页复核）；医保办政策岗（规则集确认）；编码员 / 临床科室 / 上级稽核 / 第三方审核公司（只读消费结论页）。
- **使用设备与屏幕**：院内 Windows 工位机，浏览器本地打开导出包内的 `结论明细.html`；主屏 1920×1080，兼顾 1440 / 1024 笔记本与 768 平板。**全部离线**（导出包是本地文件，不经服务）。
- **单屏信息量**：结论表一屏约 **12–18 行 × 6 列**（行号 / 费用类别 / 金额 / 触发条款 / 判定层级 / 复核勾选框）；顶部四个汇总数（疑似违规条数 / 涉及金额 / 未覆盖规则数 / 放行与拦截字段数）。超过 200 行分页，每页 50 行。
- **使用时长与频次**：**长时盯屏 + 高频重复动作**（逐条核对条款与行号），故密度取「中低」——行高 1.5、单元格左右 12px、条款摘句默认只显示一行、悬停/点击展开原文。

## 决策一：渲染栈

- **选定**：**CLI（`typer`/`argparse` + `rich`）+ 静态 HTML 报告页（原生 HTML + CSS，零构建、零 JS 框架）**。
- **备选与否决理由**：
  - **PySide6** 否决：本产品无需与文件系统深度交互之外的本地窗口，也无串口/打印驱动直驱需求；Qt 默认样式是「像半成品」的最大来源，改 QSS 的成本高于写 HTML。
  - **Electron / Tauri** 否决：导出包是**产物**不是应用；起进程装包与「跑完产出可核对导出包」的批处理形态相冲。
  - **本地 Web 工作台（FastAPI + 静态前端）** 否决：编排层本轮锁定「批处理 CLI + 导出包」，明确不得退回默认的命令行加本地文件夹——**本轮形态就是批处理 CLI**，不额外加 HTTP 服务面。
  - **纯 CLI 不做报告页**否决：核查类结论需要一个「能逐条看、能对行号、能复制条款摘句」的可读产物，终端表格不适合逐条比对与转交；静态报告页是**产物的一部分**，不是控制台。
- **与院内环境的约束**：**纯离线**（导出包为本地目录，无端口、无服务、无 CDN）；报告页引用的字体/图标**全部内联或走系统字体**，断网可用；报告页可在院内 U 盘/内网共享目录直接分发；Windows 与 macOS 双端可用（不依赖平台特性）。

## 决策二：组件与样式方案

- **选定**：**原生 HTML + 自建令牌层**。令牌文件路径写死：**`tokens.css`**（项目子目录根，由 `design-system/default/tokens.css` 按 `uis/UI_BASELINE.md` 改写而来）；终端色板走 `rich` 的主题常量，同样只引用令牌名。
- **为什么不引重型 UI 框架**：Bootstrap / Ant Design / Element 等的默认皮肤恰是「模板感」的来源，会盖过核查类产品该有的克制与密度；且会引入构建步骤，与「零构建静态导出包」相冲。
- **令牌内容**：主色（可点/可复核）、警示（疑似违规）、阻断（默认拒/未放行）、已确认绿（复核通过）**语义四色** + 字号阶梯（11/12/13/14/16/20/28）+ 间距栅格（4/8/12/16/24/32）+ 圆角（4/8）+ 阴影（仅 1 级，`--shadow-1`）+ 动效时长（120/180/240/320）。
- **主色与语义色取值**：`cf_ui_ref.py --brief` 给出的候选为 **Accessible & Ethical**（高对比、焦点环、键盘可达、44px 触控目标）与配色候选「Insurance Platform」（安全蓝 `#0369A1` / 受保护绿 `#16A34A` / 底 `#F0F9FF` / 文字 `#0C4A6E` / 边框 `#BAE6FD`）。**按 `uis/UI_BASELINE.md` 第四节覆盖后**：主色 `#0369A1`（可点/可复核）、警示 `#B45309`（疑似违规）、阻断 `#B91C1C`（默认拒/未放行）、已确认绿 `#15803D`（复核通过）；文字 `#0C4A6E`、底 `#FFFFFF`、分隔线 `#E6E8EC`、底色 `#F0F9FF`。终端同色板，背景 `#111417`、正文 `#D7DAE0`。
- **硬约束**：代码里除 `0`、`1px`、`100%` 外**不得出现裸值**，一律走令牌；**图标用图标库，emoji 不得作图标**；每屏一个主角（顶部四个汇总数是主角，表格是配角）；**不出现两个同权重主按钮**。

## 决策三：图标与字体

- **图标库**：**Lucide**（MIT）。打包方式：**静态内联 SVG**（把用到的 6–8 个图标路径直接写进报告页模板，`<svg>` + `stroke="currentColor"`），**不引 CDN、不引字体图标文件**，断网可用。
  - 用到：`check`（复核通过）、`x`（驳回）、`alert-triangle`（疑似违规）、`lock`（未放行/默认拒）、`file-text`（条款锚点）、`search`（点回原始行号）、`info`（空态说明）、`chevron-down`（条款摘句展开）。
- **字体栈**：
  - 报告页正文：`system-ui, -apple-system, "PingFang SC", "HarmonyOS Sans", "Microsoft YaHei", sans-serif`
  - 报告页编号/金额/行号/条款编号：`ui-monospace, SFMono-Regular, Menlo, Consolas, monospace`
  - 终端：`ui-monospace, SFMono-Regular, Menlo, monospace`（保证金额与行号列对齐）
  - **不联网加载中文字体**。
- **数字对齐策略**：`font-variant-numeric: tabular-nums` 应用于**全部数字列**——金额、条数、行号、占比、耗时、规则数。非数字正文不启用。

## 决策四：动效

- **时长令牌**：`--dur-1: 120ms` / `--dur-2: 180ms` / `--dur-3: 240ms` / `--dur-4: 320ms`。
- **用在哪三处（仅三处，其余保持静态）**：
  1. `--dur-1 (120ms)` —— 表格行 hover 背景高亮（核查时的定位反馈）。
  2. `--dur-2 (180ms)` —— 条款摘句「展开 / 收起」高度过渡（默认一行，点开见原文）。
  3. `--dur-3 (240ms)` —— 详情面板（行号 → 原始行定位详情）淡入。
- **不用于**：`--dur-4 (320ms)` **本轮不用**（无路由切换场景；导出包是一次性打开的静态页）。
- **reduced-motion 降级**：`@media (prefers-reduced-motion: reduce) { *, *::before, *::after { transition-duration: 0ms !important; animation-duration: 0ms !important; } }` —— 三处动效全部降为瞬时，**功能不丢**（展开/收起仍可用，只是无过渡）。
- **可访问性**（沿用 `Accessible & Ethical` 方向）：所有可交互元素有 `:focus-visible` 焦点环（3px `--color-primary` + 2px 偏移）；复选框最小点击区 24×24（行内），报告页可键盘走查。

## 决策五：数据可视化

- **图表库**：**不引任何图表库**。金额分布用**纯 CSS 条形**（`width: calc(var(--pct) * 1%)` + `--color-warning` 背景 + 右侧 `tabular-nums` 数值）。**无 SVG 图表、无 canvas、无 WebGL**。
- **表格实现**：
  - **粘性表头**：`position: sticky; top: 0` + `z-index`，表头随滚动固定。
  - **行悬停**：`--surface-hover` 背景 + 行号列左侧 2px 语义色条（违规=警示色、可疑=警告色、不可判定=灰色）。
  - **数值右对齐** + `tabular-nums`。
  - **超过 200 行分页**：每页 50 行，页脚 `第 X / Y 页 · 共 N 条`，翻页为**纯链接式锚点**（无 JS）。
  - **导出**：报告页旁附 `结论明细.csv` 与 `复核表.csv`（供审核员在 Excel 里勾选，命令读回）。**不做虚拟滚动**（静态分页即可，导出包文件本身有上限）。
- **空态与错态文案**（四类错态各给不同下一步，**禁止**统一「操作失败」）：
  | 状态 | 文案要点 | 下一步动作 |
  |---|---|---|
  | 空态（本月零命中） | 「2026-09 结算清单 3120 行，命中 0 条疑似违规」+ 说明规则集版本 | 换规则集目录重跑 / 查看已放行与拦截字段清单 |
  | 错态 · 模型不可达 | 「17 条医疗类合理使用规则未执行（模型不可达）；未判定 ≠ 合规」 | 检查 `MODEL_BASE_URL`/`MODEL_API_KEY`；或按确定性层结论先复核 |
  | 错态 · 字段缺失 | 「缺少列 `费用类别`：KC22 表结构与本院导出不一致」 | 补列或改列映射；重跑该批 |
  | 错态 · 目录版本未登记 | 「医保目录版本未登记，`限定适应症`类 12 条规则判为不可判定」 | 登记目录版本指纹后重跑 |
  | 错态 · 上报失败 | 「医保平台回执 503，已重试 3 次；结论留在本机，状态 `pending_report`」 | 修网络/令牌后执行 `report-to-platform` 补报（幂等） |
  | 加载态（终端） | 分段进度：读取 → 规则匹配 → 语义判定 → 放行裁剪 → 出包，每段显示行数/命中数/耗时 | — |

## 决策六：视觉验收方式

- **截图工具与视口**：
  - 报告页：**headless 浏览器**截 `结论明细.html`（静态文件，`file://` 直开即可），视口 **1440 / 1024 / 768 / 390** 四档，验证不塌。
  - 终端：**真实 CLI 会话**输出（`python -m med_insurance_audit run …`）落文本截图，保留颜色语义（`rich` 渲染的 ANSI 或纯文本版）。
  - 落地目录：项目子目录 **`docs/screenshots/`**。
- **必备状态截图**（≥4 张）：
  1. **满数据** —— 1440 宽报告页顶部汇总 + 结论表前若干行；
  2. **空态** —— 零命中月份；
  3. **错态** —— 模型不可达（顶部显著标注未覆盖规则数）+ 字段缺失；
  4. **加载态** —— 终端分段进度。
  再补 **1024 / 768 / 390** 三档宽度截图验证布局不塌。
- **评审依据**：`uis/oil-ui/references/visual-review.md`（截图评审协议）+ `uis/UI_BASELINE.md`（令牌先行、一屏一个主角、七态齐备、字号阶梯、间距栅格、语义四色、动效时长、验收清单）。
- **诚实标注**：Phase 1 的视觉目标卡在 `docs/concepts/`（结构化卡片）；Phase 4 采集的真实截图在 `docs/screenshots/`；README「概念 / 实测对照」须写明**哪一侧是目标、哪一侧是实测**，不得声称两者一致。

## 依据

**参考仓库与条目（逐条给出 `uis/...` 路径）**：

- `uis/UI_BASELINE.md` —— **硬约束**：令牌先行、一屏一个主角、七态齐备、字号阶梯、间距栅格、语义四色、动效四档、验收清单。
- `uis/INDEX.md` —— 路线索引（核查工作台界面 / 定动效 / 做视觉验收）。
- `uis/modern-web-guidance/skills/modern-web-guidance/guides/visual-design/export-html-media-from-canvas.md` —— 导出 HTML 内容时的处理（静态报告页的产物纪律）。
- `uis/modern-web-guidance/skills/modern-web-guidance/guides/html/html.md` —— 现代 HTML/CSS 写法（`:focus-visible`、`position: sticky`、容器查询）。
- `uis/modern-web-guidance/skills/modern-web-guidance/guides/performance/out-of-order-html-streaming.md` —— 首屏优先渲染（报告页顶部汇总数先出）。
- `uis/modern-web-guidance/skills/modern-web-guidance/guides/security/sanitize-untrusted-html.md` —— **报告页内含来自外部文件的条款摘录与费用类别文本，必须转义后再插入**（防注入）。
- `uis/govuk-frontend/` —— 错误处理与无障碍：error-summary / error-message / summary-list / task-list / tag 五个组件对应核查页的错误态、汇总数、任务清单与状态标签；**取其错误处理与结构**，不照搬其极朴素视觉。
- `uis/ui-ux-pro-skill`（`ui-ux-pro-max-skill`）—— 风格 / 配色 / 字体 / 动效 / 图表 CSV（配色候选与字体候选来源）。
- `uis/oil-ui/references/visual-review.md` —— 截图评审协议。

**取用命令（已执行）**：

```bash
python3 cf_ui_ref.py --brief "医保结算清单智能审核 批处理 CLI 导出结论包 静态HTML报告" --stack web --out .
python3 cf_ui_ref.py --design-system -p "医保结算清单受控审核系统" --query "insurance claims audit review console data table dense" --stack web --out .
```

产物：`docs/ui-brief.md`（选型包）、`design-system/default/tokens.css` + `tokens.json` + `MASTER.md`（设计系统）、`docs/DESIGN.md`（设计令牌说明）。

**与 `uis/UI_BASELINE.md` 的偏离项及理由**：

1. **不设「一键演示」独立小节**：本产品无演示模式，README 的验证路径就是真实命令。
2. **动效只用三处、且不用 320ms 档**：导出报告页是一次性打开的静态文档，无路由切换；把动效预算全花在「定位与展开」两件核查动作上。
3. **表格用分页而非虚拟滚动**：导出包是本地静态文件，行数上限可控（>200 行分页已足够），引入 JS 虚拟滚动会破坏「零构建、零 JS 框架」的产物纪律。
4. **图表全部用 CSS 条形**：核查类结论页的主角是**表**而不是图；引图表库会让报告页变成「看板」，与本轮形态冲突。
