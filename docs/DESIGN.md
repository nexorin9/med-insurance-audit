# 设计令牌说明（DESIGN.md）

> **产品**：医保结算清单受控审核系统（`med-insurance-audit`）
> **交付形态**：批处理 CLI + 导出包 —— 界面只有两处：**终端会话** 与 **导出包内的静态结论报告页**（原生 HTML + CSS，零构建、零 JS 框架、断网可开）。
> **硬约束**：`uis/UI_BASELINE.md`（令牌先行 / 一屏一个主角 / 七态齐备）。
> **配套文件**：上游真源 `design-system/tokens.json` + `design-system/MASTER.md`；选型决策 `docs/ui-stack.md`；视觉目标卡 `docs/concepts/visual-goal.md`。

---

## 1. 真源链

```
design-system/tokens.json     上游真源（改设计改这里）
        │  变体
        ▼
tokens.css                    界面唯一真源（界面代码只引用它的 var(--…)）
        │
        ├── export/templates/report.html    结论报告页
        ├── export/templates/review.html     离线复核表页
        ├── export/html_report.py            把 tokens.css 注入导出包
        └── resources/terminal_theme.py      终端色板（rich 主题常量）
```

**三条纪律**：

1. **改设计只改 `design-system/tokens.json`**，再同步到 `tokens.css`；不要在模板里直接写色值。
2. 界面代码里除 `0`、`1px`、`100%` 外**不得出现裸色值、裸字号、裸间距** —— 一律 `var(--…)`。
3. `tokens.css` 与 `design-system/MASTER.md` 冲突时，以 `uis/UI_BASELINE.md` 为准。

---

## 2. 令牌语义表

| 分类 | 令牌 | 值 | 用途 |
|------|------|-----|------|
| **主色** | `--color-primary` | `#0369A1` | 主按钮、选中态、关键数据；不铺大面积背景 |
| | `--color-on-primary` | `#FFFFFF` | 主色底上的文字 |
| | `--color-primary-subtle` | `#E7EFF5` | 选中行底、主色淡底 |
| **页面层** | `--color-bg` | `#F7F8F8` | 页面背景 |
| | `--color-surface` | `#FFFFFF` | 卡片 / 表格容器 |
| | `--color-surface-tint` | `#F0F9FF` | 页头窄条、汇总块淡底 |
| | `--color-border` | `#E3E7EA` | 1px hairline 分隔线 |
| | `--color-border-strong` | `#C9D2D9` | 表头下边线、强分隔 |
| **文字层** | `--color-text` | `#1A1F24` | 主文字（清单号、条款原文） |
| | `--color-text-secondary` | `#5B6670` | 说明、时间、来源、原始行号标签 |
| | `--color-text-placeholder` | `#98A2AC` | placeholder 与禁用态 |
| | `--color-text-inverse` | `#FFFFFF` | 深底上的文字 |
| **焦点** | `--color-ring` | `#175CD3` | 焦点环（主色加深一档） |
| | `--ring-width` / `--ring-offset` | `2px` / `2px` | 焦点环粗细与偏移 |
| **字体** | `--font-sans` | 中文系统栈 | 正文、表单、按钮 |
| | `--font-mono` | 等宽栈 | 金额、行号、编码、条款编号列 |
| **行高** | `--leading-tight` / `--leading-normal` / `--leading-table` / `--leading-figure` | 1.25 / 1.5 / 1.35 / 1.1 | 标题 / 正文 / 表格 / 数字卡片 |
| **字重** | `--weight-regular` / `--weight-medium` / `--weight-semibold` | 400 / 500 / 600 | 只用这三档（700 以上中文会糊） |
| **间距** | `--space-1` … `--space-12` | 4 / 8 / 12 / 16 / 20 / 24 / 32 / 40 / 48px | 4 为基数、8 为主格 |
| **圆角** | `--radius-sm` / `--radius-md` / `--radius-lg` / `--radius-pill` | 4 / 6 / 10 / 999px | 标签 / 控件 / 浮层 / 胶囊 |
| **阴影** | `--shadow-1` / `--shadow-2` / `--shadow-3` | 三级 | 卡片 / 浮层 / 模态（禁止超过三级） |
| **动效** | `--dur-1` … `--dur-4` | 120 / 180 / 240 / 320ms | 见 §5 |
| | `--ease-in` / `--ease-out` / `--ease-in-out` | 三档缓动 | 入场 / 出场 / 位移 |
| **布局** | `--layout-content-max` | 1280px | 内容最大宽居中 |
| | `--row-h` / `--row-h-compact` / `--row-h-active` / `--head-h` | 36 / 32 / 44 / 40px | 表格行高与表头高 |
| | `--col-min` | 96px | 表格列最小宽 |
| | `--verdict-bar-w` | 4px | 结论等级左侧色条宽度 |
| **状态** | `--state-min-h` / `--state-icon-size` / `--state-loading-h` | 220px / 24px / 12px | 空态与错态块、状态图标、加载骨架条 |
| | `--state-empty-*` / `--state-error-*` / `--state-loading-bg` / `--state-hint-fg` | 见 `tokens.css` | 空 / 错 / 加载的视觉口径 |
| **终端** | `--terminal-bg` … `--terminal-border` | 9 个暗底令牌 | `rich` 主题常量只引用这里的令牌名 |

