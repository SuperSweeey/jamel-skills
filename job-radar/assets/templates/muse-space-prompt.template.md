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
- **Anti-Laziness Hard Gate (MANDATORY)**:
  - Check ALL enabled sources ONE BY ONE (never sample only 1–2 sites or rely on generic search).
  - Exhaust ALL weapons available in your runtime (T1 HTTP/RSS → T2 public proxy/search → **T3 your own Secure VM / cloud browser**) BEFORE marking any source blocked. If you have a browser, NEVER skip T3 and dump sources straight into「待人工复核」via `close-pending`!
  - Click INTO every new recruitment announcement detail page to read full major/education/cohort/deadline/official URL requirements, and download & parse every `.xlsx`/`.xls`/`.docx`/`.pdf` position-table attachment—NEVER stop at headlines alone!
  - Record real source names/URLs honestly (NEVER label scraped jobs as `手动登记`). Only sources genuinely blocked by CAPTCHA (`blocked_captcha`) or login wall (`blocked_login`) after T1→T2→T3 attempts may enter「待人工复核」.

3. Apple HIG Minimalist 6-Tab UI Layout (REUSE `scripts/ui_builder.py` DIRECTLY — STRICT 1:1 FIDELITY with `assets/templates/space-ui-design-spec.md`):
- **DIRECT REUSE FIRST (DO NOT REWRITE HTML/CSS)**: If you can run Python, run `python scripts/ui_builder.py export-space --data-dir "<DATA_DIR>" --mode live --out "<SPACE_DIR>/index.html"` (or `export-css --out "<SPACE_DIR>/job-radar.css"` for React/Vue Spaces) to reuse the exact built-in Apple HIG frontend and `build_funnel_svg()`. Only hand-build components in pure zero-script mode—never invent a different layout or color scheme!
- **Exact Design Tokens**: canvas `--bg: #f5f5f7`, cards `--surface: #ffffff` (`border-radius: 18px`, `border: 1px solid rgba(0,0,0,.065)`, `box-shadow: 0 1px 2px rgba(0,0,0,.025), 0 8px 24px rgba(0,0,0,.032)`), sub-cards `--surface-soft: #fafafa` (`border-radius: 14px`), primary accent Apple Blue `#0071e3`, soft tint `#eef5ff`, text `#1d1d1f` / `#6e6e73` / `#86868b`, dots `#34c759` / `#ff9500` / `#ff3b30` / `#0071e3`, ALL buttons/pills/badges `border-radius: 999px`, `font-variant-numeric: tabular-nums`, no external CDNs.
- **Sticky Frosted Top Navbar**: single-line `backdrop-filter: saturate(180%) blur(20px)` on `rgba(245,245,247,.84)`; left `Job Radar` + muted `岗位数据中枢`; center **Apple Segmented Control** track (`rgba(118,118,128,.12)`, `padding: 3px`, `border-radius: 999px`, active tab `#ffffff` floating pill); right sync-status dot pill + blue `#0071e3` `+ 登记` pill button. Below navbar: only ONE subtle muted `page-meta` line (`12px`).
- **6 Tabs**:
  1) 首页 (default — MUST render ALL 3 Bento sections on initial screen):
     - Section A: 「待决策队列」card (`count-chip` `N 项待评估`) with desktop **2-column equal grid** (`grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 14px;`) of `.dcard` items: top unit/deadline, bold title, dot verdict/priority tags, major line, bottom hairline with soft-blue pill `意向投递` (`#eef5ff` / `#0071e3`), white outline pill `标记已投`, ghost `暂不报考` / `编辑`, and right-aligned text link `查看原文 ↗`.
     - Section B: 「数据概览」card — top `当日采集指标` **4-column horizontal row** with vertical hairline dividers (`30px` tabular numerals: 今日采集渠道, 今日核查岗位, 今日新增符合, 活跃监控源); thin horizontal divider; bottom `岗位状态分布` flat **4×2 clickable grid** (8 items with colored dots + `24px` numbers: 全部岗位, 符合条件, 待决策, 意向投递, 已投递/推进中, 不报考, 待核实, 已完结 — clicking filters 全部岗位).
     - Section C: Bottom **5:7 two-column Bento split** (`grid-template-columns: minmax(0, 5fr) minmax(0, 7fr); gap: 20px;`) — left 「重点动态与临期提醒」 compact rows (临期/新增 badges + 原文 ↗ + 意向/编辑 pills); right 「近 14 日采集与筛选漏斗」 **dual-Y-axis SVG chart** (light-blue bars `公告(左轴)` + blue line `核查(左轴)` + green line `符合转化(右轴)`, strictly matching axis scales).
  2) 全部岗位: black-active filter pills, search, verdict/track/sort filters, 20/50 pagination, hairline table with inline 9-state status dropdown, + 手动登记岗位, and 「准备投递 / 让 Muse 帮投」 pill on 待投递 rows.
  3) 已投追踪: add applied unit with aliases, inline progress dropdown (已报名·等通知 / 资格初审通过 / 待笔试 / 笔试已完成 / 笔面试中 / 一面中 / 终面中 / 体检/考察 / 已录用 / 未通过·已结束), edit/remove.
  4) 信息源管理: probe & add custom URLs/RSS/keywords, inline priority dropdown (`top1`/`top2`/`top3`), enable/disable toggle, health & failure count, plus profile/schedule summary card here (NOT on Home).
  5) 待人工复核: list blocked/login/dynamic sources with direct links and a 「粘贴正文补录」 modal that extracts requirements and screens immediately.
  6) 巡检归档: human-agent sync summary (`USER_SYNC` dark `#1d1d1f` code block), daily shift history reports, and `crawl_ledger` audit log.
