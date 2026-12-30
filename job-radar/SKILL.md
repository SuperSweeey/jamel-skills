---
name: job-radar
description: >-
  Universal recruitment monitoring, native Personal Agent Space integration
  (OpenAI Dots, Meta Muse, OpenClaw, Manus, Claude Cowork, QwenPaw/QwenWork,
  Coze Space, and domestic PAs), four-tier adaptive crawling, deterministic
  attachment parsing, eligibility pre-screening, SQLite job archive, and safe
  human-in-the-loop resume application workflow. Use when configuring job
  tracking, creating a private job hub Space, running daily scans, checking
  deadlines or applied units, or preparing and submitting job applications.
license: MIT
compatibility: Requires Python 3.9+ (stdlib core, zero mandatory deps) for Mode P1/A/B/C; zero-script Mode P2/D works in any consumer PA (Dots, Muse, Coze, Lingguang, etc.) and agentskills.io-compatible hosts.
metadata:
  author: job-radar-community
  version: "1.5.0"
---

# Job Radar · 全平台 Personal Agent 求职侦测、原生空间与安全投递中枢

> [!IMPORTANT]
> **给所有 AI Agent / Personal Agent 的立即执行协议（下载/读取后立刻主动启动，严禁被动等待）**
>
> **严禁**在下载或读取本 Skill 后只回复“已下载完成，请问有什么需要”就停下来等用户催促。你**必须在下载/读取后的同一轮回复中主动推进**：
> 1. **自动识别宿主**：如果你是 **OpenAI Dots、Meta Muse、Manus、OpenClaw、Claude Cowork、QwenPaw / QwenWork、扣子空间（Coze Space）、蚂蚁灵光 2.0、小红书点点** 等原生空间 Personal Agent，立即进入 **`Mode P`（兼容旧称 `Mode M`）**，静默加载 [personal-agents-adapters.md](./references/personal-agents-adapters.md)、[personal-agent-space-prompt.template.md](./assets/templates/personal-agent-space-prompt.template.md)、**[space-ui-design-spec.md](./assets/templates/space-ui-design-spec.md)（建空间必读，1:1 复刻 `scripts/ui_builder.py` Apple HIG 视觉样式与双轴漏斗图，严禁自由发挥）**（Meta Muse 同时参考 [muse-native-integration.md](./references/muse-native-integration.md)）与 [resume-and-apply-guide.md](./references/resume-and-apply-guide.md)（**不交付本地 `.html` / `.bat` / 系统计划任务**）；若为桌面/终端 Coding Agent，先静默运行 `doctor.py --host auto` 检测宿主与可用武器；
> 2. **立刻主动开口提问**：若尚未初始化用户配置（无 `config/profile.yaml` 或无 `job-radar-hub` 空间），**就在本轮回复里直接用简洁清晰的编号清单发起首次配置提问**：① 学历、毕业届别、专业（代码不确定可只写专业名）；② 意向城市、一票否决/例外白名单、重点亲检赛道、已投单位及别名；③ 默认 9 个公开聚合平台勾选与按报考倾向推荐官网；④ 每日巡检频率与时间点；⑤ 可选：是否顺手准备 L2 脱敏简历素材库（提醒**严禁发身份证号、手机号、邮箱、密码等 L3 极密信息**）。并在末尾告知用户：“回复后我会先回显清单给你确认，你确认后我就自动建好私有空间并开始巡检。”

本 Skill 将「**全平台 Personal Agent 原生空间融合** + 四阶自适应武器库侦测 + 附件确定性拆表 + 个人条件预筛 + 永久岗位数据中枢 + **安全简历定制与半自动投递闭环**」封装为跨平台、跨 Agent 通用工作流。

