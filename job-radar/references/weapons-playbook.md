# 四阶武器库全景说明书（Weapons Playbook）

Job Radar 遵循 **「低成本优先、逐阶升阶、失败留痕、绝不伪造成功」** 的四阶自适应侦测体系。一切外部信息源先查当前配置，从 T1 逐阶探测，低阶拿不全或被拦截时自动升入高一阶或进入待消费队列。

> **如果什么工具都没有？** 可随时查阅 [github-tools-catalog.md](./github-tools-catalog.md) 或运行 `python scripts/bootstrap_tools.py --list`，直接从核验过的 GitHub 官方仓库下载补齐浏览器 MCP、Playwright、PDF 解析、OCR 或公众号/小红书订阅器。

---

## 一、四阶爬取方式一览（怎么选、怎么配）

### T1 · 纯程序直连 + SPA 内嵌 JSON + RSS + 确定性附件拆表（默认必开）
- **原理**：使用 Python 标准库并发请求网页（支持老旧政企服务器 TLS 兼容、自动识别 UTF-8/GBK 编码），剔除页眉/页脚/导航栏噪音后提取全量公告链接，并自动尝试从 Next.js `__NEXT_DATA__` / `JSON-LD` / `__INITIAL_STATE__` 抢救现代 SPA 页面里的岗位链接（`T1-SPA-JSON`）；若为 RSS 2.0 / Atom 源直接解析结构化条目；自动下载公告内嵌的 `.xlsx` / `.docx` / `.pdf` 岗位表并交由 `attach_extract.py` 拆表。
- **优点**：速度极快（12 线程并发）、无需浏览器、跨所有 Agent 与操作系统 100% 开箱即用。
- **局限**：无法执行需要点击翻页或动态异步 XHR 的强交互前端，也无法穿透登录墙。
- **自愈升级判据**：绝不以 `HTTP 200` 就算成功！若返回正文过短、命中 JS 验证壳且无内嵌 JSON、出现 `下一页 / 加载更多 / 附件表格 / 登录后查看` 等完整度信号（`incomplete_need_higher_tier`），或宣称总岗数 > 实际拆出明细行数，自动升阶进入 `reports/queues/tier3-<date>-<shift>.json`。

### T2 · 开源订阅器 / 搜索引擎 / 可选 L1 代理 / 免登录高鲜度源（按需配置）
- **原理**：针对无法直接静态抓列表的平台，优先使用免登录/自托管开源方案与搜索引擎反查：
  1. **微信公众号**：建议自托管开源服务 **`we-mp-rss`**（在 `config/weapons.yaml` 中预留配置字段 `we_mp_rss_base_url: "http://127.0.0.1:8001"`；部署后直接将对应 RSS 订阅地址加入 `sources.yaml` 即可由 `probe_runner.py` 自动按 RSS 2.0 轮询），未部署时可由宿主 Agent 用 `site:mp.weixin.qq.com` 兜底，并执行 **48 小时鲜度水位防呆（`stale_suspect`）**，防止缓存旧文冒充新文。
  2. **小红书（已知链接取正文）**：`weapons.yaml` 预留 `xhs_downloader_path` 字段供宿主 Agent 或人工外部调用开源工具 **`XHS-Downloader`**（免登录提取已知新鲜分享链接正文与长图），当前不内置在 `probe_runner.py` 自动执行链中。
  3. **X / Twitter（免登录三路降级参考流程）**：供宿主 Agent 按顺序手动/工具探测 `fxtwitter.com/{handle}/feed.xml` → `api.fxtwitter.com/2/profile/{handle}/statuses`（带浏览器 UA）→ `syndication.twitter.com`（末路限流兜底）。
  4. **搜索引擎反查 & 可选 L1 公开渲染代理**：`allow_search_engine_fallback` 为宿主 Agent 行为开关（由宿主调用 Web 搜索如 `site:douyin.com` 或 `单位名 + 公开招聘公告` 寻找官方公告直链）；`public_reader_prefix` **已由 `probe_runner.py` 原生调用**（仅用于 L1 公开页面，严禁附带个人参数或 Cookie）。

### T3 · 无头浏览器 / Agent 浏览器渲染（或「人机接力」兜底）
- **原理**：消费 `reports/queues/tier3-<date>-<shift>.json`，通过浏览器打开 JS 动态渲染页面、翻页或滚动加载飞书表格/国聘列表。
- **跨 Agent 实现方式**：
  - **Antigravity / Meta Muse**：直接调用内置浏览器能力打开队列链接；
  - **Claude Code / Codex / Cursor / OpenClaw**：使用已挂载的 Playwright MCP / Chrome DevTools MCP；
  - **纯命令行 / 定时任务环境**：安装可选依赖 `pip install playwright && playwright install chromium`，由 `scripts/adapters/tier3_playwright.py` 自动消费队列；
  - **无任何浏览器可用时（不崩溃、不造假）**：运行 `python scripts/human_relay.py close-pending` 自动标为 `blocked_no_browser` 并生成 `reports/human-relay-*.md`（同步显示在 `dashboard.html` 的「待人工复核」标签页），用户点开复制正文或下载附件发回 Agent，即可用 `human_relay.py ingest-text / ingest-attach` 一键预筛入库。

### T4 · 本机已登录浏览器（默认关闭，需明确授权）
- **适用场景**：必须登录后才能看全文的网站、社媒站内按「最新」排序搜词、或 T3 仍撞登录墙的站点。
- **必须遵守的三条卫生红线**：
  1. **严禁直接触发文件下载**：拿到附件下载直链后交回 T1 脚本下载到 `data/attachments/` 再解析，避免污染用户本机下载目录；
  2. **仅开独立工作标签页，用完立即全关清零**，绝不碰用户正在浏览的页面；
  3. **设备离线或未授权时绝不卡死整班**：记为 `device_offline` 或 `disabled`，降级只跑 T1–T3 并在每日汇总中诚实点名。

---

## 二、防呆双闸门与终态词汇表

### 1. 两道防呆硬标记（Markers）
- **`incomplete_need_higher_tier`（完整度防呆）**：页面存在 `下一页 / 加载更多 / 查看全部 / 附件表格 / 登录后查看` 等信号，或公告宣称“共招 N 个岗位/N 人”但实际抓到的明细行数 `< N`。命中后禁止标 `ok`，必须升阶或保留待核实并点名原因。
- **`stale_suspect`（鲜度水位防呆）**：订阅源最新内容日期滞后该源历史水位超过 `48 小时`。命中后必须升阶复核，禁止误报“今日无新发文”。

### 2. 合法终态（Terminal Dispositions）
每一条队列项在班次结束前必须落为以下终态之一，否则 `verify_shift.py` 校验直接失败：
- `ok`：正常拿到真实内容并完成增量比对
- `empty`：页面正常打开但当前周期确无新公告
- `blocked_login`：被登录墙阻断
- `blocked_captcha`：被验证码/滑块拦截（**严禁自动破解，须交由人工处理**）
- `blocked_no_browser`：需要 T3 渲染但当前宿主未配置任何浏览器
- `device_offline`：需要 T4 本机浏览器但设备离线或未连接
- `disabled`：对应阶次在 `weapons.yaml` 中被用户关闭
- `skipped_downfreq`：网络层连续多班超时/断开的坏站，白天班次主动降频跳过（保留深夜/兜底班复测）
- `real_error`：真实 HTTP/网络/解析异常，记录具体报错原文