- **STRICT DO NOTs (5 Hard Visual Bans)**:
  1) DO NOT put a large multi-line「巡检配置」box at the top of 首页 (keep only a 1-line muted `page-meta`; put detailed config in Tab 4/Tab 6).
  2) DO NOT stack「待决策队列」in a single full-width column on desktop (MUST be `repeat(2, minmax(0, 1fr))` 2-col grid).
  3) DO NOT omit「数据概览」(4-col row + 4×2 grid) or the bottom 5:7「重点动态 + 近 14 日双轴漏斗」on 首页.
  4) DO NOT use dark navy/slate rectangular buttons (e.g. `#1e293b`, `6px` radius) or thick red left card borders (use `999px` pills and soft Apple Blue `#eef5ff` / `#0071e3`).
  5) DO NOT render the 6 top tabs as separate outlined boxes (MUST use the Apple Segmented Control capsule track).

4. Built-in Daily Background Schedule & Safe Resume Application Workflow:
- After I confirm my preferred schedule times (e.g., 10:00 and 16:30 Asia/Shanghai), set up a recurring background job (Cron / `/loop`) to scan enabled sources, parse attachments, update `jobs` and `crawl_ledger`, refresh this Space, and send me a concise summary only when new eligible/focus jobs or urgent deadlines appear.
- When I ask to apply for a job (or click「准备投递 / 让 Muse 帮投」):
  1) Verify the job is not expired and not already applied under the Applied-Unit Gate;
  2) Tailor my resume highlights and open-ended answers from my L2 resume profile (NEVER fabricate any experience, score, or credential);
  3) Open the official `source_url` in the Secure VM browser, fill only safe/provided fields, use Secure Credentials Store for logins, and pause immediately for me to "Take control of the browser" whenever login, SMS verification, CAPTCHA, or L3 personal identity fields appear;
  4) MANDATORY PRE-SUBMIT GATE (`Always Ask`): NEVER click the final Submit button automatically—always present a complete summary of filled fields for my explicit confirmation (or let me click Submit myself);
  5) Once submitted, move the job to `已投递·等通知`, add the unit and aliases to `applied_units`, and log upcoming exam/interview milestones in `todos_deadlines`.
```
