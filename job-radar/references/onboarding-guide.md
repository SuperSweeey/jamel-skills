# 首次使用交互式引导指南（Onboarding Interview Guide）

> 当工作区尚无 `config/profile.yaml` 时，Agent **必须先运行 `python scripts/doctor.py --json`** 探测当前环境能力，然后用清晰、分模块、一次不遗漏的方式把下列 6 组问题问清楚，再调用 `init_workspace.py --from-json <answers.json>` 落地配置。

---

## 一、提问原则

0. **先判自身运行模式（Mode A/B/C/D）**：提问前先确认当前宿主能否运行 Python、能否操作浏览器、能否设定时（详参 [agent-capability-fallback.md](./agent-capability-fallback.md)）。**禁止向用户推销当前宿主根本执行不了的武器或定时方式**（例如无桌面权限的 Agent 直接说明 T4 不适用、无浏览器时坦诚说明 T3 将改由「人机接力清单」补充，纯对话无脚本 Agent 直接跳过本地路径与 CLI 选项）。
1. **分批或结构化一次性问清**（若宿主支持多选题工具优先用交互选项，纯对话 Agent 则用编号清单让用户一次回复即可），不要漏掉关键维度，也不要问身份证号、手机号、密码、Cookie 等 L3 极密隐私。
1. **智能补全但必经确认**：如果用户只说了专业名称（如“计算机科学与技术”“法学”“金融学”），不知道教育部学科代码，Agent 应先查 [screening-rules-guide.md](./screening-rules-guide.md) 自动补出精准代码与上位大类代码，再**显式列出来请用户确认**。
2. **如实告知武器能力，缺工具直接给 GitHub 下载清单**：根据 `doctor.py` 结果告诉用户当前电脑/Agent 支持 T1–T4 哪几种爬取方式；如果用户几乎什么额外工具都没有（缺浏览器/缺 PDF/缺 OCR/缺订阅器），附上 [github-tools-catalog.md](./github-tools-catalog.md) 或 `bootstrap_tools.py --list` 里对应的 GitHub 仓库与下载命令让用户按需自行下载装配。

---

## 二、必问的 6 大板块清单

### 板块 1：个人基本画像与专业边界
- **学历层次**：本科 / 硕士研究生 / 博士研究生 / 大专
- **求职身份与届别**：应届生请确认毕业年份（如 `2027` 届，是否包含择业期）；社招/在职请说明工作年限
- **专业名称与代码**：精确专业名称（本硕不同时可同时列出），由 Agent 匹配出学科代码（如 `081201`）与上位大类/门类（如 `计算机类`、`0812`、`工学门类`），确认**哪些大类算符合、哪些平行学科明确不算**
- **政治面貌与关键证书**：是否党员/团员？已持有哪些硬门槛证书（如教师资格证、法律职业资格证、CPA、英语六级等）？

### 板块 2：筛选偏好、一票否决与“重点亲检”赛道
- **意向城市 / 地域**：想去的省市或“全国不限”
- **一票否决红线（Blacklist）**：明确不想看的岗位/行业/性质（默认含实习、销售、纯劳务派遣；可按需增减，如“商业银行”“教培”“驻外”等）
- **例外白名单（Whitelist）**：有没有表面命中否决词但其实想保留的例外？（例如排除“银行”但保留“人民银行/政策性银行”，或排除“外包”但保留“某直属研究院”）
- **重点关注「亲检不静默淘汰」赛道（强烈推荐）**：
  - 询问用户：“有没有一类你**绝对不想让 AI 替你私下过滤掉**的梦中情企或重点行业？（例如头部科技厂、科研院所、部委事业单位、特定行业名企等）”
  - 命中的单位/来源会进入 `inspect_never_drop` 轨：**AI 仍会如实给出初判标签与原因，但绝不静默丢弃，一律附上专业要求原文与直达链接送你亲自拍板。**
- **已报名单位（Applied-Unit Gate）**：目前已投递或确认已报名的单位名称及常用简称/别名（命中后自动转「已报追踪态」，只追笔试/面试/成绩通知，不再重复推报名）。

