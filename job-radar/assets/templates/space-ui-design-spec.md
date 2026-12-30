# 岗位数据中枢 · Apple HIG 像素级视觉与组件契约（1:1 对齐 `scripts/ui_builder.py`）

> **最高优先级硬约束（直接复用代码，严禁重写）**：凡能读取本 Skill 仓库或运行 Python 的 Personal Agent（Meta Muse、OpenAI Dots、Manus、OpenClaw、Claude Cowork、QwenPaw 等），**必须直接复用 `scripts/ui_builder.py` 的现成代码，不要自己重写 HTML/CSS**：
> - 直接导出完整 6 标签全交互前端：`python "<SKILL_DIR>/scripts/ui_builder.py" export-space --data-dir "<DATA_DIR>" --mode live --out "<SPACE_DIR>/index.html"`
> - 若平台强制 React/Vue 组件，直接导出原版 CSS 并保持全部类名与 `build_funnel_svg()` 算法不变：`python "<SKILL_DIR>/scripts/ui_builder.py" export-css --out "<SPACE_DIR>/job-radar.css"`
> - 仅当平台完全无法运行 Python（纯零脚本 Mode P2）时，才按下方 Design Tokens 1:1 复刻；**严禁自行改配色、删区块或退化为单列堆叠列表**。

---

## 一、精确 Design Tokens（必须原样使用）

| Token / 属性 | 精确值 | 用途 |
| :--- | :--- | :--- |
| `--bg` | `#f5f5f7` | 全局页面中性浅灰画布（禁止纯白底铺满） |
| `--surface` | `#ffffff` | 一级 Bento 卡片背景 |
| `--surface-soft` | `#fafafa` | 二级待决策卡片 `dcard` 背景（悬停变为 `#ffffff`） |
| `--text` | `#1d1d1f` | 主标题、核心数字 |
| `--sub` | `#6e6e73` | 副标题、说明、次级按钮文字 |
| `--muted` | `#86868b` | 单位元信息、更新时间、表头 |
| `--line` | `rgba(0,0,0,.065)` | 细边框、卡片内横竖发丝分割线 |
| `--line-strong` | `rgba(0,0,0,.11)` | 次级按钮边框、输入框边框 |
| `--blue` / `--blue-hover` | `#0071e3` / `#0062c4` | 唯一主品牌色（`+ 登记` 主按钮、主动作高亮、漏斗核查折线） |
| `--blue-soft` | `#eef5ff` | `意向投递` 柔蓝胶囊底色 |
| `--green` / `--green-text` | `#34c759` / `#248a3d` | `明确符合` / 实时同步绿点 / 漏斗符合转化折线 |
| `--amber` / `--amber-text` | `#ff9500` / `#b25e09` | `重点亲检` / `待核实` / 离线提示圆点 |
| `--red` / `--red-text` | `#ff3b30` / `#c92a2a` | `临期` / `截止` 紧急高亮（仅文字/徽标，禁止卡片粗红左边框） |
| `--radius` | `18px` | 一级 Bento 卡片圆角（二级 `dcard` 为 `14px`） |
| `--shadow` | `0 1px 2px rgba(0,0,0,.025), 0 8px 24px rgba(0,0,0,.032)` | 一级卡片轻盈微阴影 |
| 按钮 / 胶囊圆角 | `border-radius: 999px` | 所有顶部标签、按钮、状态徽标一律全圆角胶囊 |
| 字体栈 | `-apple-system, BlinkMacSystemFont, "SF Pro Display", "SF Pro Text", "PingFang SC", "Helvetica Neue", "Microsoft YaHei", sans-serif` | 数字统一加 `font-variant-numeric: tabular-nums` |

---

## 二、顶部吸顶导航栏（单行毛玻璃 + 分段胶囊轨道）