> **路径约定**：记本 `SKILL.md` 所在目录为 `SKILL_DIR`；用户运行时数据目录默认为当前工作区 `./job-radar-data`（若用户指定或设置了环境变量 `JOB_RADAR_HOME`，优先使用它，下文统称 `DATA_DIR`）。所有私有配置与历史数据库均存放在 `DATA_DIR`，升级本 Skill 绝不覆盖用户数据。
> **快速接入入口**：全平台 Personal Agent 见 [PERSONAL_AGENT_QUICKSTART.md](./PERSONAL_AGENT_QUICKSTART.md)｜Meta Muse 专篇见 [MUSE_QUICKSTART.md](./MUSE_QUICKSTART.md)。

---

## §0 · Agent 能力自检与 5 模式自动分流（必先执行）

启动任务前，先判断当前宿主具备哪些工具权限，再进入对应模式（详情见 [personal-agents-adapters.md](./references/personal-agents-adapters.md)、[muse-native-integration.md](./references/muse-native-integration.md) 与 [agent-capability-fallback.md](./references/agent-capability-fallback.md)）：

| 模式 | 你的当前权限特征 | 执行策略 |
| :--- | :--- | :--- |
| **Mode P（Personal Agent 原生空间宿主，兼容旧称 Mode M）** | 支持常驻 Space/Canvas/Web App、后台 Cron/Routine/Scheduled Tasks 2.0/HEARTBEAT、安全云浏览器与多 IM 通道（如 **OpenAI Dots、Meta Muse、Manus、OpenClaw、Claude Cowork、QwenPaw/QwenWork、扣子空间、蚂蚁灵光/小红书点点**） | **禁止交付本地 `.html` / `.bat` / 系统 crontab**！按 [personal-agents-adapters.md](./references/personal-agents-adapters.md) 创建并固定私有空间「`岗位数据中枢`」（`job-radar-hub`），配合原生静默定时（OpenClaw 无新增回 `HEARTBEAT_OK`/`NO_REPLY`）与人工终审安全网申 |
| **Mode A（桌面/全能）** | 可跑 Python + 可联网 + 有浏览器/MCP + 可设定时 | 按下方 §1–§4 全流程自动化执行，交付全交互 `dashboard.html` 与 `hub_web.py` |
| **Mode B（有终端·无浏览器）** | 可跑 Python，但**无浏览器、不能操作桌面**（如默认 Claude Code / Codex / Cursor / Gemini CLI） | T1 内嵌 SPA JSON 抢救 + 可选 L1 代理 + 宿主 `WebSearch` 反查 + **`human_relay.py` 安全收口与人机接力**；投简历生成填表卡 `fill-<job_key>.md` |
| **Mode C（终端断网/受限沙箱）** | 可跑 Python，但 Shell 无外网或无定时，宿主自身带 `WebFetch`/`WebSearch` | 用宿主联网工具取回正文，喂给 `human_relay.py ingest-text` 入本地库、预筛、刷新 `dashboard.html`；定时改用 GitHub Actions 或手动触发 |
| **Mode D（纯对话·无电脑/无脚本）** | **不能执行 Python、不能写本地文件、不能操浏览器**（网页版对话助手） | **跳过所有终端命令**，直接按 [agent-capability-fallback.md](./references/agent-capability-fallback.md) 的「纯对话零脚本协议」引导生成《个人求职配置卡》、逐源核查并交付可追加归档表/HTML Artifact |

---

## §0.5 · 前端直接复用与 Apple HIG 视觉铁律（直接执行，严禁自行重写改丑）

1. **第一优先：能复用必须直接复用本仓库代码，严禁重写 HTML/CSS！**
   - 凡宿主支持托管/预览 HTML 或运行 Python，直接调用 `scripts/ui_builder.py` 产出原版 6 标签全交互前端（**不要另写一套简陋后台**）：
     - 导出完整 6 标签全交互空间 HTML（存在 `job_hub.db` 时自动预填充实时数据）：
       `python "<SKILL_DIR>/scripts/ui_builder.py" export-space --data-dir "<DATA_DIR>" --mode live --out "<SPACE_DIR>/index.html"`
       （也可直接运行 `hub_web.py` 或 `render_report.py`）；
     - 若平台 Space 强制使用 React / JSX / Vue 组件框架，直接导出原版 CSS 引入并保持全部类名与 `build_funnel_svg()` 双轴 SVG 算法不变，只把数据读写绑定至平台原生后端：
       `python "<SKILL_DIR>/scripts/ui_builder.py" export-css --out "<SPACE_DIR>/job-radar.css"`
