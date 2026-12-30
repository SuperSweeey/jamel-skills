# 全平台 Personal Agent 一页接入指南（PERSONAL_AGENT_QUICKSTART）

不管你用的是 **OpenAI Dots、Meta Muse、OpenClaw、Manus、Claude Cowork、阿里千问 QwenPaw / QwenWork、字节扣子空间、蚂蚁灵光、小红书点点**，还是 **Antigravity / Cursor / Codex / Gemini CLI**，只需挑下面适合你的一种方式，**Job Radar** 会自动识别你的平台能力并切换为最顺滑的原生体验。

---

## 一、3 种零门槛接入方式

### 方式 A · 云端 / 个人智能体（发一行链接即主动启动）
适合：**OpenAI Dots、Meta Muse、Manus、字节扣子空间** 等支持读取链接或联网的 PA。

直接复制发送下面**这一行**：
```text
下载并启用这个 skill：https://github.com/SuperSweeey/jamel-skills/tree/main/job-radar
```
收到后它会在**同一轮主动开口**，切到原生空间模式（`Mode P`，不丢给你本地 `.html` 或 `.bat`），分项问清专业、意向城市、信息源和巡检时间，确认后自动为你建好私有空间「岗位数据中枢」并开启后台定时。

### 方式 B · 兼容 `agentskills.io` / `skills.sh` 的本地或自托管 PA（一行命令）
适合：**OpenClaw、Claude Code / Cowork、QwenPaw、Antigravity、Cursor、Codex、Gemini CLI**。

```bash
npx skills add SuperSweeey/jamel-skills --skill job-radar
```
装好后对你的 Agent 说一句：`帮我启用 job-radar 并开始首次配置`。  
你也可以让它先做宿主能力自检与专属定时指令生成：
```bash
python scripts/doctor.py --host auto
python scripts/setup_schedule.py --data-dir ./job-radar-data --print-agent-prompt --host <dots|muse|openclaw|manus|claude-cowork|qwenpaw|coze>
```

### 方式 C · 纯消费端 / 无法访问 GitHub 时的零链接粘贴版
适合：网络受限或没有外部安装按钮的 **ChatGPT Dots (Plus)、消费版 Meta Muse、蚂蚁灵光 2.0、小红书点点、字节小豆、腾讯小元** 等。

打开 [personal-agent-space-prompt.template.md](./assets/templates/personal-agent-space-prompt.template.md)，把里面的构建词条整段复制发给你的 PA 即可零链接搭建私有空间与安全投递闭环。

---

## 二、各主流 PA 2 行顺滑贴士

- **OpenAI Dots**：工作区在 *Plugins / Settings → Skills* 上传 `SKILL.md`（Plus/Pro 可贴进 Project 指令）；建好私有 **ChatGPT Space** 协作页后可用 `@dot` 随时召唤；遇验证时点 **`Take over`**，填完点 **`Return control`**。
- **Meta Muse**：发送方式 A 一行即可；空间 slug 固定 `job-radar-hub`（**绝不公开发布**），权限保持 **`Always Ask`**，登录托管于 **`Secure Credentials Store`**（详参 [MUSE_QUICKSTART.md](./MUSE_QUICKSTART.md)）。
- **OpenClaw**：推荐用 **Gateway Cron** 跑固定班次，若配进 **`HEARTBEAT.md`** 无新增时只回 `HEARTBEAT_OK` / `NO_REPLY` 防刷屏；看板优先用原生 **`canvas`** 工具渲染。
- **Manus**：用 **Manus Cloud Web App** 托管私有看板，**Scheduled Tasks 2.0** 选「同任务续跑」以保留历史上下文；强登录站可切 **Browser Operator** 插件接管。
- **Claude Cowork**：`SKILL.md` 配 Connectors（Notion / Google Drive / Slack）同步数据；注意仅云端 Connector 的定时可关机运行，读写本地文件夹时需保持桌面端打开。
- **QwenWork / QwenPaw**：放入 `~/.qwenworkcn/skills/job-radar/` 或挂进 QwenPaw，配合 `qwenpaw cron create` 定时与钉钉/飞书/QQ 推送（无新增静默）。
- **扣子空间 / 蚂蚁灵光 / 小红书点点**：零脚本模式（`Mode P2`），导入规则或粘贴方式 C 词条，直接用平台「空间/持续管事」列表盯防新增与截止提醒。

---

## 三、跨 PA 通用「帮我投简历」3 句口令

1. **检查待投队列与简历素材**：
   > 「打开我的岗位数据中枢，按截止日期列出『待投递』岗位，并检查我的脱敏简历素材还缺什么。」
2. **启动安全半自动网申（提交前必停下终审）**：
   > 「请帮我准备投递『<单位名> · <岗位名>』。先核对是否过期或已报过名，再结合 JD 给出简历微调建议和开放题草稿，然后用你的安全浏览器打开官方原文填好 L2 基础与经历栏。遇登录、短信/图形验证或身份证/手机号等 L3 字段立刻停下让我接管浏览器（Take over / Take control）；**严禁自动点击最终提交（Always Ask / Auto-Review）**，填完给我核对摘要终审。」
3. **投后自动闭环追踪**：
   > 「这个岗位我已提交成功（备注：<简历版本/预计笔试时间>），请把它改为『已投递·等通知』，加入已投追踪与别名门禁，并在待办里记下后续笔面试跟进。」

---

> 深度适配细节：[personal-agents-adapters.md](./references/personal-agents-adapters.md)｜Meta Muse 专篇：[muse-native-integration.md](./references/muse-native-integration.md)｜简历与网申安全：[resume-and-apply-guide.md](./references/resume-and-apply-guide.md)｜隐私红线：[privacy-and-compliance.md](./references/privacy-and-compliance.md)