- **外层 `.navbar`**：`position: sticky; top: 0; background: rgba(245,245,247,.84); backdrop-filter: saturate(180%) blur(20px); border-bottom: 1px solid rgba(0,0,0,.065);`
- **内层 `.nav-inner`**（`max-width: 1240px; min-height: 60px; display: flex; justify-content: space-between; align-items: center;`）：
  - **左侧 `.brand`**：粗体 `Job Radar`（`17px`）+ 淡灰副标题 `岗位数据中枢`（`12.5px`）。
  - **中间 `.tabs`（Apple Segmented Control 分段控制胶囊条）**：外框 `background: rgba(118,118,128,.12); padding: 3px; border-radius: 999px;`；6 个标签固定为 `首页` / `全部岗位` / `已投追踪` / `信息源管理` / `待人工复核` / `巡检归档`；**当前激活项为白底 `#ffffff` 悬浮胶囊**（`box-shadow: 0 1px 4px rgba(0,0,0,.09)`）。
  - **右侧 `.nav-right`**：同步状态圆点胶囊（绿/蓝/橙）+ 苹果蓝 `#0071e3` 胶囊主按钮 `+ 登记`。
- **导航栏下方 `.page-meta`**：仅 **1 行**淡灰小字（`12px`）——左侧简短提示（如人机共管/当前筛选画像摘要一句话），右侧 `更新于 YYYY-MM-DD HH:MM:SS`。

---

## 三、首页必须严格保留三段式 Bento 骨架（同屏全部渲染）

主容器 `.wrap`：`max-width: 1240px; margin: 0 auto; padding: 26px 24px 56px;`。

### 区块 1 · 待决策队列（`.card`）
- 标题行：`待决策队列`（`18px` 粗体）+ 灰色计数胶囊 `N 项待评估`（`#f2f2f7` 底）+ 右侧淡灰副注（如 `另有 M 项待核实记录，核验完成后自动转入`）。
- 卡片容器 **`.decide-grid`（桌面端强制 2 列等宽网格，绝不可排成单列通栏）**：
  ```css
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 14px;
  @media (max-width: 860px) { grid-template-columns: 1fr; }
  ```
- 每张 `.dcard`（`#fafafa` 底、`1px solid rgba(0,0,0,.065)`、`border-radius: 14px`、`padding: 18px 20px`）：
  1. 顶行（左 `.dcard-unit` 单位名，右 `.dcard-dl` 截止日；临期标红文字，不加左侧粗红条）；
  2. 标题 `h4`（`15.5px` 粗体岗位名）；
  3. 标签行（小色点 `明确符合`/`重点亲检` + 淡标签如 `初判可报` / `top1`）；
  4. 要求行（`13px` 专业/学历/备注摘要）；
  5. 底行（`border-top: 1px solid rgba(0,0,0,.065); padding-top: 12px`）：左侧全圆角胶囊按钮——柔蓝主操作 **`意向投递`**（`background: #eef5ff; color: #0071e3;`）+ 白底细边 **`标记已投`** + 透明幽灵 **`暂不报考`**、**`编辑`**；右侧 **`查看原文 ↗`**（纯文字淡灰链接）。

### 区块 2 · 数据概览（`.card.overview-card`）
- 标题行：`数据概览` + 右侧淡灰 `点击任意状态项即可筛选查看明细`。
- **上半 · `当日采集指标`（`.kpis-today`）**：**4 列等宽横排**（`grid-template-columns: repeat(4, minmax(0, 1fr))`），列间用 `border-left: 1px solid rgba(0,0,0,.065)` 竖向细线分隔，大数字 `30px` 粗体：
  1. `今日采集渠道`（副注：公告 N 篇 · 新增 M 条）
  2. `今日核查岗位`（副注：当日展开核查的具体岗位）
  3. `今日新增符合`（副注：明确符合与重点亲检）
  4. `活跃监控源`（`启用/总数`，副注：最近巡检日期）
