# GitHub 开源武器下载与自我装配指南

如果你（或你的 Agent）当前**什么额外工具都没有**——既没有浏览器、也没有 PDF/OCR 解析器、也没有公众号/小红书订阅器——不需要手搓轮子，可直接按下面清单从 **GitHub 官方仓库** 自行下载安装，立刻补齐对应能力。

> 一键查看本机缺什么、该去 GitHub 下哪个：
> `python "<SKILL_DIR>/scripts/doctor.py"`
> `python "<SKILL_DIR>/scripts/bootstrap_tools.py" --list`

---

## 一、推荐一键组合包（按需自选）

| 套装名称 | 适用人群 | 包含工具 | 预览/安装命令 |
| :--- | :--- | :--- | :--- |
| **🥉 轻量增强包 (`lite`)** | 只需要把单位发的 **PDF 岗位表 / 扫描件** 拆干净 | `jsvine/pdfplumber` + `RapidAI/RapidOCR` | `python scripts/bootstrap_tools.py --bundle lite --install-pip --yes` |
| **🥈 无浏览器 CLI 补全包 (`browser_python`)** | 使用纯命令行 Agent（无内置浏览器），想让脚本自己跑 **T3 渲染** | `microsoft/playwright-python` + `pdfplumber` + `RapidOCR` + `microsoft/markitdown` | `python scripts/bootstrap_tools.py --bundle browser_python --dry-run` |
| **🥇 Agent 浏览器 MCP 包 (`browser_mcp`)** | 使用 Claude Code / Cursor / Gemini CLI，想给 Agent 直接挂载浏览器工具 | `microsoft/playwright-mcp` / `ChromeDevTools/chrome-devtools-mcp` / `vercel-labs/agent-browser` | `python scripts/bootstrap_tools.py --bundle browser_mcp --dry-run` |
| **📄 全格式附件与 OCR 套装 (`ocr_docs`)** | 覆盖文字版 PDF、复杂排版文档转换与纯本地 ONNX 图片文字识别 | `jsvine/pdfplumber` + `microsoft/markitdown` + `RapidAI/RapidOCR` | `python scripts/bootstrap_tools.py --bundle ocr_docs --dry-run` |
| **📡 全平台订阅自托管套装 (`social_rss`)** | 本地/Docker 自托管公众号、小红书与万能 RSS 订阅服务 | `rachelos/we-mp-rss` + `JoeanAmier/XHS-Downloader` + `DIYgod/RSSHub` | `python scripts/bootstrap_tools.py --bundle social_rss --dry-run` |
| **🔔 独立网页监控与通知套装 (`monitor`)** | 无需自己写定时脚本即可盯防重点官网变化并推往 85+ 渠道 | `dgtlmoon/changedetection.io` + `caronc/apprise` | `python scripts/bootstrap_tools.py --bundle monitor --dry-run` |

---

## 二、按能力分类的 GitHub 官方仓库清单

