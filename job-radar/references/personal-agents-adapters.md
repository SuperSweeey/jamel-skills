# 全平台 Personal Agent 原生深度适配手册（v1.4.0）

本手册基于市面上主流 **Personal Agent（个人智能体）** 的官方能力模型与开发文档，定义 **Job Radar** 如何零摩擦、原生融入每类平台，而不是把所有宿主都硬塞进“本地 `.html` + `.bat` 脚本”的旧模式。

> **统一命名**：从 v1.4.0 起，所有支持常驻私有空间/画布/协作页的 Personal Agent 统一进入 **`Mode P`（Personal Agent 原生空间模式，完全向后兼容旧称 `Mode M`）**。

---

## 一、`Mode P` 三类子模式判定

| 子模式 | 宿主能力特征 | 典型平台 | 核心交付与防打扰原则 |
| :--- | :--- | :--- | :--- |
| **Mode P1 · 空间 + 脚本执行型** | 拥有私有 Space/Canvas/Web App + 可在云 VM 或本机执行 Python 3.9+ | Meta Muse (VM)、OpenAI Dots (Cloud VM)、Manus、OpenClaw、Claude Cowork、QwenPaw / QwenWork | 跑本仓库确定性脚本（`init_workspace.py` / `probe_runner.py` / `pre_screen.py` / `verify_shift.py` / `hub_cli.py`），并将**原生私有空间**直连 SQLite `job_hub.db` 与 `USER_SYNC.md`；**不交付桌面 `.bat` / `.command`** |
| **Mode P2 · 纯消费端云空间型** | 有私有空间/协作页/浏览器/后台定时，但**无终端或无外部仓库安装按钮** | 消费版 Meta Muse、ChatGPT Dots (Plus)、字节扣子空间 (Coze Space)、蚂蚁灵光 2.0、小红书 Dots/点点、字节小豆、腾讯小元 | **严禁向用户输出 Python 命令、`.bat` 或 `crontab`！** 直接使用 [personal-agent-space-prompt.template.md](../assets/templates/personal-agent-space-prompt.template.md) 建库建空间、用原生定时巡检、用安全浏览器配合人工终审投递 |
| **Mode P3 · 多频道 IM 常驻推送型** | 通过 WhatsApp / Telegram / 飞书 / 钉钉 / QQ / Slack / Teams 主动联系用户 | OpenClaw（多 IM 网关）、QwenPaw（17 频道）、OpenAI Dots（Slack/Teams） | **强制静默防打扰协议**：无新增「明确符合 / 重点亲检」且无临期/阻塞告警时**静默不刷屏**（OpenClaw 仅回 `HEARTBEAT_OK` / `NO_REPLY`） |

---

## 二、主流 Personal Agent 原生原语映射总表

| 平台 | 技能接入方式 | 可视化空间载体 | 持久化数据层 | 后台定时原语 | 浏览器接管口令 | 提交前安全门禁 | 静默防打扰 |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **OpenAI Dots**（ChatGPT Dots / Spaces） | Settings/Plugins 上传 `SKILL.md`、Project 指令，或发链接启用 | **ChatGPT Space** 私有协作页（`@dot` 召唤） | Space Pages / Cloud VM SQLite | Background Tasks / Routines（默认只读巡检） | Cloud Browser **`Take over` / `Return control`**（可选桌面端本机浏览器） | **Auto-Review** 安全网关 + 人工终审 | 无新增仅更新页，不发推送 |
| **Meta Muse** | 发一行 GitHub 链接或复制启动词条 | **Muse Space**「岗位数据中枢」（`job-radar-hub`，仅自己可见） | Automated SQLite Backend | 原生 Cron / `/loop` | Secure VM 浏览器 **`Take control of the browser`** | **`Always Ask`** + **`Secure Credentials Store`** | 无新增保持静默 |
| **OpenClaw** | `skills/job-radar/SKILL.md` / ClawHub / `npx skills add` | 原生 **`canvas`** 工具动态面板 | 本地 SQLite `job_hub.db` + `USER_SYNC.md` | Gateway Cron / `HEARTBEAT.md` | 原生类型化 **`browser`** 工具（遵守 `openclaw.json` `tools.allow`/`deny`） | 权限配置 + 人工终审确认 | **`HEARTBEAT_OK`** / **`NO_REPLY`** |
| **Manus** | 发链接或粘贴 Playbook 词条 | **Manus Cloud Web App** 私有看板 | Cloud Web App 数据库 / 沙箱文件 | **Scheduled Tasks 2.0**（自然语言定时 + 同任务上下文续跑） | Cloud Browser / **Manus Browser Operator** 扩展接管 | 提交前输出摘要停下等用户确认 | 同任务静默续跑，有新增才通知 |
| **Claude Cowork / Code** | `SKILL.md` / Plugins / `npx skills add` | Interactive Artifacts + Connectors | SQLite / Notion / Google Drive Connector（本人 OAuth 边界） | Scheduled Tasks（云端 Connector / 本地需开桌面端） | 桌面浏览器工具或无浏览器 `fill-<job_key>.md` 降级 | OS 级权限确认门禁 + 人工终审 | 无新增仅归档不打扰 |
| **QwenWork / QwenPaw**（原 CoPaw） | `~/.qwenworkcn/skills/job-radar/SKILL.md` 或 GitHub 安装 | QwenWork / QwenPaw 工作空间卡片与网页 | 本地/云端隔离 SQLite（数据归用户） | 原生 Cron Skill（`qwenpaw cron create`） | 浏览器自动化 Skill（Sandbox 隔离） | Tool Guard / Skill Scanner + 人工终审 | 钉钉/飞书/QQ 无新增静默 |
| **Coze Space（扣子空间）/ 豆包工作 / 小豆** | 技能包 / 知识库导入 `SKILL.md` 或 MCP | 空间内数据表与网页交付物 | 空间内数据库 / 知识库表格 | 原生定时触发器 | 空间浏览器工具或贴文补录降级 | 人工终审确认后再操作 | 仅高匹配/临期触发推送 |
| **蚂蚁灵光 2.0 / 小红书点点 / 腾讯小元 / 美团小美** | 贴入通用词条或上传手册 | 平台内置个人空间 / 跟踪清单卡片 | 平台长期记忆与任务表 | 「持续管事」周期跟踪 | 人工点开官方直链（`fill` 填表卡） | 平台可信意图安全门禁 + 人工终审 | 无实质变化不弹窗 |
| **桌面 Coding Agent**（Antigravity / Cursor / Codex / Gemini CLI / Windsurf） | `npx skills add SuperSweeey/jamel-skills --skill job-radar` | `hub_web.py` 本地 6 标签空间 + 静态 `dashboard.html` | 本地 SQLite `job_hub.db` + `USER_SYNC.md` | `setup_schedule.py`（Win/macOS/Linux）或 GitHub Actions | `browser` subagent / Playwright MCP / `human_relay.py` | 人工终审确认 | 仅写入 `reports/` 与 `dashboard.html` |

