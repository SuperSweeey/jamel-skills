# 简历准备、个人信息安全分级与安全网申投递指南

本指南补齐 **Job Radar** 的下半场闭环：从空间/看板里的 **`意向投递（待投递）`** 岗位出发，安全地整理个人简历素材、生成 JD 定制修改稿、引导 **Meta Muse** 或其他带浏览器权限的 Agent 半自动填表网申，并在人工终审提交后自动转入 **`已投递·等通知`** 与笔面试追踪。

---

## 一、个人信息三级隔离（先分清什么能给 AI，什么不能）

| 级别 | 典型字段 | 允许存放位置 | 严禁行为 |
| :--- | :--- | :--- | :--- |
| **L2 · 脱敏简历素材库** | 目标岗位、意向城市、到岗时间、教育背景（学校层次/专业/时间/排名）、实习/工作经历（STAR 量化）、科研项目、获奖、技能证书、自我评价、开放题素材、简历版本号 | `DATA_DIR/apply-kit/resume_profile.yaml`（过 `privacy_guard.py` 校验） | 严禁混入真实身份证号、手机号、邮箱、家庭住址、账号密码 |
| **L3 · 极密网申隐私** | 真实姓名、18 位身份证号、准考证号、11 位手机号、个人邮箱、家庭住址、紧急联系人、网申账号密码、证件照、完整 PDF 简历原件 | **Meta Muse**：`Secure Credentials Store` + 平台私密文件区 + 网申现场 `Take control of the browser` 手输<br>**桌面 Agent**：`.gitignore` 隔离的 `DATA_DIR/private-local/`（绝不进 Git/云盘）或当次对话临时提供 | **严禁**写入 Git 仓库、`config/profile.yaml`、`apply-kit/resume_profile.yaml`、`USER_SYNC.md`、公开空间或外部 Webhook |

> 💡 **快速启动模板**：[resume-profile.template.yaml](../assets/templates/resume-profile.template.yaml)（`init_workspace.py` 初始化时会自动在 `DATA_DIR/apply-kit/resume_profile.yaml` 生成并校验）。

---

## 二、5 步安全投简历闭环流程

### Step 1 · 引导用户完善 L2 脱敏简历素材库
Agent 按顺序分批问清以下 5 项（**用户随时可跳过暂未准备好的项**），写入 `DATA_DIR/apply-kit/resume_profile.yaml` 并自动过 `privacy_guard.py` 扫描：
1. 求职意向（目标岗位方向、城市、最早到岗时间、期望薪资范围）；
2. 教育经历（学校层次、学历学位、专业、起止年月、GPA/排名、核心课程）；
3. 实习/工作与项目经历（时间、机构类型、角色、**量化成果 STAR 句式**）；
4. 获奖、技能与硬门槛证书（外语等级、编程/工具栈、从业资格等）；
5. 常用网申开放题底稿（职业规划、为什么选本单位、优势与不足、最有成就感的项目）与不同版本简历清单（只记文件名与侧重方向，如「后端通用版」「金融科技版」）。

### Step 2 · 核查待投队列并生成单岗填表包（`hub_cli.py apply-prep`）
```bash
# 查看「待投递」队列（按截止日期升序）及简历素材准备状态
python "<SKILL_DIR>/scripts/hub_cli.py" --data-dir "<DATA_DIR>" apply-prep

# 为指定岗位生成定制化填表核对稿（apply-kit/drafts/fill-<job_key>.md）
python "<SKILL_DIR>/scripts/hub_cli.py" --data-dir "<DATA_DIR>" apply-prep <job_key>
```
脚本会自动完成：
- 检查 **`expired_warning`**（是否已过截止日期）；
- 检查 **`already_applied_warning`**（是否命中已报名单位及别名门禁，防重复投递）；
- 检查 `resume_profile.yaml` 隐私合规（命中 L3 立刻拒绝）；
- 产出 **`apply-kit/drafts/fill-<job_key>.md`**，内含：岗位信息核对表、L2 脱敏素材复制区、L3 现场填写核对清单、提交前终审门禁、以及可直接复制发给 Muse 的 **`muse_apply_prompt`** 与投后闭环命令。