---

## 3. 字号阶梯表

界面基数 **14px**（核查类长时盯屏，密度高于内容站），正文不小于 12px。

| 令牌 | 值 | 用途 |
|------|-----|------|
| `--text-2xs` | `0.6875rem`（11px） | 单位与角标 |
| `--text-xs` | `0.75rem`（12px） | 表头、条款原文摘录、页头规则集指纹 |
| `--text-sm` | `0.8125rem`（13px） | 表格正文、紧凑列表 |
| `--text-base` | `0.875rem`（14px） | 正文、表单、按钮 |
| `--text-lg` | `1rem`（16px） | 区块标题 |
| `--text-xl` | `1.25rem`（20px） | 页面内小节标题 |
| `--text-2xl` | `1.625rem`（26px） | 页面主标题 |
| `--text-3xl` | `2rem`（32px） | 概览数字 |

- 一律用 `rem` 写 `font-size`（`font-size: var(--text-sm)`），不用 px —— 尊重浏览器字号偏好。
- 数值列加 `.num` 类：`font-variant-numeric: tabular-nums` + `--font-mono`，金额 / 行号 / 条数 / 占比右对齐。

---

## 4. 语义色表（三级定级 ↔ 四色）

| 结论等级 | 语义 | 令牌 | 值 | 淡底 | 文案标签（必须同时出现） |
|---------|------|------|-----|------|----------------------|
| **明确违规** | danger | `--color-danger` | `#B42318` | `--color-danger-subtle` | 「明确违规」 |
| **可疑** | warning | `--color-warning` | `#B54708` | `--color-warning-subtle` | 「可疑」 |
| **不可判定** | info | `--color-info` | `#175CD3` | `--color-info-subtle` | 「不可判定」 |
| **合规** | success | `--color-success` | `#067647` | `--color-success-subtle` | 「合规」 |

**颜色不单独承载含义**（WCAG 1.4.1）：每一行结论都带文字标签 + 左侧 4px 色条（`--verdict-bar-w`），色盲用户靠文字也能判读。
**不可判定 ≠ 合规**：不可判定用 info 蓝，合规用 success 绿，两者文案必须写全，不许只写颜色。

---

## 5. 动效三处用途与降级

动效预算只有三处，其余一律静态 —— 密集数据表上的动效只会让人不信数据。

| 序 | 令牌 | 时长 | 用在哪 | 缓动 |
|----|------|------|--------|------|
| 1 | `--dur-1` | 120ms | 表格行 hover 背景高亮（核查时的定位反馈） | `--ease-out` |
| 2 | `--dur-2` | 180ms | 条款摘句「展开 / 收起」高度过渡（默认一行，点开见原文） | `--ease-in-out` |
| 3 | `--dur-3` | 240ms | 行号 → 原始行详情面板淡入 | `--ease-in` |

`--dur-4`（320ms）**本轮不用** —— 导出报告页是一次性打开的静态文档，没有路由切换场景。

**按钮按下**统一 `translateY(1px)` + 阴影收紧（`--shadow-2` → `--shadow-1`），这是最低成本的「按下去有反应」。

### prefers-reduced-motion 降级

`tokens.css` 内置降级块，用户系统开启「减少动态效果」时全部时长归零：

```css
@media (prefers-reduced-motion: reduce) {
  *, *::before, *::after {
    transition-duration: 0ms !important;
    animation-duration: 0ms !important;
    animation-iteration-count: 1 !important;
    scroll-behavior: auto !important;
  }
}
```

**功能不丢**：条款摘句仍然可以展开 / 收起，只是不再有过渡；面板仍然可以打开，只是不再有淡入。降级是「少动效」，不是「少功能」。

---

## 6. 图标规范（Lucide 内联 SVG）