### 板块 3：信息源推荐与自定义网址（先配齐确认，再干活！）
- **内置 9 个默认公开聚合平台包**：展示 `pack_aggregators.yaml` 中的 9 个公开平台（国聘网、人社部事业单位平台、国家大学生就业服务平台 24365、公考雷达、DeepAha、SMA-Wiki、**粉笔官网、中公教育官网、华图教育官网**），让用户逐个勾选保留/关闭（或选纯净空白包全自定义）。
- **按用户报考倾向主动推荐 + 联网发现官网**：
  1. Agent 必须根据板块 1/2 中用户的意向行业、报考方向和意向城市，主动运行：
     `python "<SKILL_DIR>/scripts/hub_cli.py" source recommend --tracks "<如银行,考公>" --cities "<如北京,杭州>"`
  2. 把推荐出来的核验官方网址（例如想考银行 → 工农中建交邮招及央行官网；考公 → 国考局与人社平台；国企 → 国网/南网/中石油/中石化；高校科研 → 高校人才网）**逐条列给用户挑选**；
  3. 若当前宿主支持联网搜索，**主动用 `proactive_search_queries` 去搜一遍该城市/细分领域的官方招聘网站**（例如当地城商行/农商行官网、省人事考试网、目标高校人事处），整理成带官网直链的候选清单交用户勾选！
- **自定义网址与订阅**：询问用户自己平时常看的**目标企业校招官网、高校就业网、地方人社官网、公开 RSS 订阅地址、微信公众号名或社媒搜索关键词**（直接贴链接或名字即可）。
- **配置锁定门禁**：必须等用户确认最终信息源清单与全部条件后，才写入 `config/` 并开始首次爬取！

### 板块 4：四阶武器库选择（结合 `doctor.py` 输出）
向用户简要说明本系统提供的 4 种爬取方式（详参 [weapons-playbook.md](./weapons-playbook.md)）并让用户拍板开启哪些：
- **T1 纯程序直连 + RSS + 附件拆表**：零依赖、最快最稳，**默认开启**
- **T2 开源订阅器 / 搜索引擎 / 免登录高鲜度源**：是否允许用搜索引擎反查？是否有自托管 `we-mp-rss` 服务地址或本地 `XHS-Downloader` 路径？
- **T3 无头浏览器 / Agent 浏览器渲染**：遇到动态加载、分页、JS 壳网页时，是否允许调用当前 Agent 浏览器或本地 Playwright 补抓？
- **T4 本机已登录浏览器（默认关闭）**：遇到强登录墙/社媒“最新”搜词时，是否授权调用本机浏览器？（若授权，严格遵守不落地下载、用完关标签的卫生铁律）

### 板块 5：每日定时侦测频率与运行时间
必须问清楚用户的作息与自动化期望：
- **执行频率**：每天固定扫描 / 每隔几天（如每 2 天）/ 仅工作日（周一至周五）/ 仅手动对话触发？
- **每天具体时间点**：每天跑几次、分别几点？（常用推荐：上午 `10:00` + 下午 `16:30`，或增加深夜 `00:15` 静默兜底）
- **调度方式**：使用当前 Agent 自带定时（如有），还是让脚本生成本机定时任务（Windows 任务计划 / macOS launchd / Linux crontab）？

### 板块 6：个人可视化空间、存档展示与推送偏好
- **全平台 Personal Agent 原生空间（Mode P / 兼容 Mode M）**：若当前宿主是 **OpenAI Dots、Meta Muse、Manus、OpenClaw、Claude Cowork、QwenPaw / QwenWork、扣子空间、蚂蚁灵光、小红书点点** 等，**不要交付本地 `dashboard.html` 或 `.bat` 启动器**，直接按 [personal-agents-adapters.md](./personal-agents-adapters.md) 与 [personal-agent-space-prompt.template.md](../assets/templates/personal-agent-space-prompt.template.md)（Meta Muse 专篇见 [muse-native-integration.md](./muse-native-integration.md)）创建并固定仅本人私有的原生空间「`岗位数据中枢`」（slug: `job-radar-hub`）。
- **其他支持建空间的个人 Agent**：按 [visual-space-blueprint.md](./visual-space-blueprint.md) 创建仅本人可见的 6 标签「岗位数据中枢」空间（首页先呈现「待决策队列」与「数据概览」当日采集指标及状态分布，其余标签为：全部岗位 / 已投追踪 / 信息源管理 / 待人工复核 / 巡检归档）。
- **桌面/CLI 环境静态归档看板**：确认每次跑完自动刷新双击即开的全交互静态看板 `reports/dashboard.html`，需要时可运行 `hub_cli.py serve` 打开本地 6 标签交互网页。
- **可选通知推送**：是否需要配置飞书 / 钉钉 / 企业微信 / 通用 Webhook 在每日抓到新匹配岗位时自动发消息？