### Step 3 · 引导 Personal Agent（Dots / Muse / Manus / OpenClaw 等）安全半自动网申（HITL 六条铁律）
在 **Mode P / Mode M（OpenAI Dots、Meta Muse、Manus、OpenClaw、Claude Cowork、QwenPaw）** 或其他具备浏览器操作能力的 Agent（Antigravity / Playwright MCP）中，**严格遵守 6 条人机协同铁律**：

1. **先核有效期与门禁**：已过期或已报名同单位时先停下提醒用户，禁止盲投。
2. **严核官方域名**：只打开 `source_url` 对应的官方网申域名（若从汇总站跳转，先确认落地页属于招聘单位官方域）。
3. **仅自动填 L2 与已授权素材**：按填表稿填写教育经历、实习/项目、技能证书、自我评价与开放题定制回答；上传用户指定的简历版本（如在平台私密文件区或本地隔离目录中提供）。
4. **登录、验证码、L3 字段立即交接（`Take over` / `Take control of the browser` / Browser Operator）**：
   - 登录优先使用平台凭据保险库（如 Meta Muse **`Secure Credentials Store`**）；
   - 只要遇到**短信验证码、图形/滑块验证码、人脸核验、或未托管的 L3 敏感信息（身份证/家庭住址/银行卡/紧急联系人）**，立刻暂停并提示用户接管浏览器（Dots 点 **`Take over`** / 完成后 **`Return control`**，Muse 点 **`Take control of the browser`**，Manus 可切 **Browser Operator**）亲自填写，**严禁破解或绕过任何验证门禁**。
5. **最终提交前强制人工终审（Mandatory Pre-Submit Gate）**：
   - 权限模式保持 **`Always Ask`** 或经 **Auto-Review Safety Gate** 拦截确认；
   - **严禁 Agent 擅自点击「提交 / 确认报名 / 交卷」最终按钮！**
   - 填完后必须输出一份清晰的「填表核对摘要」（单位、岗位、所选简历版本、主要经历与开放题摘要、是否有留空/待确认项），等用户回复「确认提交」或由用户亲自点击最终提交。
6. **零经历造假**：不得为了贴合 JD 编造任何不存在的学历、GPA、实习时间、项目成果或资格证书；只允许优化措辞、调整排序与突出真实相关经历。

### Step 4 · 无浏览器 Agent 降级方案（Mode B / C / D）
当宿主没有浏览器操作权限时，不卡死、不假装能投：
1. 运行 `hub_cli.py apply-prep <job_key>` 生成 **`apply-kit/drafts/fill-<job_key>.md`**（纯对话 Mode D 直接在聊天中输出结构化填表卡片）；
2. 按「JD 匹配建议 + 一键复制教育/经历/开放题答案 + 现场 L3 清单」提示用户，用户 3 分钟粘贴完成官网网申；
3. 用户回复「已提交」后立即进入 Step 5 闭环。

### Step 5 · 投后自动闭环追踪
确认用户已完成提交后，立刻执行：
```bash
python "<SKILL_DIR>/scripts/hub_cli.py" --data-dir "<DATA_DIR>" apply "<单位名>" --job-key <job_key> --aliases "<常用简称A,简称B>" --note "简历版本:<V1>｜已提交待通知"
```
自动完成：
- 将该岗位流转为 **`已投递·等通知`**（`decision = 已决策·报`、`apply_status = 已报名`）；
- 写入 **`applied_units`** 并激活**已报名单位门禁**（此后只追踪笔试/面试/准考证/成绩动态，不再重复推报名）；
- 提醒将后续笔试/面试/资格复审节点登记入 **`todos_deadlines`**；
- 即时同步刷新 Meta Muse 私有空间「`岗位数据中枢`」或 `USER_SYNC.md` / `dashboard.html`。
