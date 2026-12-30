# Job Radar — 跨 Agent 求职侦测、预筛与岗位数据中枢 Skill

> [!IMPORTANT]
> **给 AI Agent / Meta Muse**：下载或读取本目录后，请**立即阅读 [SKILL.md](./SKILL.md) 并在当前回复中主动开始首次配置引导**（禁止停在“已下载完成”等待用户追问）。Meta Muse 宿主自动进入 `Mode M` 原生空间模式，配置确认后直接建立并固定仅自己可见的私有空间「`岗位数据中枢`」（`job-radar-hub`）。

**Job Radar** 是一个遵循开放 Agent Skills 标准（`agentskills.io`）的可移植 Skill 包。
它不绑定任何特定账号、个人专业或单一 Agent 平台——发给任何人、放进任何主流 AI 编程/办公 Agent 都可以独立运行、每日定时爬取并永久存档。

---

## 核心特性

1. **Meta Muse 原生空间深度融合（零 HTML 一句话接管）**：
   - 发给 **Meta Muse** 后自动切换至 `Mode M`（详参 [MUSE_QUICKSTART.md](./MUSE_QUICKSTART.md) 与 [muse-native-integration.md](./references/muse-native-integration.md)），**直接创建并固定仅本人可见的私有全栈空间「岗位数据中枢」（`job-radar-hub`）**，接入原生后台 Cron、长期记忆与安全云浏览器，无需本地 HTML 或 `.bat` 文件。
2. **从搜岗到投简历完整闭环**：
   - 支持 **L2/L3 分级简历素材库**（`apply-kit/resume_profile.yaml`）与 `hub_cli.py apply-prep` 自动生成单岗定制填表核对稿；
   - 引导 Muse / 浏览器 Agent 安全半自动填表，遇登录、验证码或 L3 隐私字段立即停下请用户接管，**最终提交前强制人工终审（`Always Ask`）**，投完一键转入 `已投递·等通知` 与已报名单位门禁（详参 [resume-and-apply-guide.md](./references/resume-and-apply-guide.md)）。
3. **首次使用全景引导 + 报考倾向主动推荐官网**：
   - 自动探测你的电脑/Agent 支持哪些爬取武器，一步步问清你的专业代码、学历届别、避坑黑名单、梦企亲检赛道与每日定时计划；
   - 默认内置 **9 个公开聚合平台**（国聘网、人社部事业单位平台、24365、公考雷达、DeepAha、SMA-Wiki、**粉笔、中公教育、华图教育**），支持逐项勾选或全自定义；
   - 会根据你的报考倾向与意向城市**主动推荐对应官方招聘网址**（如考银行主动推荐工农中建交邮招及搜索当地城商/农商行，考公推荐国考局与省人事考试网，央国企推荐国网/南网/中石油/中石化），**全部配置经你确认后才开始爬取**。
4. **四阶自适应武器库（T1 → T4）+ 无浏览器/无电脑降级兜底**：
   - **T1 纯程序并发 + SPA 内嵌 JSON 抢救 + RSS + 零依赖附件拆表**（`.xlsx` / `.docx` 无需额外库即可拆表，`.pdf` 支持多引擎与扫描件识别）
   - **T2 开源订阅器 / 搜索引擎 / 可选 L1 代理 / 免登录高鲜度源**（预留 `we-mp-rss`、`XHS-Downloader`、X 免登录降级链）
   - **T3 浏览器渲染补抓**（适配 Antigravity / Muse / Playwright MCP / 本地 Playwright）
   - **T4 本机已登录浏览器**（默认关闭，按需授权，严守不落盘下载与用完关标签红线）
   - **不能操电脑 / 无浏览器 Agent 兜底**：自动切换 4 模式能力分流（`Mode A–D`）——无浏览器时走 **`human_relay.py` 人机接力清单**（用户 30 秒贴正文或传附件即可自动预筛入库）；缺工具时可直接按 [github-tools-catalog.md](./references/github-tools-catalog.md) 或 `python scripts/bootstrap_tools.py --list` 从 GitHub 官方仓库一键下载装配；纯网页对话助手自动切入零脚本模式（[agent-capability-fallback.md](./references/agent-capability-fallback.md)）