2. **第二优先：纯零脚本 `Mode P2`（无法运行任何脚本时）必须严格遵守以下内联视觉规格（无需外跳即可照做）**：
   - **Token**：页面底色 `#f5f5f7`、一级白卡 `#ffffff`（`border-radius: 18px`、`border: 1px solid rgba(0,0,0,.065)`）、二级柔白卡 `#fafafa`（`border-radius: 14px`）、主色苹果蓝 `#0071e3` / 柔蓝底 `#eef5ff`、主字 `#1d1d1f` / 次字 `#6e6e73` / 灰注 `#86868b`、全部按钮/徽标/标签一律全圆角 `border-radius: 999px`、数字加 `tabular-nums`。
   - **顶栏**：单行毛玻璃（`backdrop-filter: blur(20px)`）+ 左 `Job Radar · 岗位数据中枢` + 中 **Apple 分段胶囊轨道**（浅灰底 `rgba(118,118,128,.12)`，当前页白底悬浮胶囊）+ 右同步圆点胶囊与苹果蓝 `#0071e3` `+ 登记`。
   - **首页必须同屏包含三段 Bento**：
     1. 区块 1「待决策队列」：桌面端强制 **`grid-template-columns: repeat(2, minmax(0, 1fr))` 2 列等宽网格**；底部左柔蓝胶囊 `意向投递`（`#eef5ff` / `#0071e3`）+ 白底细边 `标记已投` + 幽灵 `暂不报考`/`编辑`，右 `查看原文 ↗`；
     2. 区块 2「数据概览」：上半 **4 列当日采集指标**（竖细线分隔 `30px` 数字）+ 下半 **4×2 扁平可点击岗位状态分布**；
     3. 区块 3 底部 **5:7 双栏 Bento**（`5fr` 左「重点动态与临期提醒」+ `7fr` 右「近 14 日采集与筛选漏斗」左右双 Y 轴 SVG 图）。
   - **5 条视觉禁止项（违反即视为不合格）**：① 严禁首页顶部放多行「巡检配置」大框（仅留 1 行淡灰小字，配置收进 Tab 4/Tab 6）；② 严禁桌面端将「待决策队列」排成单列通栏堆叠；③ 严禁省略「数据概览」或底部 5:7「重点动态 + 双轴漏斗」；④ 严禁使用深藏青方角按钮（如 `#1e293b`、`6px` 圆角）或卡片左侧粗红竖条装饰；⑤ 严禁把顶部 6 标签画成 6 个独立方框按钮。

---

## 一、首次使用引导（检测到 `DATA_DIR/config/profile.yaml` 不存在时必做）

1. **先做武器环境体检**（Mode A/B/C 运行；向用户坦诚说明当前宿主真正能用 T1–T4 哪几阶，绝不推荐当前环境跑不起来的功能）：
   `python "<SKILL_DIR>/scripts/doctor.py" --data-dir "<DATA_DIR>" --json`
   - 若用户缺少浏览器、PDF 解析、OCR 或公众号/小红书订阅器，立即结合 [github-tools-catalog.md](./references/github-tools-catalog.md) 或运行 `python "<SKILL_DIR>/scripts/bootstrap_tools.py" --list` 给出对应的 **GitHub 官方仓库地址与下载命令**，让用户自行下载或在用户明确确认后通过 `bootstrap_tools.py --bundle <lite|browser_python|...> --install-pip --yes` 补装 Python 工具。
