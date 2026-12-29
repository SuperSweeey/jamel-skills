# 便携式岗位数据中枢 Schema 与存档规范（Data Hub）

Job Radar 使用单文件 SQLite 数据库（`<DATA_DIR>/data/job_hub.db`）和永久归档目录（`<DATA_DIR>/reports/`）实现**全量历史留存、随时可追溯、零外置数据库安装**。

---

## 一、8 张核心表结构（Contract-First）

1. **`sources`（信息源总表）**：记录每条网站、聚合平台、RSS 或关键词源的 `source_key`、`name`、`platform`、`source_type`、`priority_tier`、`entry_url`、`search_query`、`preferred_weapons_json`、`active`、`last_attempt_at`、`last_success_at`、`last_status`、`consecutive_failures`、`last_evidence`、`last_error`、`note`、`updated_at`。
2. **`jobs`（岗位主表）**：记录每个岗位的 `job_key`、`unit`、`title`、`source_key`、`source_name`、`source_url`、`attachment_url`、`first_seen_date`、`last_seen_date`、`deadline`、`status`、`verdict`、`inspect_tag`、`decision`、`apply_status`、`track`、`priority_tier`、`major_requirement`、`education_requirement`、`cohort_requirement`、`location`、`headcount`、`contact_phone`、`reasons_json`、`raw_excerpt`、`note`、`updated_at`。
   - 闭合枚举值详见 `assets/schema_registry.json`。
3. **`job_status_history`（状态变更审计表）**：每次调用 `hub_cli.py` 或交互网页修改岗位状态/决策/报名状态时，同事务自动写入 `id`、`job_key`、`from_status`、`to_status`、`decision`、`changed_at`、`note`。
4. **`applied_units`（已报名单位与别名表）**：驱动已报名单位门禁，包含 `unit_key`、`unit_name`、`aliases_json`、`applied_at`、`latest_progress`、`note`、`updated_at`。
5. **`crawl_ledger`（爬取流水账）**：每个班次每个源幂等写入一行（唯一键 `run_id + source_key`），包含 `id`、`run_id`、`date`、`shift`、`source_key`、`source_name`、`priority_tier`、`weapon_used`、`disposition`、`announcements_seen`、`new_urls_count`、`attachments_found`、`attachments_parsed`、`attachments_needs_ocr`、`raw_postings_scanned`、`matched_count`、`inspect_count`、`unverified_count`、`markers_json`、`evidence_samples_json`、`elapsed_sec`、`error`、`created_at`。
6. **`shift_reports`（每日巡检汇总表）**：记录每次 `render_report.py` 产出的 `id`、`date`、`shift`、`generated_at`、`verify_passed`、`markdown_path`、`summary_json`。
7. **`seen_urls`（真增量去重表）**：记录每个源已见到过的公告 URL，包含 `id`、`source_key`、`url`、`first_seen_date`、`title`，防止静态首页反复拿老公告冒充今日新增。
8. **`todos_deadlines`（DDL 与考试提醒表）**：包含 `todo_key`、`job_key`、`kind`、`title`、`due_at`、`status`、`note`、`updated_at`，记录 `报名截止 / 打印准考证 / 笔试 / 面试 / 材料复核` 等重要节点。

---

## 二、存档目录结构（有据可查）

```text
<DATA_DIR>/
├── USER_SYNC.md               # 人机共管实时同步主文档（用户操作即时更新，Agent 必读）
├── 打开岗位中枢.bat            # Windows 一键双击启动全交互同步空间
├── open-job-radar.command     # macOS/Linux 一键启动全交互同步空间
├── config/
│   ├── profile.yaml           # 个人画像与预筛条件
│   ├── sources.yaml           # 信息源清单（与 DB sources 表双向同步）
│   ├── weapons.yaml           # 四阶武器配置
│   └── schedule.yaml          # 定时计划配置
├── co-manage/
│   ├── human_actions.jsonl    # 人机操作审计流水（幂等去重 + Agent 已读确认）
│   └── inbox.json             # 离线浏览器直写 / 导出的待吸收操作队列
├── data/
│   ├── job_hub.db             # 核心 SQLite 数据库（长期永久留存）
│   ├── .local_sync_token      # 本机 file:// → 127.0.0.1 跨域安全同步令牌
│   └── attachments/           # 解析过的招聘附件临时缓存（可用 prune 清理过期缓存）
└── reports/
    ├── dashboard.html         # 每次操作/巡检自动更新的全交互 6 标签看板
    ├── latest-report.md       # 最新一次每日巡检汇总 Markdown
    ├── shifts/                # 永久留存的历次巡检汇总（YYYY-MM-DD-<shift>.md）
    └── queues/                # 待 T3/T4 补抓的队列与回填记录
```

---

## 三、`hub_cli.py` 常用命令速查

所有查询与写库均应通过 `hub_cli.py` 执行（Agent 开口先读活库请先跑 `brief`）：

```bash
# 1. 读取紧凑实时摘要（≤ 6 KB，防止撑爆 Agent 上下文）
python scripts/hub_cli.py --data-dir ./job-radar-data brief

# 2. 真分页查询岗位（支持 --status / --verdict / --track / --source / --q / --limit 20 / --offset 0）
python scripts/hub_cli.py --data-dir ./job-radar-data list --table jobs --limit 20 --offset 0

# 3. 历史全文检索（同时检索岗位库与历史巡检汇总）
python scripts/hub_cli.py --data-dir ./job-radar-data search "研发"

# 4. 对某个岗位做出决策或改状态
python scripts/hub_cli.py --data-dir ./job-radar-data decide <job_key> --decision "已决策·报" --status "待投递" --note "本周五前网申"

# 5. 标记某岗位或单位已报名（自动写入已报名单位门禁）
python scripts/hub_cli.py --data-dir ./job-radar-data apply "示例单位" --job-key <job_key> --aliases "简称A,简称B"

# 6. 试探并添加一个新网址到信息源库
python scripts/hub_cli.py --data-dir ./job-radar-data source probe "https://career.example.edu.cn/"
python scripts/hub_cli.py --data-dir ./job-radar-data source add --name "某高校就业网" --url "https://career.example.edu.cn/" --tier top1

# 7. 导出全量档案（json / csv / markdown）
python scripts/hub_cli.py --data-dir ./job-radar-data export --format csv --out ./jobs_export.csv

# 8. 人机共管双向同步命令
python scripts/hub_cli.py --data-dir ./job-radar-data update-job <job_key> --status "待投递" --note "周末提交"
python scripts/hub_cli.py --data-dir ./job-radar-data sync-in --file ./job-radar-data/co-manage/inbox.json
python scripts/hub_cli.py --data-dir ./job-radar-data sync-status
python scripts/hub_cli.py --data-dir ./job-radar-data sync-ack

# 9. 刷新全交互看板 / 启动本地实时同步服务（127.0.0.1:8765）
python scripts/hub_cli.py --data-dir ./job-radar-data dashboard
python scripts/hub_cli.py --data-dir ./job-radar-data serve --port 8765
```
