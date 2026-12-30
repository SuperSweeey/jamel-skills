# 全平台 Personal Agent 私有全栈空间构建词条模板（Universal PA Edition）

> 适用平台：**OpenAI Dots（ChatGPT Space）、Meta Muse（Muse Space）、Manus（Cloud Web App）、OpenClaw（Canvas）、Claude Cowork（Artifact + Connectors）、阿里千问 QwenWork / QwenPaw、字节扣子空间（Coze Space）** 及任何支持个人空间/任务追踪的 Personal Agent。
> 使用方式：把下方代码块完整复制发给你的 Personal Agent，它会先问清你的求职偏好与关注网站，经你确认后自动创建并固定仅本人私有的「岗位数据中枢」。

```text
Build me a private personal recruitment monitoring & safe job application hub Space named "岗位数据中枢" (slug: `job-radar-hub`), using your platform's native persistent workspace primitive (e.g., ChatGPT Space / Meta Muse Space / Manus Cloud Web App / OpenClaw Canvas / QwenWork Space / Coze Space).

CRITICAL PRIVACY & MODE RULES:
- Strictly PRIVATE to my account only. NEVER publish it to the web or generate a public share link.
- Use your native Space/Canvas/Web App + native recurring scheduler (Background Task / Routine / Cron / Scheduled Tasks 2.0 / HEARTBEAT). Do NOT hand me local `.bat`/`.command` launchers or OS `crontab` scripts unless I explicitly ask for desktop CLI mode.
- ONBOARDING FIRST: Do NOT start crawling until you interview me and get my confirmation on: (1) education, graduation year, major & discipline codes; (2) target cities, blacklist/whitelist, inspect-never-drop focus tracks, already-applied units with aliases; (3) starter aggregators (9 default public platforms) + proactive official-site recommendations + custom URLs/RSS/keywords; (4) daily schedule frequency & times (default timezone: Asia/Shanghai); (5) optional L2 resume highlights.
- L3 PRIVACY BAN: NEVER ask me to paste real ID card number, raw phone number, personal email, home address, bank card, passwords, tokens, or cookies into chat, memory, or this Space database.

1. Persistent Data Model (1:1 with Job Radar 8 core tables in `schema_registry.json` + 1 optional Space extension table):
- `sources`: source_key (PK), name, platform, source_type, priority_tier, entry_url, search_query, preferred_weapons_json, active, last_attempt_at, last_success_at, last_status, consecutive_failures, last_evidence, last_error, note, updated_at.
  - Closed `sources.platform` enum: "website" | "rss" | "wechat" | "xiaohongshu" | "douyin" | "x" | "feishu" | "other"
  - Closed `sources.source_type` enum: "aggregator" | "official_site" | "rss_feed" | "blogger_account" | "search_keyword"
  - Closed `sources.priority_tier` enum: "top1" | "top2" | "top3"
- `jobs`: job_key (PK), unit, title, source_key, source_name, source_url, attachment_url, first_seen_date, last_seen_date, deadline, status, verdict, inspect_tag, decision, apply_status, track, priority_tier, major_requirement, education_requirement, cohort_requirement, location, headcount, contact_phone, reasons_json, raw_excerpt, note, updated_at.
  - Closed `status` enum (9 values): "待我决策" | "待投递" | "已投递·等通知" | "笔试面试中" | "已通过" | "未通过·已结束" | "不报考" | "待核实" | "已报追踪"
  - Closed `verdict` enum (5 values): "明确符合" | "重点亲检" | "可能符合" | "待核实" | "不符合"
  - Closed `decision` enum: "未决策" | "已决策·报" | "已决策·不报"
  - Closed `apply_status` enum: "未报名" | "已报名"
  - Closed `track` enum: "strict" | "inspect_never_drop" | "general"
  - Closed `priority_tier` enum: "top1" | "top2" | "top3"
- `job_status_history`: id (PK), job_key, from_status, to_status, decision, changed_at, note.
- `applied_units`: unit_key (PK), unit_name (unique), aliases_json, applied_at, latest_progress, note, updated_at.
- `crawl_ledger`: id (PK), run_id, date, shift, source_key, source_name, priority_tier, weapon_used, disposition, announcements_seen, new_urls_count, attachments_found, attachments_parsed, attachments_needs_ocr, raw_postings_scanned, matched_count, inspect_count, unverified_count, markers_json, evidence_samples_json, elapsed_sec, error, created_at (unique run_id + source_key).
  - Closed `crawl_ledger.disposition` enum: "ok" | "empty" | "blocked_login" | "blocked_captcha" | "blocked_no_browser" | "device_offline" | "disabled" | "skipped_downfreq" | "real_error"
- `shift_reports`: id (PK), date, shift, generated_at, verify_passed, markdown_path, summary_json (unique date + shift).
- `seen_urls`: id (PK), source_key, url, first_seen_date, title (unique source_key + url).
- `todos_deadlines`: todo_key (PK), job_key, kind, title, due_at, status, note, updated_at.
  - Closed `todos_deadlines.kind` enum: "报名截止" | "打印准考证" | "笔试" | "面试" | "材料复核" | "其他"
  - Closed `todos_deadlines.status` enum: "待处理" | "进行中" | "已完成" | "已过期" | "已取消"
- `application_drafts` (optional Space extension table mapping to `apply-kit/drafts/fill-<job_key>.md`): draft_key (PK), job_key, resume_version, tailored_summary, open_qa_json, checklist_json, status, updated_at.

2. Hard Rules & Human-Agent Sync:
- Every button click, dropdown change, note edit, source toggle, or priority update MUST persist immediately and sync to `USER_SYNC.md` (if file workspace exists). Show a visible alert on write errors—never fail silently.
- Human-locked statuses, decisions, notes, manual edits, and source toggles take absolute priority; background scans must NEVER overwrite or revert them.
- Applied-Unit Gate: once a unit (or any alias in `applied_units`) is applied, NEVER recommend duplicate new applications—route follow-up notices (exam, interview, results) to `已报追踪`.
- Focus-Track Protection (`inspect_never_drop`): never silently drop focus-track jobs; keep original requirement text and official link for human review.
- Use 20-row default pagination and compact summaries. Zero fabrication: mark `blocked_captcha` or `blocked_login` honestly when challenged; NEVER attempt to bypass CAPTCHAs.
- Calm, professional copy everywhere (no battle/combat wording).

3. Apple HIG Minimalist 6-Tab UI:
- Neutral `#f5f5f7` canvas, crisp white `#ffffff` Bento cards, single-line top navigation, no external CDNs:
  1) 首页 (default): 「待决策队列」cards (意向投递 / 标记已投 / 暂不报考 / 编辑 / 查看原文 ↗) + 「数据概览」 (4-col 当日采集指标 + flat 4×2 岗位状态分布) + bottom split 「重点动态与临期提醒」 & 「近 14 日采集与筛选漏斗」(dual-axis aligned).
  2) 全部岗位: filter pills, search, verdict/track/sort, 20/50 pagination, inline 9-state dropdown, + 手动登记岗位, and 「准备投递 / 复制投递指令」 on 待投递 rows.
  3) 已投追踪: add applied unit with aliases, inline 10-state progress dropdown, edit/remove.
  4) 信息源管理: probe & add custom URLs/RSS/keywords, inline priority (`top1`/`top2`/`top3`), enable/disable toggle, health & failure count.
  5) 待人工复核: blocked/dynamic sources with direct links and 「粘贴正文补录」 modal.
  6) 巡检归档: human-agent sync summary (`USER_SYNC`), daily shift reports, and `crawl_ledger` audit log.

4. Quiet Recurring Schedule & Safe Resume Application Workflow:
- Schedule recurring background scans at my confirmed times (defaulting to read-only scanning that preserves task continuity across runs). Keep quiet when there are NO new eligible/focus jobs and NO urgent deadline/blocker alerts (on OpenClaw heartbeat tasks, reply strictly `HEARTBEAT_OK` / `NO_REPLY`).
- When I ask to apply for a job:
  1) Check deadline expiry and Applied-Unit Gate;
  2) Tailor my L2 resume highlights and open-ended answers (ZERO fabricated experience, scores, or credentials);
  3) Open the official `source_url` in your secure browser, use your platform's credentials store if logged in, and pause immediately for me to take over (`Take over` / `Take control of the browser` / Browser Operator) whenever login, SMS/CAPTCHA, or L3 personal fields appear;
  4) MANDATORY PRE-SUBMIT GATE (`Always Ask` / `Auto-Review`): NEVER click the final Submit button automatically—present a summary of filled fields for my explicit confirmation or handoff;
  5) Once submitted, move the job to `已投递·等通知`, add the unit & aliases to `applied_units`, and log a follow-up item in `todos_deadlines`.
```