2. **开展 6 大板块完整访谈**（详见 [onboarding-guide.md](./references/onboarding-guide.md)），逐项问清并确认：
   - ① **个人画像与专业边界**：学历、毕业届别（或社招年限）、专业名称与学科代码（用户不知代码时由 Agent 查 [screening-rules-guide.md](./references/screening-rules-guide.md) 补全并让用户确认）、政治面貌、关键证书；
   - ② **筛选红线与重点亲检赛道**：意向城市、类别一票否决（实习/销售/外包等）与例外白名单、**是否启用「重点赛道绝不静默淘汰（`inspect_never_drop`）」**、已报名单位及别名；
   - ③ **信息源推荐与自定义网址（先配齐确认，再启动工作！）**：
     - 展示 9 个默认公开聚合平台（含国聘网、人社部事业单位平台、24365、公考雷达、DeepAha、SMA-Wiki、**粉笔、中公教育、华图教育**）供用户勾选启用或选空白包；
     - **按用户报考倾向主动推荐官网**：根据用户意向行业/赛道与目标城市，运行 `python "<SKILL_DIR>/scripts/hub_cli.py" source recommend --tracks "<如银行,考公>" --cities "<如北京,杭州>"`，**并在宿主支持联网时按输出的 `proactive_search_queries` 主动搜索细分官方招聘网址**（如考银行就主动查工农中建交邮招及当地城商行/农商行官网）；
     - 请用户自由补充/删减自己的自定义网址、RSS 或关键词。
   - ④ **四阶武器选择**：结合宿主模式与 `doctor.py` 结果说明 T1–T4 各自能力（[weapons-playbook.md](./references/weapons-playbook.md)），让用户拍板开启哪些（T4 默认关闭，无桌面权限直接跳过）；
   - ⑤ **每日定时频率与时间点**：问清频率（每天 / 每 N 天 / 仅工作日 / 仅手动）与每天几点执行（如 `10:00` 与 `16:30`）；
   - ⑥ **可视化空间、人机共管与通知偏好**：
     - **若宿主是 Personal Agent（Mode P / 兼容 Mode M，如 OpenAI Dots / Meta Muse / Manus / OpenClaw / Claude Cowork / QwenPaw / 扣子空间）**：**不要交付本地 `dashboard.html` 或 `.bat` 启动器**！直接按 [personal-agents-adapters.md](./references/personal-agents-adapters.md)、[personal-agent-space-prompt.template.md](./assets/templates/personal-agent-space-prompt.template.md) 与 **[space-ui-design-spec.md](./assets/templates/space-ui-design-spec.md)（强制 1:1 复刻 `scripts/ui_builder.py` CSS Token、毛玻璃分段导航、2 列待决策网格、4 列+4×2 数据概览及 5:7 双轴漏斗图，严禁改成单列堆叠或顶部巡检配置大卡片）**（Meta Muse 可配合 [muse-native-integration.md](./references/muse-native-integration.md)）创建并固定仅本人私有的原生空间「**岗位数据中枢**」（slug: `job-radar-hub`），接入原生静默定时与长期记忆；
     - 其他桌面/CLI 环境默认每次爬完刷新全交互 `reports/dashboard.html`（内置目录直写绑定与导出同步包），并提示用户可直接双击 `DATA_DIR/打开岗位中枢.bat`（macOS/Linux 双击 `open-job-radar.command`）零代码开启实时交互同步；同时询问是否需要 Webhook 推送。
   - ⑦ **简历与网申资料包（可选，用于后续投简历闭环）**：
     - 询问用户是否顺手初始化 **L2 脱敏简历素材库**（`DATA_DIR/apply-kit/resume_profile.yaml`：教育、实习/项目、技能证书、开放题底稿，详参 [resume-and-apply-guide.md](./references/resume-and-apply-guide.md)）；**严禁让用户在聊天里直接粘贴身份证号、手机号、密码等 L3 极密信息**。
3. **确认门禁 → 落盘初始化 → 建空间与定时**：
   - **硬门禁**：先用简表回显「个人条件 + 已勾选/推荐/自定义全部信息源 + 武器阶次 + 定时时间」，**等用户回复确认后才可写入配置并启动首次爬取**；
   - 将回答整理为 JSON 后运行：`python "<SKILL_DIR>/scripts/init_workspace.py" --data-dir "<DATA_DIR>" --from-json "<answers.json>"`
   - 按需创建私人可视化空间（或刷新静态看板），并按 [scheduling-adapters.md](./references/scheduling-adapters.md) 注册定时任务（`setup_schedule.py --print-agent-prompt` / `--apply` / GitHub Actions 模板）。

