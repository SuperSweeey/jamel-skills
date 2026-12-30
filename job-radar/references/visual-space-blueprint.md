# 个人 Agent 私有可视化空间搭建蓝图（Visual Space Blueprint）

> [!IMPORTANT]
> **Personal Agent 原生空间宿主请注意（Mode P / 兼容 Mode M）**：如果你正在 **OpenAI Dots、Meta Muse、Manus、OpenClaw、Claude Cowork、QwenPaw / QwenWork、扣子空间** 等平台运行，请优先阅读 [personal-agents-adapters.md](./personal-agents-adapters.md)、[personal-agent-space-prompt.template.md](../assets/templates/personal-agent-space-prompt.template.md) 与 **[space-ui-design-spec.md](../assets/templates/space-ui-design-spec.md)（1:1 复刻 `scripts/ui_builder.py` CSS Token、分段胶囊导航、2 列待决策网格、4 列+4×2 数据概览与 5:7 双轴漏斗图，严禁自由发挥）** 创建并固定**原生私有全栈空间（slug: `job-radar-hub`）**，不要向用户交付本地 HTML 或 `.bat` 文件。

> 适用对象：**Meta Muse** 以及任何支持创建私人交互式 Web 空间 / 应用面板的个人 AI Agent（如 OpenClaw App、内置 Workspace App 的桌面 Agent）。  
> 不支持建空间的 Agent（Claude Code / Codex / Cursor / 网页对话 AI）自动使用本 Skill 内置的统一全交互前端 `scripts/ui_builder.py`（同时驱动 `hub_web.py` 与 `reports/dashboard.html`，零依赖、全按钮可点击）。

---

## 一、界面与文案原则

1. **首页默认聚焦「待决策队列」**：首屏优先呈现已完成核验、等待评估的岗位卡片，**每张卡片直接提供 `意向投递` / `暂不报考` / `标记已投` / `编辑` 按钮**；未核验完毕的记录仅在副标题提示排队数量。
2. **全界面可点选、零代码实时修改**：所有状态、结论、优先级、截止日期、备注、已投进度、信息源启停与待人工复核补录都必须在 UI 中直接可改，绝不要求用户通过改代码或敲命令才能更新状态。
3. **使用专业、克制的产品术语**：统一采用 **`首页` / `数据概览` / `当日采集指标` / `岗位状态分布` / `每日巡检摘要` / `巡检归档`**，避免夸张的军事化表达，也避免过于口语化的措辞。
4. **仅本人可见（Private Only）**：个人岗位空间严禁开启任何公开分享链接；不存 L3 极密信息（身份证号、手机号、账号密码、Cookie）。
5. **Contract-First**：状态字段严格对齐 `assets/schema_registry.json` 的闭合枚举值，并确保 4 条跨表逻辑不变量自动一致。

---

## 二、6 大标签页全交互规格

| 标签页名称 | 核心内容与可点击交互 | 数据来源 / 接口 |
| :--- | :--- | :--- |
| **1. 首页**（默认） | **① 待决策队列**（每张卡片带 `意向投递 / 暂不报考 / 标记已投 / 编辑`）<br>**② 数据概览 · 当日采集指标**（4 列：`今日采集渠道`、`今日核查岗位`、`今日新增符合`、`活跃监控源`）<br>**③ 数据概览 · 岗位状态分布**（桌面端 `4 × 2` 整齐两行：`全部岗位`、`符合条件`、`待决策`、`意向投递`、`已投递 / 推进中`、`不报考`、`待核实`、`已完结`，点击卡片直达「全部岗位」对应分段）<br>**④ 重点动态与临期提醒**（每行带快捷 `意向 / 编辑`）<br>**⑤ 近 14 日采集与筛选漏斗**（左右双 Y 轴 SVG：左轴核查/公告，右轴符合转化） | `/api/overview`、`hub_cli.py brief` |
| **2. 全部岗位** | 顶部 `+ 手动登记岗位` 弹窗 + 状态分段药丸栏 + 搜索/筛选/排序 + 20/50 条分页；**每行内置实时状态下拉框（9 态即改即同步）** + `意向投递 / 标记已投 / 不报 / 编辑` 弹窗，以及在 `待投递` 行与编辑弹窗内提供 **`投递 / 复制投递指令`** 快捷入口（衔接 [resume-and-apply-guide.md](./resume-and-apply-guide.md)） | `/api/jobs`、`/api/jobs/<key>/update`、`/api/jobs/<key>/decide` |
| **3. 已投追踪** | 顶部 `+ 登记已投单位` 表单；**每行内置实时进度下拉框**（`已报名·等通知`→`笔试`→`一面/终面`→`体检/考察`→`已录用`/`已结束`）+ `编辑别名/备注` + `移除` | `/api/applied-units`、`/update`、`/delete` |
| **4. 信息源管理** | 顶部 URL 连通性探测 + 添加自定义源；**每行内置优先级下拉框 (`top1/top2/top3`)** + `启用 / 停用` 按钮（双向同步 `config/sources.yaml`） | `/api/sources`、`/probe`、`/priority`、`/toggle` |
| **5. 待人工复核** | 集中展示阻塞渠道链接；**每行提供 `粘贴正文补录` 弹窗**，贴入正文自动抽取专业/学历/截止并预筛入库 | `/api/relay`、`/api/relay/ingest-text` |
| **6. 巡检归档** | 顶部置顶实时 **`USER_SYNC.md` 人机共管同步文档预览与复制/导出按钮**，下方展示每日巡检摘要归档与逐源采集流水 `crawl_ledger` | `/api/sync-doc`、`/api/reports` |

---

## 三、人机共管双向同步规范（`USER_SYNC.md` + 3 种零代码同步通道）

为了实现**用户与 Agent 共管同一套岗位状态、互不覆盖**：

1. **实时同步主文档 `DATA_DIR/USER_SYNC.md`**：
   - 用户每点一次按钮或修改状态/备注/信息源，系统自动追加结构化审计记录到 `co-manage/human_actions.jsonl`，并立即重渲染人可读的 `DATA_DIR/USER_SYNC.md`（含最近操作记录、意向投递清单、已投追踪表、不报考清单与信息源变更）。
   - Agent 每次开口前运行 `hub_cli.py brief` 或巡检前运行 `probe_runner.py`，都会**自动吸收离线改动并置顶提醒待确认的人工操作**；人工锁定状态（已决策/已报名/备注/优先级）拥有最高优先级，自动爬虫绝不回退或覆盖。
2. **3 种零代码同步通道（按用户当前打开方式自动切换）**：
   - **通道 A · 绿灯「实时双向同步已连接」**：双击 `DATA_DIR/打开岗位中枢.bat`（macOS/Linux 双击 `open-job-radar.command`），或直接打开已启动的 `http://127.0.0.1:8765/`；即使双击 `reports/dashboard.html`，只要本地服务在跑，页面会自动通过本机安全令牌（`data/.local_sync_token`）升级为直连实时同步。
   - **通道 B · 蓝灯「本地目录直写已绑定」**：未启动本地服务、直接用 Chrome/Edge 双击打开 `reports/dashboard.html` 时，点击一次「绑定目录自动同步」选中 `DATA_DIR`，此后每次点击自动将变更直写到硬盘 `co-manage/inbox.json` 与 `USER_SYNC.md`。
   - **通道 C · 兜底「导出同步包 / 复制变更」**：任何浏览器（含移动端）均支持点击按钮即时暂存变更，一键导出 `inbox.json` 或复制文本直接粘贴发给 Agent（Agent 调用 `hub_cli.py sync-in` 即可无损吸收）。
