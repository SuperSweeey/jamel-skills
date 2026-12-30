# jamel-skills

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](./LICENSE)

我自己打造并日常使用的 Skill 仓库。

## Included Skills

- `universal-transcriber`：面向多平台视频链接的下载、转录和分发工作流
- `material-search-assistant`：按文案自动组织可剪辑素材包的工作流
- `disk-cleaner`：基于 WizTree CSV 的安全磁盘清理与 Junction 迁移 Skill
- `job-radar`：全平台 Personal Agent（OpenAI Dots、Meta Muse、OpenClaw、Manus、Claude Cowork、QwenPaw、扣子空间等）求职侦测、原生空间集成、数据中枢与安全投简历 Skill

## disk-cleaner

路径：[`disk-cleaner/`](./disk-cleaner)

这个 skill 的核心原则是：

- 不让 AI 直接扫硬盘
- 只读 WizTree 导出的 CSV 做分析
- 所有删除和迁移动作都要用户确认
- 支持 Junction 迁移、校验和回滚

## job-radar

路径：[`job-radar/`](./job-radar)

这个 skill 支持：

- **全平台 Personal Agent 原生融合（Mode P / 兼容 Mode M）**：适配 **OpenAI Dots、Meta Muse、Manus、OpenClaw、Claude Cowork、QwenPaw / QwenWork、扣子空间、蚂蚁灵光、小红书点点** 等；发送 `下载并启用这个 skill：https://github.com/SuperSweeey/jamel-skills/tree/main/job-radar` 或运行 `npx skills add SuperSweeey/jamel-skills --skill job-radar` 即自动主动引导并建好私有「岗位数据中枢」空间（无需本地 HTML / `.bat`），详参 [`job-radar/PERSONAL_AGENT_QUICKSTART.md`](./job-radar/PERSONAL_AGENT_QUICKSTART.md) 与 [`job-radar/MUSE_QUICKSTART.md`](./job-radar/MUSE_QUICKSTART.md)
- **四阶自适应侦测与永久存档**：T1–T4 武器库 + 附件确定性拆表 + 个人规则预筛 + SQLite 岗位数据中枢 + 人机共管同步（`USER_SYNC.md`）
- **安全投简历闭环**：L2/L3 隐私分级隔离、`hub_cli.py apply-prep` 填表核对稿、`Take over / Take control` 接管、`Always Ask / Auto-Review` 提交前人工终审与投后已报门禁

## License

This project is licensed under the [MIT License](./LICENSE).