---

## 二、日常查询、人机共管同步与修改状态（开口先读活库）

1. **任何时候用户询问岗位、已报名单位、待办截止或历史记录**，第一步必须先读紧凑摘要（≤ 6 KB，会自动吸收 `co-manage/inbox.json` 离线操作并列出待确认的用户改动）：
   `python "<SKILL_DIR>/scripts/hub_cli.py" --data-dir "<DATA_DIR>" brief`
   - 若 `brief.co_manage.unacked_human_actions > 0`，必须先阅读 `DATA_DIR/USER_SYNC.md` 对齐用户的最新决策、备注、已投进度与信息源启停（**人工锁定状态拥有最高优先级，绝不覆盖**），对齐完毕后执行：
     `python "<SKILL_DIR>/scripts/hub_cli.py" --data-dir "<DATA_DIR>" sync-ack`
2. 需要翻页明细或检索历史档案时，使用服务端真分页或全文检索（禁止一次拉全表撑爆上下文）：
   - `python "<SKILL_DIR>/scripts/hub_cli.py" --data-dir "<DATA_DIR>" list --table jobs --limit 20 --offset 0`
   - `python "<SKILL_DIR>/scripts/hub_cli.py" --data-dir "<DATA_DIR>" search "<关键词>"`
3. **用户想添加新网址 / RSS / 关键词时**，先试探特征再登记：
   - `python "<SKILL_DIR>/scripts/hub_cli.py" --data-dir "<DATA_DIR>" source probe "<URL>"`
   - `python "<SKILL_DIR>/scripts/hub_cli.py" --data-dir "<DATA_DIR>" source add --name "<名称>" --url "<URL>" --tier top1`
   - 若遇到现有武器打不开的新站点，先查阅 [weapons-self-extension.md](./references/weapons-self-extension.md) 遵守 5 铁律，勿造平行框架。
4. **记录决策、编辑属性或登记已报名单位**（自动写入状态审计表、更新 `USER_SYNC.md` 并开启防重复门禁；9 个闭合状态枚举为 `待我决策` / `待投递` / `已投递·等通知` / `笔试面试中` / `已通过` / `未通过·已结束` / `不报考` / `待核实` / `已报追踪`）：
   - `python "<SKILL_DIR>/scripts/hub_cli.py" --data-dir "<DATA_DIR>" decide <job_key> --decision "已决策·报"`
   - `python "<SKILL_DIR>/scripts/hub_cli.py" --data-dir "<DATA_DIR>" update-job <job_key> --status "待投递" --note "本周五网申"`
   - `python "<SKILL_DIR>/scripts/hub_cli.py" --data-dir "<DATA_DIR>" apply "<单位名>" --aliases "简称A,简称B"`
   - 若用户直接把离线浏览器导出的 `inbox.json` 发来，执行：`python "<SKILL_DIR>/scripts/hub_cli.py" --data-dir "<DATA_DIR>" sync-in --file "<inbox.json>"`

---

## 三、每日班次侦测主流程（6 步标准流水线 + 严禁偷懒 4 条铁律）