---

## 三、分平台顺滑体验实操规范

### 1. OpenAI Dots（ChatGPT Dots & Spaces）
- **激活**：企业/工作区用户可在 *Plugins / Settings → Skills* 直接上传 `SKILL.md`；Plus/Pro 用户可建专用 Project 贴入 `SKILL.md` 或直接发送仓库链接给你的 Dot。
- **空间与协作**：在私有 **ChatGPT Space** 建协作页「岗位数据中枢」，支持 `@dot` 在页面或评论线程中随时召唤复核某条岗位或更新状态；如拥有 Cloud VM，同时同步 `job_hub.db` 与 `USER_SYNC.md`。
- **后台与只读默认**：配置 Routine / Background Task 时，巡检默认保持**只读采集 + 更新 Space 页面**；只有发现新增「明确符合 / 重点亲检」或 72 小时内临期提醒时才主动发消息（Slack / Teams / ChatGPT 通知）。
- **浏览器接管与审批**：云端浏览器遇登录、二次验证、验证码或被站方拦截时，立刻暂停提示用户 **`Take over`**，人工完成后点击 **`Return control`** 交回继续；凡涉及提交表单等状态变更，必经 **Auto-Review Safety Gate** 与用户人工终审。
- **定时指令生成**：`python scripts/setup_schedule.py --data-dir "<DATA_DIR>" --print-agent-prompt --host dots`

### 2. Meta Muse
- 完整 7 步自动接管协议、原生 Space 规格及安全建议详参 [muse-native-integration.md](./muse-native-integration.md) 与 [muse-space-prompt.template.md](../assets/templates/muse-space-prompt.template.md)。
- 核心口令：`Always Ask`、`Take control of the browser`、`Secure Credentials Store`、私有空间 slug `job-radar-hub`（严禁公开发布）。
- **定时指令生成**：`python scripts/setup_schedule.py --data-dir "<DATA_DIR>" --print-agent-prompt --host muse`

### 3. OpenClaw
- **安装**：`npx skills add SuperSweeey/jamel-skills --skill job-radar`（或拷贝至 `skills/job-radar/`）。
- **UI 渲染**：优先使用原生 **`canvas`** 工具动态呈现 6 标签交互卡片与双轴漏斗；若用户希望本地长留存，同时维护 `job_hub.db` 与 `USER_SYNC.md`。
- **Cron vs Heartbeat 最佳实践**：
  - 精确时刻扫网（如 `10:00`、`16:30`）放 **Gateway Cron** 独立记录；
  - 周期检查提醒可放 **`HEARTBEAT.md`** Monitor 任务——**无新增符合/重点亲检/临期告警时严格只输出 `HEARTBEAT_OK` 或 `NO_REPLY`**，避免轰炸 WhatsApp / Telegram / 飞书。
- **浏览器权限**：调用原生类型化 **`browser`** 工具前遵守 `openclaw.json` 中的 `tools.allow` / `tools.deny` 与 tool profile；遇验证码立刻标记 `blocked_captcha`。
- **定时指令生成**：`python scripts/setup_schedule.py --data-dir "<DATA_DIR>" --print-agent-prompt --host openclaw`

