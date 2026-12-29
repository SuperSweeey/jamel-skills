# Meta Muse 一句话接入指南（MUSE_QUICKSTART）

把 **Job Radar** 发给 **Meta Muse** 后，Muse 会自动识别自己是原生空间宿主（`Mode M`），**不会丢给你一个本地 `.html` 或 `.bat` 文件**，而是直接：
1. 引导你完成专业、偏好、信息源和作息配置；
2. 为你创建并固定一个**仅自己可见的全交互私有空间「岗位数据中枢」（`job-radar-hub`）**；
3. 配好每日后台定时巡检与去重归档；
4. 在你选定「待投递」岗位后，安全引导你完成**定制简历要点 → 半自动网申填表 → 人工终审提交 → 投后追踪闭环**。

---

## 方式 A：直接发 GitHub 链接一句话激活（推荐，适合支持读链接/仓库的 Muse）

把下面整段直接发给 Muse：

```text
请帮我接入并启用开源 Skill「job-radar」：https://github.com/SuperSweeey/jamel-skills/tree/main/job-radar
先阅读仓库里的 SKILL.md、references/muse-native-integration.md、assets/templates/muse-space-prompt.template.md 和 references/resume-and-apply-guide.md。
请自动切换到 Meta Muse 原生空间模式（Mode M）：
1. 不要给我生成本地 HTML、.bat 或系统计划任务；
2. 先分板块问清我的专业代码、学历届别、意向城市、筛选红线、重点亲检赛道、已投单位、信息源偏好（按我的报考倾向主动推荐官网）和每日巡检时间；
3. 经我确认后，直接帮我创建并固定仅自己可见的私有全栈空间「岗位数据中枢」（slug: job-radar-hub），设置后台每日自动巡检并写入长期记忆；
4. 同时问我是否要准备脱敏简历素材库（L2），以便后续选定「待投递」岗位时帮我安全辅助网申（记住：严禁让我把身份证、密码等 L3 极密信息发在聊天里；最终提交前必须 Always Ask 让我终审）。
```

---

## 方式 B：纯消费端 Muse 零链接粘贴即用版（无需读外部仓库）

如果你的 Muse 无法直接访问 GitHub 仓库，直接打开 [muse-space-prompt.template.md](./assets/templates/muse-space-prompt.template.md)，把里面的英文/中文构建词条整段复制发给 Muse 即可。Muse 会立刻：
- 暂停并先问你求职画像与关注站点；
- 经你确认后创建并固定私有交互空间「`岗位数据中枢`」；
- 按你选的时间设好每日后台巡检；
- 随时接受你的投简历指令并遵守 `Always Ask` 安全门禁。

---

## 方式 C：日常让 Muse 帮忙投简历的 3 句常用口令

1. **查看待投队列与检查简历素材**：
   > 「打开我的岗位数据中枢，看看『待投递』队列里按截止日期排序有哪些岗位，并检查我的脱敏简历素材还缺什么。」
2. **启动安全半自动网申（提交前必停下终审）**：
   > 「请帮我准备投递『<单位名> · <岗位名>』。先核对是否过期或已报过名，再根据 JD 给我简历微调建议和开放题草稿，然后用你的安全浏览器打开官方原文帮我填好基础与经历栏。遇到登录、短信验证码、图形验证或身份证/手机号等 L3 字段时立刻停下让我 Take control of the browser 填写；**严禁自动点击最终提交**，填完把核对摘要发我终审。」
3. **投完自动闭环追踪**：
   > 「这个岗位我已经提交成功了（备注：<如投递版本号/预计笔试时间>），请把它改为『已投递·等通知』，加入已投追踪与别名门禁，并在日程/待办里提醒我后续笔面试节点。」

---

> 更多细节见：[muse-native-integration.md](./references/muse-native-integration.md)（原生空间融合规范）｜[resume-and-apply-guide.md](./references/resume-and-apply-guide.md)（简历与安全网申全流程）｜[privacy-and-compliance.md](./references/privacy-and-compliance.md)（L1/L2/L3 隐私分级）。