> [!CAUTION]
> **逐源深挖与严禁偷懒硬约束（必读！违反即视为本班次失败）**
> 1. **逐个信息源遍历，绝不抽查**：启用了 N 个信息源，就必须逐一打开核查全部 N 个；严禁只扫 1–2 个或靠泛泛搜索凑数就收工。
> 2. **用尽本宿主武器库，严禁提前甩锅给「待人工复核」**：凡宿主自带云浏览器、`browser` 工具或 Playwright（如 Meta Muse、OpenAI Dots、Manus、OpenClaw、QwenWork、Antigravity），当 T1 产出 `tier3-*.json` 队列后，**必须亲自调用浏览器逐个打开队列中的每个 URL 并通过 `--ingest-queue` 回填**；**严禁跳过自己的浏览器直接运行 `human_relay.py close-pending` 把所有源整批丢给用户人工复核！**
> 3. **逐条点开公告详情页并拆解全部附件**：发现新招聘公告后，**严禁只扫标题就跳过或下结论**！必须逐条点击进入详情页读取完整专业/学历/届别/政治面貌/截止日期/官网直链；凡带 `.xlsx`/`.xls`/`.docx`/`.pdf` 职位表附件，必须逐份下载并用 `attach_extract.py` + `pre_screen.py`（或浏览器展开）逐行拆表预筛。
> 4. **如实标注来源与阻断证据**：从真实信息源抓到的岗位严禁冒充 `手动登记`；只有**依次用尽 T1→T2→T3 后**仍被真实验证码（`blocked_captcha`）或登录墙（`blocked_login`）挡住且写明武器阶次与卡点证据的源，才允许进入「待人工复核」。

1. **读活库对齐状态**：运行 `hub_cli.py brief`。
2. **执行 T1/T2 并发侦测 + SPA 内嵌 JSON 抢救 + 附件拆表 + 确定性预筛**：
   `python "<SKILL_DIR>/scripts/probe_runner.py" --data-dir "<DATA_DIR>" --shift <am|pm|night|manual>`
3. **消费待升阶队列（含无浏览器接力降级链）**：
   检查 `DATA_DIR/reports/queues/tier3-<date>-<shift>.json` 与 `tier4-<date>-<shift>.json`：
   - **Mode A（有浏览器）**：Antigravity 派 `browser` subagent；Meta Muse 调云浏览器/授权本机浏览器；带 Playwright MCP 的 Agent 直接调用；纯命令行已装 Playwright 运行 `scripts/adapters/tier3_playwright.py`；消费完统一调用 `probe_runner.py --data-dir "<DATA_DIR>" --shift <shift> --ingest-queue "<result.json>"`；
   - **Mode B / C（无浏览器 / 受限沙箱）**：
     1. 若宿主有 `WebSearch` / `WebFetch`，先对队列重点链接检索官方转载或拉取正文，调用 `human_relay.py ingest-text` 补录；同时可提示用户参考 [github-tools-catalog.md](./references/github-tools-catalog.md) 下载挂载 `playwright-mcp` / `playwright` 补齐浏览器能力；
     2. 仍无法自动获取的条目，**严禁悬空或造假**！立即执行安全收口：
        `python "<SKILL_DIR>/scripts/human_relay.py" --data-dir "<DATA_DIR>" close-pending --shift <shift>`
        该步会如实写入 `blocked_no_browser` / `disabled` 终态，并产出待人工接力清单 `reports/human-relay-<date>-<shift>.md`；
     3. 当用户后续把阻塞网页的正文或 `.xlsx/.pdf` 附件贴回时，调用 `human_relay.py ingest-text` 或 `human_relay.py ingest-attach` 自动拆表预筛入库并刷新看板。
4. **清队硬校验（退出码非 0 严禁宣布本班成功）**：
   `python "<SKILL_DIR>/scripts/verify_shift.py" --data-dir "<DATA_DIR>" --shift <shift>`
5. **生成永久归档汇总与全交互静态看板**：
   `python "<SKILL_DIR>/scripts/render_report.py" --data-dir "<DATA_DIR>" --shift <shift>`
6. **向用户交付结果并展示全交互静态看板**：
   - 简报所有数字**必须完全引用** `render_report.py` 输出，列出新增「明确符合」与「重点亲检」岗位（附专业原文与链接），如实点名阻塞源与人工接力链接（如有）；
   - 明确给出全交互静态看板路径 **`DATA_DIR/reports/dashboard.html`**（看板内置「待人工复核」标签页，可直接点开并显示）；若在允许运行本地服务的环境，可提示用 `python "<SKILL_DIR>/scripts/hub_cli.py" --data-dir "<DATA_DIR>" serve` 开启交互网页点选决策。