- **图标库**：Lucide（MIT）。**打包方式**：把用到的图标路径直接内联进模板（`<svg>` + `stroke="currentColor"`），**不引 CDN、不引图标字体** —— 院内网出不去，导出包要能离线打开。
- **尺寸**：`14px`（与 13px 表格正文同排）/ `16px`（标签与按钮）/ `20px`（空态与错态图标，配合 `--state-icon-size`）。
- **颜色**：一律 `currentColor`，由所在文字层的 `--color-*` 决定；**不用颜色单独承载含义**。
- **禁止把 emoji 当图标** —— 这是「像 demo」的最强信号。结论等级一律用**文字标签 + 左侧色条**表达。

| 图标 | 用在哪 | 含义 |
|------|--------|------|
| `check` | 复核表「通过」列 | 复核通过 |
| `x` | 复核表「驳回」列 | 驳回并留原因 |
| `alert-triangle` | 等级标签（可疑） | 待人工确认 |
| `lock` | 拦截字段标记 | 默认拒 / 未放行 |
| `file-text` | 条款锚点列 | 政策条款原文 |
| `search` | 原始行号列 | 点回原始行 |
| `info` | 空态与错态 | 说明与提示 |
| `chevron-down` | 条款摘句展开 | 展开原文 |

内联写法（唯一允许的形式）：

```html
<svg class="icon" width="16" height="16" viewBox="0 0 24 24"
     fill="none" stroke="currentColor" stroke-width="2"
     stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
  <path d="M20 6 9 17l-5-5"/>
</svg>
```

`aria-hidden="true"`：图标是装饰，含义由旁边的文字标签承担。

---

## 7. 状态口径（空 / 错 / 加载）

文案来自**错误码映射表**，不硬编码在模板里；每条错态必须给**下一步动作**。

| 状态 | 文案口径 | 下一步动作 |
|------|---------|-----------|
| 空态 | 「本月共 N 行，命中 0 条疑似违规」+ 说明规则集版本 | 换规则集目录重跑 / 查看已放行与拦截字段清单 |
| 错态 · 模型不可达 | 「N 条语义类规则未执行（模型不可达）；未判定 ≠ 合规」 | 检查 `MODEL_BASE_URL` / `MODEL_API_KEY`；或先按确定性层结论复核 |
| 错态 · 字段缺失 | 「缺少列 `<列名>`：导出表结构与本院不一致」 | 补列或改列映射后重跑该批 |
| 错态 · 目录版本未登记 | 「医保目录版本未登记，N 条限定类规则判为不可判定」 | 登记目录版本后重跑 |
| 错态 · 上报失败 | 「医保平台回执 <码>，已重试 N 次；结论留在本机，状态 pending_report」 | 修网络/令牌后执行 `report-to-platform` 幂等补报 |
| 加载态 | 终端分段进度：读取 → 规则匹配 → 语义判定 → 放行裁剪 → 出包，每段给行数 / 命中数 / 耗时 | — |

---

## 8. 终端色板

`rich` 主题常量只引用令牌名（暗底取同色相亮阶），见 `tokens.css` 的 `--terminal-*` 九个令牌。

| 令牌 | 值 | 用途 |
|------|-----|------|
| `--terminal-bg` | `#111417` | 终端底色 |
| `--terminal-fg` | `#D7DAE0` | 正文 |
| `--terminal-muted` | `#8B949E` | 次要文字 |
| `--terminal-accent` | `#58A6FF` | 标题、产物路径 |
| `--terminal-danger` | `#FF7B72` | 明确违规 / 失败 |
| `--terminal-warning` | `#E3B341` | 可疑 / 待确认 |
| `--terminal-success` | `#56D364` | 合规 / 产物已写出 |
| `--terminal-info` | `#79C0FF` | 不可判定 / 提示 |
| `--terminal-border` | `#30363D` | 表格框线 |

---

## 9. 违规自查（交付前逐条跑）

```bash
# 1) 模板与页面代码里不得有裸色值（令牌文件自身除外）
grep -rn "#[0-9a-fA-F]\{6\}" med_insurance_audit/export/ | grep -v "tokens.css"

# 2) 不得有 emoji 当图标
grep -rnP "[\x{1F300}-\x{1FAFF}\x{2600}-\x{27BF}]" med_insurance_audit/ docs/

# 3) 不得有 outline: none 了事
grep -rn "outline:\s*none" med_insurance_audit/export/templates/

# 4) 不得有 px 字号（用 rem）
grep -rn "font-size:\s*[0-9]*px" med_insurance_audit/export/templates/

# 5) 机检：0 error
python3 cf_ui_ref.py --audit .
```

第一条与第二条若在 `tokens.css` 内命中属正常（令牌定义处就是色值表），在 `design-system/` 内命中同样属正常。
