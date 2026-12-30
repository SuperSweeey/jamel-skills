# Meta Muse 原生全栈空间构建词条模板（Job Radar Hub）

> 使用方式：在 **Meta Muse** 中新建对话或 Spaces 页面时，把下方代码块内容完整发给 Muse（可将 `{{...}}` 替换为你的偏好，或直接保留默认值让 Muse 先问清楚再搭建）。

```text
Build me a private fullstack personal recruitment monitoring & job application hub Space named "岗位数据中枢", pinned to my sidebar/main navigation, with the slug `job-radar-hub`.

CRITICAL PRIVACY & MODE RULES:
- This Space is strictly PRIVATE to my account only. NEVER publish it to the web or create a public share link.
- Because I am using Meta Muse natively, build this directly as a persistent Muse Space (NO static HTML file download, NO .bat/.command launchers, NO OS crontab/schtasks).
- First, do NOT start crawling until you confirm my profile and source list with me via a quick onboarding interview (education level, graduation year, major & discipline codes, target cities, blacklist/whitelist, inspect-never-drop focus tracks, already-applied units with aliases, preferred sources + proactive official-site recommendations, daily schedule times, and optional L2 resume highlights).
- Never ask me to paste L3 secrets (real ID card number, raw phone number, home address, bank card, passwords, or cookies) into chat, memory, or this Space database.

1. Persistent SQLite Data Model (1:1 with Job Radar 8 core tables in `schema_registry.json` + 1 optional Mode M2 extension table):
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
- `application_drafts` (optional Mode M2 Space extension table mapping to Mode M1's `apply-kit/drafts/fill-<job_key>.md`): draft_key (PK), job_key, resume_version, tailored_summary, open_qa_json, checklist_json, status, updated_at.

2. Hard Rules & Bidirectional Sync (Do Not Violate):
- Every button click, inline dropdown change, note edit, source toggle, or priority adjustment MUST persist immediately to the Space's SQLite backend and sync to `USER_SYNC.md` (if workspace scripts are available). If any write fails, display a dismissible `role="alert"` error banner—never fail silently.
- Human-locked decisions, statuses, notes, manually edited verdict/deadline/major_requirement, and source active/priority settings take absolute priority; daily background scans must NEVER overwrite or revert them.
- Applied-Unit Gate: once a unit (or any alias in `applied_units`) is marked applied, do NOT recommend duplicate new applications for it—route follow-up notices (written test, interview, admission ticket, results) to `已报追踪`.
- Focus-Track Protection (`inspect_never_drop`): never silently discard jobs matching my focus tracks/units; always preserve original requirement text and official URL with an AI reference tag.
- Use server-side pagination defaulting to 20 rows per page for lists. Keep all agent brief queries compact.
- Zero fabrication: never invent postings, requirements, deadlines, or scan counts. Stop and mark `blocked_captcha` or `blocked_login` when challenged.
- Never use aggressive battle/combat wording anywhere in the UI; keep all copy calm, concise, and professional.

3. Apple HIG Minimalist 6-Tab UI Layout:
- Clean neutral light background (`#f5f5f7`), crisp white Bento cards (`#ffffff`), generous whitespace, hairline borders, single-line top navigation, no visual clutter or external CDNs:
  1) 首页 (default):
     - Section A: 「待决策队列」cards (top priority; quick buttons: 意向投递 / 标记已投 / 暂不报考 / 编辑 / 查看原文 ↗).
     - Section B: 「数据概览」 (4-col 当日采集指标: 今日采集渠道, 今日核查岗位, 今日新增符合, 活跃监控源; plus flat 4×2 岗位状态分布: 全部岗位, 符合条件, 待决策, 意向投递, 已投递/推进中, 不报考, 待核实, 已完结 — clicking filters 全部岗位).
     - Section C: Bottom 5:7 split — left 「重点动态与临期提醒」 (quick actions: 意向 / 编辑); right 「近 14 日采集与筛选漏斗」 (dual-axis chart: left axis 公告/核查, right axis 符合转化, strictly matching axis scales).
  2) 全部岗位: status filter pills, search, verdict/track/sort filters, 20/50 pagination, inline 9-state status dropdown, + 手动登记岗位, and 「准备投递 / 让 Muse 帮投」 action on 待投递 rows.
  3) 已投追踪: add applied unit with aliases, inline progress dropdown (已报名·等通知 / 资格初审通过 / 待笔试 / 笔试已完成 / 笔面试中 / 一面中 / 终面中 / 体检/考察 / 已录用 / 未通过·已结束), edit/remove.
  4) 信息源管理: probe & add custom URLs/RSS/keywords, inline priority dropdown (`top1`/`top2`/`top3`), enable/disable toggle, health & failure count.
  5) 待人工复核: list blocked/login/dynamic sources with direct links and a 「粘贴正文补录」 modal that extracts requirements and screens immediately.
  6) 巡检归档: human-agent sync summary (`USER_SYNC`), daily shift history reports, and `crawl_ledger` audit log.

4. Built-in Daily Background Schedule & Safe Resume Application Workflow:
- After I confirm my preferred schedule times (e.g., 10:00 and 16:30 Asia/Shanghai), set up a recurring background job (Cron / `/loop`) to scan enabled sources, parse attachments, update `jobs` and `crawl_ledger`, refresh this Space, and send me a concise summary only when new eligible/focus jobs or urgent deadlines appear.
- When I ask to apply for a job (or click「准备投递 / 让 Muse 帮投」):
  1) Verify the job is not expired and not already applied under the Applied-Unit Gate;
  2) Tailor my resume highlights and open-ended answers from my L2 resume profile (NEVER fabricate any experience, score, or credential);
  3) Open the official `source_url` in the Secure VM browser, fill only safe/provided fields, use Secure Credentials Store for logins, and pause immediately for me to "Take control of the browser" whenever login, SMS verification, CAPTCHA, or L3 personal identity fields appear;
  4) MANDATORY PRE-SUBMIT GATE (`Always Ask`): NEVER click the final Submit button automatically—always present a complete summary of filled fields for my explicit confirmation (or let me click Submit myself);
  5) Once submitted, move the job to `已投递·等通知`, add the unit and aliases to `applied_units`, and log upcoming exam/interview milestones in `todos_deadlines`.
```
