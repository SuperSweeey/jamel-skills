# Meta Muse 原生空间（Spaces）深度融合指南

本指南专门用于把 **Job Radar** 原生融入 **Meta Muse（个人 AI 智能体）**，而不是把它当成一个孤立的本地脚本插件。

> **核心原则**：一旦当前宿主是 **Meta Muse**（能创建常驻 Mini-App Space、自带后端持久化存储、后台 Cron / `/loop`、Secure VM 安全云浏览器、Memory 与 Approval Gates），**立刻切换至 `Mode M`**——**不再交付静态 `dashboard.html`、不再生成 `.bat` / `.command` 启动器、不再要求用户折腾操作系统计划任务**，而是直接为用户创建并固定一个**仅本人私有、全交互可点的原生「岗位数据中枢」空间**。

---

## 一、Mode M 两个子模式与原生原语映射

| 子模式 | 宿主能力特征 | 融合方式 |
| :--- | :--- | :--- |
| **Mode M1 · Muse + 安全虚拟机/脚本** | 宿主可运行 Python 3.9+ 并操作隔离工作目录 `<MUSE_WORKSPACE>` | 运行 `scripts/init_workspace.py`、`probe_runner.py`、`pre_screen.py`、`verify_shift.py`、`hub_cli.py`，并将**原生私有全栈 Space（`岗位数据中枢`，slug: `job-radar-hub`）**直连 SQLite 后端与 `USER_SYNC.md` |
| **Mode M2 · 纯消费端对话版 Muse** | 无外部 Skill 文件安装按钮，或仅通过对话/Spaces/内置浏览器交互 | 直接使用 [muse-space-prompt.template.md](../assets/templates/muse-space-prompt.template.md) 的 5 段式全栈构建词条，由 Muse 原生建库建空间、用内置后台 Cron 每日巡检、用内置安全浏览器配合人工终审完成半自动网申 |

### Job Radar 概念 → Meta Muse 原生原语映射表

| Job Radar 模块 | 桌面/CLI Agent 做法 | Meta Muse 原生融合做法（Mode M） |
| :--- | :--- | :--- |
| **可视化空间** | 静态 `reports/dashboard.html` + `hub_web.py` + `.bat` | **Muse Space（Mini-App）**，名称「`岗位数据中枢`」，slug `job-radar-hub`，固定到侧边栏/主标签；**严格仅自己可见，绝不公开发布（Never Publish Publicly）** |
| **持久化数据层** | 本地 SQLite `job_hub.db` | **Space Automated SQLite Backend**（Mode M1 可直接同步 `job_hub.db`），默认每页 20 条服务端分页 |
| **每日自动侦测** | `schtasks` / `launchd` / `crontab` | **Muse 原生后台定时（Cron / `/loop`）**，按用户确认时间点后台静默巡检并自动刷新 Space |
| **动态网页补抓** | Playwright MCP / `human_relay.py` | **Secure VM Cloud Browser**（可选授权本机设备浏览器，严守不落盘下载与用完关标签红线） |
| **长期规则与偏好** | `config/profile.yaml` + `USER_SYNC.md` | **Muse Memory / Goals** 持久化核心偏好与已投名单，同时保持 `USER_SYNC.md` 同步（Mode M1） |
| **账号登录与密码** | 用户本地手动登录 | **Muse Secure Credentials Store**（模型不直接接触明文密码） |
| **提交前审批与接管** | 终端人工确认 | 权限模式设为 **`Always Ask`**；遇登录/验证码/短信校验立即请用户 **`Take control of the browser`**；**最终提交前强制人工终审** |

---

## 二、一发词条自动接管协议（Zero-Friction Activation Protocol）

当用户在 Meta Muse 中发送本 Skill 仓库链接、贴入 `SKILL.md`，或粘贴 [MUSE_QUICKSTART.md](../MUSE_QUICKSTART.md) 里的启动词条时，Muse **必须自动理解用户意图并按下列 7 步完成接管**：

1. **识别 `Mode M` 并在同一轮回复中立刻主动开口提问**：
   - **严禁**只回复“已下载完成，你需要我做什么”就停下来被动等待用户追问；
   - 先用一句话告知用户已自动进入 Meta Muse 原生空间模式（无需本地 HTML 或启动脚本，配置确认后直接建立并固定私有的「岗位数据中枢」空间）；
   - 检查是否已存在 `job-radar-hub` 空间：若已存在，优先增量同步/更新，绝不清空历史数据与人工决策；若不存在，立刻紧接着发出首次配置提问。
