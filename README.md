<h1 align="center">X Personal Ops</h1>

<p align="center">
  <a href="README.md"><img src=".github/zh.svg" alt="简体中文"></a>
  <a href="README.en.md"><img src=".github/en.svg" alt="English"></a>
  <a href="https://x.com/KolemaTech"><img src=".github/follow.svg" alt="Follow @KolemaTech on X"></a>
  <a href="https://github.com/pzdn2009/x-personal-ops"><img src=".github/star.svg" alt="Star on GitHub"></a>
</p>

首次使用时，AI 会根据账号头像和简介设计战报。以后在同一存档里自动沿用，每次可选中文或英文。

## 一句话安装

把下面这句话发给能安装 Skill、有仓库读取权限的 AI 助手。

> 请从 https://github.com/pzdn2009/x-personal-ops 为当前客户端安装 x-daily-report 和所需依赖，并确认可以使用。

## 试一试

上传 X 后台导出的**账号概览 CSV**。如果文件里没有用户名，顺便告诉助手你的 @用户名。装好依赖后，脚本可以离线出图，无需 MCP。

```text
/x-daily-report 生成今天的战报
/x-daily-report 用附件 CSV 生成最新一天的英文战报
/x-daily-report 用 CSV 生成 2026-12-22 的中文战报
```

每次只出一张图，默认跟随提问语言。CSV 未指定日期时取文件中最新一天。日报保存在本地 `.x-personal-ops/`。

上面是 Claude Code 独立 Skill 的写法。插件版用 `/x-personal-ops:x-daily-report`，Codex CLI 输入 `$` 选择技能，也可以直接说「用 x-daily-report 生成今天的战报」。

<p align="center"><img src=".github/zh.jpg" width="360" alt="黑猫观察的历史战报示例"></p>

[x-daily-report](skills/x-daily-report/SKILL.md) · Claude Code · Codex · DeepSeek Harness · [MIT](LICENSE)

持续更新中。想加什么功能？在 X 上关注 [@KolemaTech](https://x.com/KolemaTech)，直接在帖子下留言或 @ 我。喜欢的话，欢迎点个 **Star**。
