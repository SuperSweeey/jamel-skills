# Job Radar 每日定时班次标准指令模板（供支持原生定时的 Agent 使用）

请执行 Job Radar 本班次岗位侦测与归档任务（数据目录：`{{DATA_DIR}}`，Skill 目录：`{{SKILL_DIR}}`）：

1. 先读取实时摘要了解当前已报名单位与近期待决策状态：
   `python "{{SKILL_DIR}}/scripts/hub_cli.py" --data-dir "{{DATA_DIR}}" brief`
2. 运行 Tier 1/Tier 2 并发侦测与附件确定性预筛（请根据当前时间段替换 `--shift`，如 `am` / `pm` / `night`）：
   `python "{{SKILL_DIR}}/scripts/probe_runner.py" --data-dir "{{DATA_DIR}}" --shift {{SHIFT}}`
3. 若产出目录 `{{DATA_DIR}}/reports/queues/` 存在未闭环的 `tier3-*.json` 或 `tier4-*.json`：
   - **严禁偷懒跳过浏览器直接甩给人工！** 若当前宿主拥有云浏览器 / `browser` 工具 / Playwright，**必须逐一打开队列中的每一个网址**，并**逐条点击进入新招聘公告详情页、下载并拆解全部 `.xlsx/.xls/.docx/.pdf` 附件**提取完整专业/学历/届别/截止日期（严禁只扫标题或抽查 1–2 个站点，严禁把抓到的岗位冒充 `手动登记`）；
   - 将真实逐条采集结果写入临时 JSON 并回填：
     `python "{{SKILL_DIR}}/scripts/probe_runner.py" --data-dir "{{DATA_DIR}}" --shift {{SHIFT}} --ingest-queue <result.json>`
   - **仅当宿主确实没有任何浏览器工具、或依次用尽 T1→T2→T3 后仍被真实验证码/登录墙阻断时**，才允许调用规范收口命令写入真实终态并生成待人工复核清单（严禁悬空或假装已扫）：
     `python "{{SKILL_DIR}}/scripts/human_relay.py" --data-dir "{{DATA_DIR}}" close-pending --shift {{SHIFT}}`
4. 执行班次清队硬校验（退出码非 0 严禁宣称成功）：
   `python "{{SKILL_DIR}}/scripts/verify_shift.py" --data-dir "{{DATA_DIR}}" --shift {{SHIFT}}`
5. 按当前宿主运行模式刷新可视化空间 / 归档报告：
   - **Mode P / Mode M（Meta Muse、OpenAI Dots、Manus、OpenClaw、Claude Cowork、QwenPaw、扣子空间等 Personal Agent 原生空间）**：跳过生成桌面 `.html` 文件与本地服务启动命令，直接同步更新私有空间「岗位数据中枢」（`job-radar-hub`）中的 `jobs`、`crawl_ledger`、`shift_reports` 与 `todos_deadlines`；
   - **桌面端 Mode A / B / C**：执行以下脚本生成本班次巡检摘要与全交互静态看板 `reports/dashboard.html`：
     `python "{{SKILL_DIR}}/scripts/render_report.py" --data-dir "{{DATA_DIR}}" --shift {{SHIFT}}`
6. 向用户交付简洁的每日巡检摘要（包含当日采集指标、岗位状态分布与待决策队列；如无新增符合/重点亲检/临期提醒则保持静默或按平台防打扰协议处理，如 OpenClaw 仅回 `HEARTBEAT_OK` / `NO_REPLY`）：
   - **Mode P / Mode M（Personal Agent 原生空间）**：仅附私人空间「岗位数据中枢」查看入口（**严禁输出本地 `dashboard.html` 路径或 `hub_cli.py serve` 命令**）；
   - **桌面端 Mode A / B / C**：附上全交互静态看板路径 `{{DATA_DIR}}/reports/dashboard.html`（以及交互空间启动命令 `python "{{SKILL_DIR}}/scripts/hub_cli.py" --data-dir "{{DATA_DIR}}" serve`）。