### 板块 7（可选）：简历与网申资料包准备（用于后续投简历）
- **仅收集 L2 脱敏素材**（存入 `DATA_DIR/apply-kit/resume_profile.yaml`，详参 [resume-and-apply-guide.md](./resume-and-apply-guide.md)）：目标岗位方向、教育经历（学校层次/专业/时间/排名）、实习/项目 STAR 量化要点、技能证书、通用开放题底稿与简历版本名称；用户可先跳过，后续随时补充。
- **严禁收集 L3 极密信息**：不要让用户在对话中直接粘贴真实身份证号、手机号、住址、银行卡、密码或 Cookie；后续在 Meta Muse 网申时统一通过 **`Secure Credentials Store`** 和 **`Take control of the browser`** 现场填写。

---

## 三、传给 `init_workspace.py --from-json` 的标准输入格式

Agent 收集完用户回答后，整理为如下 JSON 写入临时文件（注：`selected_recommended_keys` 省略或留空 `[]` 表示全选该赛道推荐源，填写具体 `source_key` 数组则仅导入所选源），再执行：
`python "<SKILL_DIR>/scripts/init_workspace.py" --data-dir "<DATA_DIR>" --from-json "<answers.json>"`

```json
{
  "data_dir": "./job-radar-data",
  "starter_pack": "aggregators",
  "disabled_pack_sources": [],
  "recommended_tracks": ["bank_finance"],
  "selected_recommended_keys": [],
  "candidate": {
    "nickname": "小王",
    "education_level": "硕士研究生",
    "graduation_year": 2027,
    "work_years": 0,
    "political_status": "中共党员",
    "certificates": ["英语六级"]
  },
  "major": {
    "exact_names": ["计算机科学与技术", "软件工程"],
    "codes": ["0812", "081201", "0854", "085404"],
    "broad_categories": ["计算机类", "电子信息类", "工学门类"],
    "ambiguous_terms": ["电子信息"],
    "ineligible_examples": ["土木工程", "汉语言文学"]
  },
  "preferences": {
    "target_cities": ["北京", "杭州", "上海"],
    "target_industries": ["科研院所", "头部科技厂", "央国企科技岗"],
    "notes": "优先研发/算法/后端岗"
  },
  "category_veto": {
    "intern": ["实习生", "实习岗"],
    "sales": ["销售代表", "电话销售", "销售顾问"],
    "outsource": ["纯劳务派遣", "外包驻场"]
  },
  "veto_whitelist": ["国家电网", "中电科"],
  "inspect_never_drop": {
    "enabled": true,
    "unit_keywords": ["研究院", "实验室", "研究所"],
    "source_tiers": ["top1"]
  },
  "applied_units": [
    {"name": "示例研究院", "aliases": ["示例所"], "note": "2026-11-20 已网申"}
  ],
  "custom_sources": [
    {
      "name": "清华大学就业信息网",
      "platform": "website",
      "source_type": "official_site",
      "priority_tier": "top1",
      "entry_url": "https://career.tsinghua.edu.cn/"
    }
  ],
  "weapons": {
    "T1": {"enabled": true},
    "T2": {"enabled": true, "we_mp_rss_base_url": "", "xhs_downloader_path": "", "allow_search_engine_fallback": true},
    "T3": {"enabled": true, "mode": "auto"},
    "T4": {"enabled": false}
  },
  "schedule": {
    "mode": "daily",
    "interval_days": 1,
    "times": ["10:00", "16:30"],
    "timezone": "Asia/Shanghai",
    "runner_type": "agent_native",
    "auto_open_dashboard_in_browser": false,
    "webhook": {"enabled": false, "provider": "generic", "url": ""}
  },
  "visual_space": {
    "mode": "auto",
    "space_name": "岗位数据中枢",
    "private_only": true
  }
}
```