5. **两道防呆闸门 + 确定性预筛**：
   - 完整度防呆（分页/加载更多/附件缺失自动升阶）+ 鲜度水位防呆（防旧文冒充新文）
   - 基于 `profile.yaml` 的词边界专业代码匹配 + 「重点赛道绝不静默淘汰」机制 + 已报名单位门禁 + 社媒反广告过滤
6. **永久岗位数据中枢 + 全按钮可点人机共管空间**：
   - 单文件 SQLite（`data/job_hub.db`）+ 历次每日巡检汇总（`reports/shifts/`）+ **实时同步主文档 `USER_SYNC.md`** 全量留存，有据可查；
   - **所有界面按钮均实时可点**：首页待决策卡片、全部岗位 9 态下拉与编辑弹窗、手动登记岗位、已投追踪进度、信息源优先级/启停、待人工复核正文补录均支持零代码即时修改；
   - **3 种零代码同步给 Agent**：双击 `打开岗位中枢.bat`（macOS/Linux：`open-job-radar.command`）直连本地实时同步；或直接双击 `reports/dashboard.html`，支持 Chrome/Edge 一键绑定目录直写 `USER_SYNC.md` / `inbox.json` 或导出同步包发给 Agent；Agent 每次运行 `brief` 与巡检前自动吸收并优先保留人工决策。
   - **支持建空间的个人 Agent（如 Meta Muse 等）**：自动按 [visual-space-blueprint.md](./references/visual-space-blueprint.md) 为你创建私有的全交互 **6 标签「岗位数据中枢」空间**。

---

## 安装到不同 Agent 的方法

直接将整个 `job-radar/` 文件夹复制到对应 Agent 的 Skills 目录即可：

| Agent / 平台 | 推荐放置路径 | 说明 |
| :--- | :--- | :--- |
| **通用标准（Antigravity / Codex 等）** | `<你的工作区>/.agents/skills/job-radar/` | 自动发现，跨团队/多 Agent 共享 |
| **Antigravity 全局** | `~/.gemini/config/skills/job-radar/` | 所有项目通用 |
| **Claude Code** | `~/.claude/skills/job-radar/` 或 `.claude/skills/job-radar/` | 原生识别 `SKILL.md` |
| **Cursor** | `.cursor/skills/job-radar/` | 项目级自动加载 |
| **OpenClaw / Meta Muse** | `skills/job-radar/` 或直接发送 [MUSE_QUICKSTART.md](./MUSE_QUICKSTART.md) 词条 | Muse 自动进入 `Mode M` 并创建私有原生空间 |
| **GitHub 开源合集仓** | `https://github.com/SuperSweeey/jamel-skills/tree/main/job-radar` | 拉取 `job-radar/` 子目录即用 |
| **无自动发现的通用对话 Agent** | 直接把 `SKILL.md` 作为系统提示词或贴入对话 | 按内附 CLI 命令运行 |

---

## 3 分钟快速验证（无需联网）

```bash
# 1. 环境与武器自检
python job-radar/scripts/doctor.py

# 2. 运行全链路离线冒烟自测
python job-radar/tests/test_skill_smoke.py
```

只需对你的 **OpenAI Dots、Meta Muse、Manus、OpenClaw、Claude Cowork、QwenPaw / QwenWork、扣子空间** 等任意 Personal Agent 发这一行即可自动下载并主动开始引导：

```text
下载并启用这个 skill：https://github.com/SuperSweeey/jamel-skills/tree/main/job-radar
```

> - **命令行 / `skills.sh` 生态（OpenClaw / Claude Code / Cowork / Cursor / Codex / Antigravity）**：也可直接运行 `npx skills add SuperSweeey/jamel-skills --skill job-radar`。
> - **全平台一页接入指南**：[PERSONAL_AGENT_QUICKSTART.md](./PERSONAL_AGENT_QUICKSTART.md)（含各主流 PA 原生适配贴士与通用零链接粘贴词条 [personal-agent-space-prompt.template.md](./assets/templates/personal-agent-space-prompt.template.md)）。
> - 若你的 Muse 暂时无法打开 GitHub 链接，请直接改用 [MUSE_QUICKSTART.md](./MUSE_QUICKSTART.md) 方式 B，复制 [muse-space-prompt.template.md](./assets/templates/muse-space-prompt.template.md) 零链接一键搭建。
