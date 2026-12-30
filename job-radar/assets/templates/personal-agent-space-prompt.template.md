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
- **Anti-Laziness Hard Gate (MANDATORY)**:
  - Check ALL enabled sources ONE BY ONE (never sample only 1–2 sites or rely on generic search).
  - Exhaust ALL weapons available in your runtime (T1 HTTP/RSS → T2 public proxy/search → **T3 your own cloud/built-in browser**) BEFORE marking any source blocked. If you have a browser, NEVER skip T3 and dump sources straight into「待人工复核」via `close-pending`!
  - Click INTO every new recruitment announcement detail page to read full major/education/cohort/deadline/official URL requirements, and download & parse every `.xlsx`/`.xls`/`.docx`/`.pdf` position-table attachment—NEVER stop at headlines alone!
  - Record real source names/URLs honestly (NEVER label scraped jobs as `手动登记`). Only sources genuinely blocked by CAPTCHA (`blocked_captcha`) or login wall (`blocked_login`) after T1→T2→T3 attempts may enter「待人工复核」.

3. Apple HIG Minimalist 6-Tab UI (REUSE `scripts/ui_builder.py` DIRECTLY — STRICT 1:1 FIDELITY with `assets/templates/space-ui-design-spec.md`):
- **DIRECT REUSE FIRST (DO NOT REWRITE HTML/CSS)**: If you can run Python, run `python scripts/ui_builder.py export-space --data-dir "<DATA_DIR>" --mode live --out "<SPACE_DIR>/index.html"` (or `export-css --out "<SPACE_DIR>/job-radar.css"` for React/Vue Spaces) to reuse the exact built-in Apple HIG frontend and `build_funnel_svg()`. Only hand-build components in pure zero-script mode—never invent a different layout or color scheme!
- **Exact Design Tokens**: canvas `--bg: #f5f5f7`, cards `--surface: #ffffff` (`border-radius: 18px`, `border: 1px solid rgba(0,0,0,.065)`, `box-shadow: 0 1px 2px rgba(0,0,0,.025), 0 8px 24px rgba(0,0,0,.032)`), sub-cards `--surface-soft: #fafafa` (`border-radius: 14px`), primary accent Apple Blue `#0071e3`, soft tint `#eef5ff`, text `#1d1d1f` / `#6e6e73` / `#86868b`, dots `#34c759` / `#ff9500` / `#ff3b30` / `#0071e3`, ALL buttons/pills/badges `border-radius: 999px`, `font-variant-numeric: tabular-nums`, no external CDNs.
- **Sticky Frosted Top Navbar**: single-line `backdrop-filter: saturate(180%) blur(20px)` on `rgba(245,245,247,.84)`; left `Job Radar` + muted `岗位数据中枢`; center **Apple Segmented Control** track (`rgba(118,118,128,.12)`, `padding: 3px`, `border-radius: 999px`, active tab `#ffffff` floating pill); right sync-status dot pill + blue `#0071e3` `+ 登记` pill button. Below navbar: only ONE subtle muted `page-meta` line (`12px`).
- **6 Tabs**:
  1) 首页 (default — MUST render ALL 3 Bento sections on initial screen):
     - Section A: 「待决策队列」card (`N 项待评估` chip) with desktop **2-column equal grid** (`grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 14px;`) of `.dcard` items: top unit/deadline, bold title, dot verdict/priority tags, major line, bottom hairline with soft-blue pill `意向投递` (`#eef5ff` / `#0071e3`), white outline pill `标记已投`, ghost `暂不报考` / `编辑`, and right text link `查看原文 ↗`.
     - Section B: 「数据概览」card — top `当日采集指标` **4-column horizontal row** with vertical dividers (`30px` numbers); thin horizontal divider; bottom `岗位状态分布` flat **4×2 clickable grid** (8 items with colored dots + `24px` numbers — clicking filters 全部岗位).
     - Section C: Bottom **5:7 two-column Bento split** (`grid-template-columns: minmax(0, 5fr) minmax(0, 7fr); gap: 20px;`) — left 「重点动态与临期提醒」; right 「近 14 日采集与筛选漏斗」 **dual-Y-axis SVG chart** (light-blue bars `公告(左轴)` + blue line `核查(左轴)` + green line `符合转化(右轴)`).
  2) 全部岗位: black-active filter pills, search, verdict/track/sort, 20/50 pagination, hairline table with inline 9-state dropdown, + 手动登记岗位, and 「准备投递 / 复制投递指令」 pill on 待投递 rows.
  3) 已投追踪: add applied unit with aliases, inline 10-state progress dropdown, edit/remove.
  4) 信息源管理: probe & add custom URLs/RSS/keywords, inline priority (`top1`/`top2`/`top3`), enable/disable toggle, health & failure count, plus profile/schedule summary card here (NOT on Home).
  5) 待人工复核: blocked/dynamic sources with direct links and 「粘贴正文补录」 modal.
  6) 巡检归档: human-agent sync summary (`USER_SYNC` dark `#1d1d1f` code block), daily shift reports, and `crawl_ledger` audit log.
- **STRICT DO NOTs (5 Hard Visual Bans)**:
  1) DO NOT put a large multi-line「巡检配置」box at the top of 首页 (keep only a 1-line muted `page-meta`; put detailed config in Tab 4/Tab 6).
  2) DO NOT stack「待决策队列」in a single full-width column on desktop (MUST be `repeat(2, minmax(0, 1fr))` 2-col grid).
  3) DO NOT omit「数据概览」(4-col row + 4×2 grid) or the bottom 5:7「重点动态 + 近 14 日双轴漏斗」on 首页.
  4) DO NOT use dark navy/slate rectangular buttons (e.g. `#1e293b`, `6px` radius) or thick red left card borders (use `999px` pills and soft Apple Blue `#eef5ff` / `#0071e3`).
  5) DO NOT render the 6 top tabs as separate outlined boxes (MUST use the Apple Segmented Control capsule track).

4. Quiet Recurring Schedule & Safe Resume Application Workflow:
- Schedule recurring background scans at my confirmed times (defaulting to read-only scanning that preserves task continuity across runs). Keep quiet when there are NO new eligible/focus jobs and NO urgent deadline/blocker alerts (on OpenClaw heartbeat tasks, reply strictly `HEARTBEAT_OK` / `NO_REPLY`).
- When I ask to apply for a job:
  1) Check deadline expiry and Applied-Unit Gate;
  2) Tailor my L2 resume highlights and open-ended answers (ZERO fabricated experience, scores, or credentials);
  3) Open the official `source_url` in your secure browser, use your platform's credentials store if logged in, and pause immediately for me to take over (`Take over` / `Take control of the browser` / Browser Operator) whenever login, SMS/CAPTCHA, or L3 personal fields appear;
  4) MANDATORY PRE-SUBMIT GATE (`Always Ask` / `Auto-Review`): NEVER click the final Submit button automatically—present a summary of filled fields for my explicit confirmation or handoff;
  5) Once submitted, move the job to `已投递·等通知`, add the unit & aliases to `applied_units`, and log a follow-up item in `todos_deadlines`.
```