- 中间细横线 `.hairline`（`height: 1px; background: rgba(0,0,0,.065); margin: 22px 0 18px;`）。
- **下半 · `岗位状态分布`（`.kpis-status`）**：**`4 × 2` 两行扁平可点击网格**（`grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 6px;`），每格带 `6px` 色点 + 名称 + `24px` 粗体数字 + `11.5px` 淡灰说明，点击后跳转「全部岗位」并按对应状态筛选：
  `全部岗位` / `符合条件` / `待决策` / `意向投递` / `已投递 / 推进中` / `不报考` / `待核实` / `已完结`。

### 区块 3 · 底部 5:7 双栏 Bento（`.bento-bottom`）
```css
display: grid;
grid-template-columns: minmax(0, 5fr) minmax(0, 7fr);
gap: 20px;
align-items: stretch;
@media (max-width: 1024px) { grid-template-columns: 1fr; }
```
- **左卡（`5fr`）· `重点动态与临期提醒`**：顶部右侧幽灵按钮 `查看全部 →`；内部紧凑单行列表 `.focus-row`（`临期` 红柔徽标 / `新增` 绿柔徽标 + 单行截断标题 + 结论/截止/`原文 ↗` + 右侧柔蓝 `意向` / 透明 `编辑` 胶囊按钮）。
- **右卡（`7fr`）· `近 14 日采集与筛选漏斗`**：顶部右侧三色图例（`公告（左轴）` 浅蓝 `#e8f2ff` / `核查（左轴）` 苹果蓝 `#0071e3` / `符合转化（右轴）` 苹果绿 `#34c759`）；内嵌左右双 Y 轴 SVG 图表（柱状公告 + 蓝线核查对应左轴，绿线符合转化严格对齐右轴刻度，参考 `scripts/ui_builder.py` 的 `build_funnel_svg()`）。

---

## 四、5 条 STRICT DO NOT 视觉禁止红线

1. **禁止在首页顶部放多行「巡检配置」大框卡片**（配置摘要仅放 1 行淡灰小字 `.page-meta`，详细配置收纳进 Tab 4「信息源管理」或 Tab 6「巡检归档」）。
2. **禁止桌面端把「待决策队列」排成单列通栏堆叠**（必须使用 `repeat(2, minmax(0, 1fr))` 2 列等宽网格）。
3. **禁止首页省略「数据概览（4 列采集指标 + 4×2 状态分布）」或底部 5:7「重点动态 + 近 14 日双轴漏斗图」**。
4. **禁止使用深藏青/黑蓝方角实心按钮（如 `#1e293b`、`border-radius: 6px`）或卡片左侧粗红竖条装饰**（全部按钮与标签一律 `border-radius: 999px` 胶囊形，主动作 `意向投递` 使用苹果柔蓝 `#eef5ff` / `#0071e3`）。
5. **禁止把顶部 6 标签画成 6 个独立方框按钮**（必须收进 `#767680` 12% 透明轨道内的 Apple Segmented Control 分段胶囊条，激活项为纯白悬浮胶囊）。

---

## 五、其余 5 个标签页极简组件对齐

- **Tab 2 · 全部岗位**：分段药丸筛选栏（激活项 `#1d1d1f` 黑底白字）+ 检索/结论/轨道/排序栏 + 发丝分割线极简表格（无多余纵线）+ 行内 9 态下拉框 + `待投递` 行带柔蓝 `投递` 按钮。
- **Tab 3 · 已投追踪**：顶部单行新增表单 + 行内 10 态进度下拉框 + 编辑别名/备注与移除。
- **Tab 4 · 信息源管理**：顶部 URL 探测与新增 + 行内 `top1/top2/top3` 优先级下拉 + 启停开关 + 失败次数与健康态（这里可展示当前巡检配置卡片）。
- **Tab 5 · 待人工复核**：阻塞渠道列表 + 官方直链 + `粘贴正文补录` 毛玻璃弹窗。
- **Tab 6 · 巡检归档**：置顶深灰代码风 `USER_SYNC.md` 预览（`#1d1d1f` 底 `#f5f5f7` 字，带复制/导出）+ 每日巡检摘要与 `crawl_ledger` 流水。