2. **完成 6+1 板块引导访谈（一次性清晰分模块问全）**：
   - 依 [onboarding-guide.md](./onboarding-guide.md) 收集：① 学历/届别/专业与代码；② 意向城市、一票否决与例外白名单、`inspect_never_drop` 重点亲检赛道、已报名单位及别名；③ 信息源勾选与按报考倾向主动推荐官网（含 9 个默认公开聚合平台 + 主动检索目标城市/行业官网）；④ 浏览器与采集阶次授权；⑤ 每日定时频率与时间点；⑥ 空间名称与通知偏好；⑦ **可选：L2 脱敏简历素材库（教育/实习/项目/开放题）**。
   - **L3 极密红线**：严禁让用户在聊天里直接粘贴身份证号、密码、Cookie 或银行卡号；网申登录交由 **Secure Credentials Store**，身份证/手机号/短信验证等在网申现场通过 **Take control of the browser** 输入。
3. **确认门禁（硬约束）**：
   - 用简洁清单回显全部条件、信息源清单、定时时间与空间隐私策略，**等用户明确回复「确认」后**再落盘并创建空间。
4. **初始化数据与自动创建私有空间（`job-radar-hub`）**：
   - 若为 **Mode M1**：先运行 `python scripts/init_workspace.py --data-dir "<DATA_DIR>" --from-json "<answers.json>"` 生成脱敏配置、SQLite 库与 `apply-kit/resume_profile.yaml`；
   - 按 [muse-space-prompt.template.md](../assets/templates/muse-space-prompt.template.md) 与 **[space-ui-design-spec.md](../assets/templates/space-ui-design-spec.md)（强制 1:1 复刻 `scripts/ui_builder.py` 的 CSS 变量、分段胶囊导航、2 列待决策网格、4 列+4×2 数据概览和 5:7 双轴漏斗图，严禁自行换色、改单列或在首页顶部放多行配置大框）** 规格**直接创建并固定**全栈私有 Space（显示名「`岗位数据中枢`」，slug `job-radar-hub`，**严禁开启公开分享链接**）。
5. **注册原生后台定时与长期记忆**：
   - 使用 Muse 原生 Cron / `/loop` 按用户确认的 `mode`、`times` 与 `Asia/Shanghai` 时区注册每日自动侦测任务（无声写入空间，有新增「明确符合 / 重点亲检」才发摘要提醒）；
   - 将「开口先读空间活库 / 不覆盖人工锁定状态 / 已报名单位门禁 / 重点赛道不静默淘汰 / 投递提交前必须 Always Ask 人工终审 / 严禁把 L3 写入空间或记忆」写入持久记忆与 Goals。
6. **执行首次巡检并刷新空间**：
   - 运行首轮探测 → 校验完整度与阻塞态（遇验证码立刻停止标注 `blocked_captcha`，绝不尝试破解）→ 刷新空间与 `USER_SYNC.md`，告知用户可以直接打开侧边栏的 **「岗位数据中枢」** 点选决策。
7. **衔接投简历闭环（待投递 → 半自动网申 → 已投追踪）**：
   - 当用户在空间中把任意岗位标记为 `意向投递`（`待投递`）或对话说「帮我投这个岗位」时，按 [resume-and-apply-guide.md](./resume-and-apply-guide.md) 引导完成：检查 L2 简历素材 → 生成定制修改稿与填表摘要 → Secure VM 浏览器填表（遇登录/验证码交用户接管）→ **提交前停下终审** → 投完立即转 `已投递·等通知` 并启用已报名单位门禁。

---

## 三、给 Muse 使用者的 3 条实用安全建议

1. **权限模式设为 `Always Ask`**：在 `Settings > Permissions` 中保持提交表单、发送邮件与敏感操作须人工确认，避免误投或错发。
2. **善用活动日志（Activity Log）**：每次后台定时巡检或辅助填表后，可随时核查活动日志与空间「巡检归档」页。
3. **本机设备浏览器卫生红线**：若授权 Muse 借用本机已登录浏览器补抓动态网页，只开独立工作标签页、用完即关、不在本机目录静默落盘附件（拿到直链交回云端脚本拉取解析）。
