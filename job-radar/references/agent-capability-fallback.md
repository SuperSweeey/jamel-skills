# 跨 Agent 能力分流与无电脑 / 无浏览器降级方案

不同用户的 AI Agent 权限差距很大。为确保 **Job Radar 在任何 Agent 里都能跑通、不卡死、不编造**，Agent 在开始任务前必须先完成自我能力判定，并进入对应的运行模式（Mode P/M + Mode A–D）。

---

## 一、5 种运行模式自动判定表

| 运行模式 | 你当前的工具权限 | 典型宿主举例 | 执行路径 |
| :--- | :--- | :--- | :--- |
| **Mode P · 原生可视化空间型（兼容旧称 Mode M）** | 支持持久化全栈 Space/Canvas/Web App、安全云浏览器、`Always Ask`/`Auto-Review`、原生定时（Cron/Routine/Scheduled Tasks 2.0/HEARTBEAT） | **OpenAI Dots、Meta Muse、Manus、OpenClaw、Claude Cowork、QwenPaw/QwenWork、扣子空间、蚂蚁灵光、小红书点点**（详参 [personal-agents-adapters.md](./personal-agents-adapters.md)） | 直接构建私有空间「岗位数据中枢」（`job-radar-hub`）+ 原生静默定时 + 安全网申闭环（**严禁交付本地静态 `dashboard.html`、`.bat`/`.command` 或 OS 定时**） |
| **Mode A · 桌面全能型** | 可跑 Python/Shell + 可联网 + 有浏览器/MCP + 可设定时（无原生消费级 Space） | Antigravity、配齐 MCP 的桌面 Coding Agent | 全量 T1→T4 流水线 + SQLite + 静态 `dashboard.html` / 本地 `hub_web.py` + 原生/OS 定时 |
| **Mode B · 有终端、无浏览器** | 可跑 Python/Shell + 可读写工作区，但**没有浏览器工具、不能操作桌面** | 默认 Claude Code、Codex、Gemini CLI、Cursor | T1 并发 + 内置 SPA JSON 抢救 + 可选 L1 代理 + 宿主 `WebSearch` 反查 + **`human_relay.py` 安全闭合队列 & 人机接力** |
| **Mode C · 终端断网 / 受限沙箱** | 可跑 Python/Shell + 读写文件，但命令行无外网（宿主自身带 `WebFetch` / `WebSearch`）或无后台权限 | 断网容器、严格沙箱 CLI Agent | 宿主先用 `WebFetch` / `WebSearch` 拉取公告正文，再调用 `human_relay.py ingest-text` 喂入本地确定性预筛、SQLite 归档与静态 `dashboard.html` |
| **Mode D · 纯对话、无电脑/无脚本权限** | **不能执行任何终端命令、不能写本地文件、不能操作浏览器** | 网页版 ChatGPT / Claude / DeepSeek / Kimi / 豆包 | **完全跳过 Python 命令**，启用下方「纯对话零脚本协议」，照样完成配置、联网/贴文严核与可保存归档表 |

---

## 二、Mode B / C（无浏览器或断网终端）详细执行协议

当 `probe_runner.py` 吐出 `tier3-*.json` 或 `tier4-*.json`，而当前宿主没有任何浏览器或未授权操作桌面时，按下面 4 步处理：

1. **先走无浏览器抢救链**
   - `probe_runner.py` 已在 T1 自动尝试从网页源码的 `__NEXT_DATA__` / `JSON-LD` / `__INITIAL_STATE__` 提取结构化岗位链接（`T1-SPA-JSON`）；
   - 如用户想自行补齐浏览器、动态爬虫、OCR 或公众号订阅工具，可随时查阅 [github-tools-catalog.md](./github-tools-catalog.md) 或运行 `python "<SKILL_DIR>/scripts/bootstrap_tools.py" --list` 从 GitHub 官方仓库自行下载；
   - 如用户在 `weapons.yaml` 配置了 `public_reader_prefix`，自动尝试只读公开代理（`T2-reader`，严禁传任何 Cookie 或个人参数）；
   - 如宿主拥有 `WebSearch` / `WebFetch` 工具，Agent 对阻塞的重点机构搜索 `site:<域名> 招聘 2027` 获取转载或直达正文，并用 `human_relay.py ingest-text` 入库。