### 1. 没有浏览器 / 需要给 Agent 挂载浏览器（T3 / T4）
- **[microsoft/playwright-mcp](https://github.com/microsoft/playwright-mcp)**（推荐给 Claude Code / Cursor）
  - 安装：`npx @playwright/mcp@latest` ｜ Claude Code：`claude mcp add playwright npx @playwright/mcp@latest`
- **[ChromeDevTools/chrome-devtools-mcp](https://github.com/ChromeDevTools/chrome-devtools-mcp)**（连接 Chrome 调试与渲染）
  - 安装：`npx chrome-devtools-mcp@latest` ｜ Gemini CLI：`gemini mcp add -s user chrome-devtools npx chrome-devtools-mcp@latest`
- **[vercel-labs/agent-browser](https://github.com/vercel-labs/agent-browser)**（轻量 Agent 专用 CLI/MCP 浏览器）
  - 安装：`npm install -g agent-browser && agent-browser install`（支持 `agent-browser mcp`）
- **[microsoft/playwright-python](https://github.com/microsoft/playwright-python)**（直接解锁本 Skill 的 `scripts/adapters/tier3_playwright.py`）
  - 安装：`pip install playwright && playwright install chromium`
- **[browser-use/browser-use](https://github.com/browser-use/browser-use)**（AI 自动操作复杂网申/翻页系统，需 Python 3.11+）
  - 安装：`pip install browser-use && playwright install chromium --with-deps`

### 2. 现代 SPA 动态网站与自适应爬虫（T2 / T3）
- **[unclecode/crawl4ai](https://github.com/unclecode/crawl4ai)**（把复杂动态招聘页转成干净 Markdown）
  - 安装：`pip install crawl4ai && crawl4ai-setup`（或 Docker：`docker run -d -p 11235:11235 unclecode/crawl4ai:latest`）
- **[D4Vinci/Scrapling](https://github.com/D4Vinci/Scrapling)**（自适应选择器，抗网页小改版）
  - 安装：`pip install "scrapling[fetchers]" && scrapling install`
- **[jina-ai/reader](https://github.com/jina-ai/reader)**（开源网页转 Markdown 读卡器）
  - 用法：自建或仅对 **L1 公开招聘页**在 `config/weapons.yaml` 的 `tiers.T2.public_reader_prefix` 填入只读端点

### 3. 公众号 / 小红书 / 万能 RSS 订阅（T2）
- **[rachelos/we-mp-rss](https://github.com/rachelos/we-mp-rss)**（微信公众号转标准 RSS 2.0，活跃维护）
  - Docker 一键：`docker run -d --name we-mp-rss -p 8001:8001 -v ./we-mp-rss-data:/app/data rachelos/we-mp-rss:latest`
  - 接入：在 `config/weapons.yaml` 填入 `we_mp_rss_base_url: "http://127.0.0.1:8001"`（*注：首次需个人扫码授权，须经用户确认*）
- **[JoeanAmier/XHS-Downloader](https://github.com/JoeanAmier/XHS-Downloader)**（免登录提取已知小红书链接正文与长图）
  - 安装：`git clone https://github.com/JoeanAmier/XHS-Downloader.git && pip install -r requirements.txt`
  - 接入：在 `config/weapons.yaml` 填入 `xhs_downloader_path`
- **[DIYgod/RSSHub](https://github.com/DIYgod/RSSHub)**（开源万能 RSS 路由器）
  - Docker 一键：`docker run -d --name rsshub -p 1200:1200 diygod/rsshub:latest`

### 4. 招聘 PDF 岗位表解析 & 扫描件/长图 OCR（T1 伴随）
- **[jsvine/pdfplumber](https://github.com/jsvine/pdfplumber)**（精准拆解 PDF 招聘岗位表，安装后 `attach_extract.py` 自动启用）
  - 安装：`pip install pdfplumber`
- **[RapidAI/RapidOCR](https://github.com/RapidAI/RapidOCR)**（纯本地离线 ONNX 中文 OCR，专治扫描版 PDF 与招聘长图）
  - 安装：`pip install rapidocr onnxruntime`
- **[microsoft/markitdown](https://github.com/microsoft/markitdown)**（Office/PDF/图片一键转干净 Markdown）
  - 安装：`pip install "markitdown[all]"`

### 5. 网页变化监控 & 多渠道推送（无定时器的补充）
- **[dgtlmoon/changedetection.io](https://github.com/dgtlmoon/changedetection.io)**（自托管重点官网变动监控）
  - Docker 一键：`docker run -d --name changedetection -p 5000:5000 dgtlmoon/changedetection.io`
- **[caronc/apprise](https://github.com/caronc/apprise)**（统一推送邮件/Telegram/Discord/Webhook 等 85+ 渠道）
  - 安装：`pip install apprise`

---

## 三、下载与安装 4 条安全守则

1. **只从上述官方仓库与官方包源（PyPI / npm / Docker Hub）下载**，不从未知网盘拉取可执行脚本。
2. **推荐在独立虚拟环境（`.venv`）或 Docker 容器中安装**，不污染系统全局环境。
3. **严禁向任何在线第三方服务发送个人 `profile.yaml`、`job_hub.db`、Cookie 或身份信息**。
4. **涉及个人账号扫码或登录态的工具（如 `we-mp-rss`、`chrome-devtools-mcp` 连个人浏览器）**：Agent 必须先向用户说明风险，得到明确许可后再让用户自行启用。

---

## 四、已失效 / 避坑清单（请勿再去 GitHub 下载）

- **WeWe RSS**：已归档停止维护，请改用 `rachelos/we-mp-rss`。
- **wechat-article-exporter**：依赖的公众平台旧接口已下线停维，无法稳定获取文章。
- **snscrape / twint**：针对 X/Twitter 的免登录旧方案已失效。
- **各类伪造签名 / 强制注入私人 Cookie 的社媒爬虫**：极易触发平台风控与封号，严禁未经用户同意启用。
