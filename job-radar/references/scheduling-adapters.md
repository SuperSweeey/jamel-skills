# 跨 Agent 与跨系统每日定时调度指南

Job Radar 支持三种每日自动执行模式，用户可在首次引导时按自己的设备与 Agent 习惯自由选择或随时切换。

---

## 模式 A：Agent 原生定时（体验最全：自动跑 T1–T4 + LLM 复核 + 对话推送）

适合本身带定时/自动化引擎的 Agent：
- **Antigravity**：使用 `/automation` 或 `schedule` 工具，读取 `assets/templates/shift-prompt.template.md` 填入用户的 `SKILL_DIR`、`DATA_DIR` 和每日时间点（如每天 `10:00` 与 `16:30`）注册定时任务。
- **OpenAI Dots / Meta Muse / Manus / OpenClaw / Claude Cowork / QwenPaw / 扣子空间**：直接使用 `python scripts/setup_schedule.py --data-dir "<DATA_DIR>" --print-agent-prompt --host <dots|muse|openclaw|manus|claude-cowork|qwenpaw|coze>` 生成各平台专属静默定时指令（均遵循 **Mode P / Mode M 分支**：直接刷新私有空间，不输出本地 `dashboard.html` 路径或 `hub_cli.py serve` 命令；OpenClaw 心跳无新增时仅回复 `HEARTBEAT_OK` / `NO_REPLY`）。

---

## 模式 B：本机操作系统定时 + 随时对话接力（最通用，不挑 Agent）

适合 **Claude Code、OpenAI Codex、Cursor、Windsurf、Gemini CLI** 或任何没有常驻后台定时的桌面环境。

1. 先确认 `<DATA_DIR>/config/schedule.yaml` 里的 `mode`（`daily` / `every_n_days` / `weekdays`）、`times`（如 `["10:00", "16:30"]`）和可选 `webhook`。
2. 预览本机定时生成结果（安全试跑，不改系统）：
   ```bash
   python scripts/setup_schedule.py --data-dir ./job-radar-data --dry-run
   ```
3. 正式写入系统定时（Windows 生成 `.bat` + `schtasks`；macOS 生成 `launchd` plist；Linux 生成 `crontab` 条目）：
   ```bash
   python scripts/setup_schedule.py --data-dir ./job-radar-data --apply
   ```
4. 本机定时每次自动完成（由 `setup_schedule.py` 生成的命令链按顺序执行并保留非 0 退出码）：
   - 运行 `probe_runner.py`（T1/T2 并发扫网 + 拆附件 + 确定性预筛）
   - 运行 `verify_shift.py` 与 `render_report.py` 刷新永久归档汇总和全交互静态看板 `reports/dashboard.html`（最终保留 `probe_runner.py`/`verify_shift.py` 失败退出码）
   - 如需在无浏览器环境下自动补抓 T3 或推送 Webhook，可另行在任务脚本/CI 中追加可选独立适配器 `scripts/adapters/tier3_playwright.py` 与 `scripts/adapters/notify_webhook.py`
5. 用户回到任意 Agent 里只需说一句“看看今天爬到了什么”或“帮我把队列里待核实的链接用浏览器补查一下”，Agent 通过 `hub_cli.py brief` 即可无缝接力。

---

## 模式 C：GitHub Actions 云端零开机（可选）

适合电脑经常关机的用户。将 `assets/templates/github-actions-daily.yml` 放入私有仓库 `.github/workflows/`，仅提交脱敏后的 `config/` 目录，即可由 GitHub 免费 Runner 每天定时拉取公开招聘页并推送结果或存为 Artifact。