### 4. Manus
- **空间载体**：直接构建并部署仅用户私有的 **Manus Cloud Web App**「岗位数据中枢」（6 标签 Bento + 服务端分页）。
- **Scheduled Tasks 2.0 续跑优势**：使用自然语言创建定时任务（如“每天 10:00 和 16:30（Asia/Shanghai）巡检”），**保持在同一个任务线程内续跑**，自动继承历史已报单位、人工锁定备注与上轮 `seen_urls` 增量上下文，不丢历史！
- **浏览器接管**：默认走隔离 **Cloud Browser**；遇强登录墙或反爬挑战时提示切换 **Manus Browser Operator** 插件借用本地已登录标签页（严守不落盘下载、用完关标签红线），提交前强制人工终审。
- **定时指令生成**：`python scripts/setup_schedule.py --data-dir "<DATA_DIR>" --print-agent-prompt --host manus`

### 5. Claude Cowork / Claude Code
- **职责清晰分离**：
  - `SKILL.md` 负责流程 Playbook；
  - **Connectors**（Notion / Google Drive / Slack / 自定义 MCP）负责按用户本人 OAuth 权限读写同步文档（无权限绝不越界）；
  - **Scheduled Tasks**：仅访问云端 Connector 时可关机在云端执行；需要读写本地 `job-radar-data/` 时提醒用户保持桌面端在线。
- **可视化**：Cowork 中直接交付可交互 Artifact 看板或同步至用户 Notion / Drive 私有页，遵循 OS 级权限确认门禁。
- **定时指令生成**：`python scripts/setup_schedule.py --data-dir "<DATA_DIR>" --print-agent-prompt --host claude-cowork`

### 6. 阿里千问 QwenWork / QwenPaw（原 CoPaw）
- **安装**：在千问办公放入 `~/.qwenworkcn/skills/job-radar/SKILL.md`，或在 QwenPaw 工作台挂载本 Skill 目录。
- **定时与多频道推送**：调用原生 Cron Skill（如 `qwenpaw cron create`）绑定固定班次，配合 **Sandbox / Tool Guard / Skill Scanner** 安全边界；通过钉钉、飞书、QQ 等通道推送时只发「新增符合 / 重点亲检 / 72h 临期」精炼摘要，无新增保持静默。
- **定时指令生成**：`python scripts/setup_schedule.py --data-dir "<DATA_DIR>" --print-agent-prompt --host qwenpaw`

### 7. 字节 扣子空间（Coze Space）/ 国内常驻生活 PA
- **扣子空间 / 豆包工作 / 小豆**：导入本 Skill 规则为工作空间技能/知识库，数据存空间数据表与私有网页，挂定时触发器；不要依赖拖拽死板 Workflow，让模型按本 Skill 规则自主规划工具调用。
- **蚂蚁灵光 2.0 / 小红书点点（Dots Studio）/ 腾讯小元 / 美团小美**：统一按 **`Mode P2`** 执行——零脚本零命令行，用自然语言完成 6+1 访谈与官网清单确认，建立平台原生跟踪清单/卡片，利用「持续管事」能力周期盯防新增与截止日期，投递前输出填表卡交用户本人打开官网核验终审。

---

## 四、统一跨 PA 零摩擦启动 5 原则（所有宿主通用）

1. **同一轮主动开口**：下载/读取本 Skill 后绝不停在“已收到/已安装”，立刻自动识别宿主模式并抛出编号配置清单。
2. **先确认再干活**：必须等用户确认「个人画像 + 信息源清单 + 定时时间 + 隐私策略」后，才创建空间与启动首次巡检。
3. **静默守纪律**：日常无新增且无临期/阻塞时不要刷屏打扰；只在有价值增量或需要人工决策/接管时才通知。
4. **L2/L3 硬隔离 + 零编造**：永远不在聊天长记忆、公开空间、配置文件或 Webhook 中保存真实身份证、手机号、邮箱、银行卡或明文密码；无浏览器/被拦截绝不假装已抓。
5. **统一投递安全门禁**：不管哪个平台，遇到登录/验证码/L3 栏位立即交由用户接管浏览器（`Take over` / `Take control`），最终「提交」按钮永远保留人工终审（`Always Ask` / `Auto-Review`）。
6. **1:1 视觉保真复刻（严禁自由发挥）**：创建「岗位数据中枢」空间界面时**必须先读取 `scripts/ui_builder.py` 与 [space-ui-design-spec.md](../assets/templates/space-ui-design-spec.md)**，严格复刻 `#f5f5f7` 浅灰画布、`#0071e3` / `#eef5ff` 苹果柔蓝胶囊、Apple 分段控制导航栏、首页三段式 Bento（2 列待决策网格 + 4 列/4×2 数据概览 + 5:7 重点动态与近 14 日双轴漏斗图）；严禁顶部堆放多行配置大框、严禁单列通栏堆叠或深藏青方角按钮。