7. **独立质检与隐私复核脚本（按需随时运行，不属于 `hub_cli.py` 子命令）**：
   - 数据完整性与状态不变量校验：`python "<SKILL_DIR>/scripts/check_integrity.py" --data-dir "<DATA_DIR>"`
   - 工作区 L3 极密隐私扫描：`python "<SKILL_DIR>/scripts/privacy_guard.py" scan --data-dir "<DATA_DIR>"`

---

## 四、意向岗位投简历与安全网申闭环（从搜岗到已投追踪）

当用户在空间/看板把岗位标为 **`意向投递（待投递）`**，或直接对 Agent/Muse 说「帮我投简历 / 准备投这个岗位」时，按 [resume-and-apply-guide.md](./references/resume-and-apply-guide.md) 执行 5 步安全闭环：

1. **分级准备资料（L2 vs L3 严隔离）**：引导用户补充脱敏素材至 `DATA_DIR/apply-kit/resume_profile.yaml`（过 `privacy_guard.py` 校验）；真实姓名、身份证号、手机号、住址、密码、证件照等 **L3 极密字段**严禁写入配置/Git/聊天记录，Meta Muse 统一走 **`Secure Credentials Store`** 与现场 **`Take control of the browser`**。
2. **检查待投队列与生成单岗填表包**：
   - 查看队列：`python "<SKILL_DIR>/scripts/hub_cli.py" --data-dir "<DATA_DIR>" apply-prep`
   - 生成填表核对稿：`python "<SKILL_DIR>/scripts/hub_cli.py" --data-dir "<DATA_DIR>" apply-prep <job_key>`（自动核查 `expired_warning`、`already_applied_warning`，产出 `apply-kit/drafts/fill-<job_key>.md` 与可直接发给 Muse 的 `muse_apply_prompt`）。
3. **安全半自动网申（有浏览器 / Muse）**：核对官方 `source_url` 域名后打开填表 → 仅填 L2 素材与授权附件 → 遇登录、短信/图形验证码或 L3 极密栏立即暂停请用户 **`Take control of the browser`** 接管 → **提交前强制人工终审（`Always Ask`，严禁擅自点击最终提交）**。
4. **无浏览器降级（Mode B / C / D）**：交付 `fill-<job_key>.md` 或结构化可复制填表卡，用户 3 分钟自行填报完成。
5. **投后自动闭环**：用户确认提交成功后，立即执行 `hub_cli.py apply "<单位名>" --job-key <job_key> --aliases "<别名>"`，自动转 **`已投递·等通知`**、激活已报名单位门禁、记入 `todos_deadlines` 并刷新空间/看板。

---

## 五、不可逾越的 7 条红线

1. **零编造**：严禁编造任何岗位、专业要求、截止日期或扫描计数；未拆完附件或被登录墙/无浏览器阻断必须实报待核实与接力清单。
2. **不越权破防**：遇到验证码、人机校验或平台私有签名拦截时，立刻停止并标为 `blocked_captcha`，**严禁尝试破解或绕过**。
3. **隐私隔离**：身份证号、手机号、账号密码、Cookie、API Key 严禁写入 `profile.yaml`、`resume_profile.yaml` 或传给外部工具（详参 [privacy-and-compliance.md](./references/privacy-and-compliance.md)）。
4. **重点亲检不静默淘汰**：命中 `inspect_never_drop` 的岗位永远保留原文与链接送用户亲检。
5. **已报名单位门禁**：已报名单位及其别名不再重复推新报名，只追踪笔试/面试/准考证/成绩动态。
6. **提交前人工终审与零经历造假**：协助投简历时**严禁擅自点击最终提交按钮**（必须经用户终审或 `Always Ask` 放行），**严禁虚构任何学历、经历、成绩或证书**。
7. **逐源深挖、用尽武器、禁止偷懒与代码优先复用**：构建空间优先直接复用 `scripts/ui_builder.py`（`export-space` / `export-css`），严禁重写改丑；每日侦测必须逐个信息源、逐条点开公告详情与附件并用尽宿主自带浏览器/搜索武器，严禁未尝试浏览器就直接整批甩入「待人工复核」。