2. **绝不假装扫过，使用 `human_relay.py close-pending` 规范收口**
   ```bash
   python "<SKILL_DIR>/scripts/human_relay.py" --data-dir "<DATA_DIR>" close-pending --shift <shift>
   ```
   该命令会把未消化的队列写回诚实终态（`blocked_no_browser` / `disabled`），让 `verify_shift.py` 正常通过，同时生成清晰的 **`reports/human-relay-<date>-<shift>.md`** 并同步到 `dashboard.html` 的「待人工复核」标签页。
3. **30 秒人机接力闭环**
   - 用户在自己手机或电脑点开接力清单里的链接，把网页正文复制贴给 Agent（或把网页里的 `.xlsx/.docx/.pdf` 附件发给 Agent）；
   - Agent 立即执行：
     - 贴正文：`python "<SKILL_DIR>/scripts/human_relay.py" --data-dir "<DATA_DIR>" ingest-text --source-key <key> --url "<url>" --text-file <tmp.txt>`
     - 传附件：`python "<SKILL_DIR>/scripts/human_relay.py" --data-dir "<DATA_DIR>" ingest-attach --source-key <key> --file "<附件路径>"`
   - 脚本自动拆表预筛、过已报名门禁、写 SQLite 并刷新 `dashboard.html`。
4. **若当前 Agent 无法注册系统定时**
   - 告知用户用浏览器开 GitHub 私有仓启用 `assets/templates/github-actions-daily.yml` 实现云端每日自动爬取，或在终端自行运行一次 `python scripts/setup_schedule.py --apply`。

---

## 三、Mode D（纯对话 / 无电脑权限 Agent）零脚本完整方案

如果宿主环境既不能运行 Python、也不能读写本地磁盘文件，Agent **绝不要输出终端命令让普通用户头大**，而是直接按以下流程服务用户：

### 1. 首次引导 → 生成便携《个人求职配置卡》
- 依然问清 6 板块问题（专业与代码、学历届别、避坑黑名单、重点亲检赛道、关注网址、已报名单位），但去掉“本地路径/T4 桌面控制”等无意义选项；
- 输出一段整洁的 **`[JOB-RADAR-PROFILE]` YAML 配置卡**，告诉用户：*“请保存这段配置卡，以后每次新开对话或发给别的 AI 时直接贴上它，就能接续全部标准。”*

### 2. 每日侦测（联网 vs 无联网）
- **宿主带联网检索时**：按用户清单逐源执行 `site:<官网域名> 招聘` 检索，**严守零编造铁律**：拿不到正文或卡在登录墙的链接，如实列进「待你顺手点开清单」，绝不拿“大概符合”糊弄。
- **宿主无联网时**：提示用户直接把今天想看的招聘公告文本粘贴过来，或把下载好的岗位表 `.xlsx/.pdf` 上传到对话框。

### 3. 确定性四维核查与「重点亲检」规则（大模型手工执行版）
逐岗核查并输出固定字段：**专业（严格词边界，含「等相关」标待致电确认）/ 学历 / 届别 / 截止时间 / 类别一票否决 / 已报名单位门禁 / 重点赛道亲检**。

### 4. 零文件系统下的归档与可视化交付
- 每次回答末尾输出一段**可增量追加的 Markdown 归档表格**（包含 `日期 | 单位 | 岗位 | 判定 | 状态 | 专业原文 | 截止 | 链接`），方便用户直接复制到飞书/Notion/本地笔记里永久留痕；
- 若当前对话平台支持直接预览 HTML / Artifacts（例如 Claude Artifacts、Gemini Canvas 等），直接按单文件模板生成一个**内嵌当次岗位表格的交互式 HTML 预览页**供用户下载保存。
