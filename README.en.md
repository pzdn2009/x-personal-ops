<h1 align="center">X Personal Ops</h1>

<p align="center">
  <a href="README.md"><img src=".github/zh.svg" alt="Simplified Chinese"></a>
  <a href="README.en.md"><img src=".github/en.svg" alt="English"></a>
  <a href="https://x.com/KolemaTech"><img src=".github/follow.svg" alt="Follow @KolemaTech on X"></a>
  <a href="https://github.com/pzdn2009/x-personal-ops"><img src=".github/star.svg" alt="Star on GitHub"></a>
</p>

The assistant designs your first report from your avatar and bio. Future reports reuse that design in the same local archive. Choose Chinese or English each time.

## Install

Paste this into an agent that can install skills and access the repository.

> Install the x-daily-report skill from https://github.com/pzdn2009/x-personal-ops for this client, install its Python dependencies and verify that it loads.

## Try it

Attach an **X Analytics account overview CSV** and include your @handle if the export omits it. Once installed, the renderer works offline without MCP.

```text
/x-daily-report Make today's report in English.
/x-daily-report Use the attached CSV for my latest report in Chinese.
/x-daily-report Use the CSV for December 22, 2026 in English.
```

Each run makes one PNG in the requested language, defaulting to the language of your message. The CSV defaults to its latest date. Daily snapshots stay in `.x-personal-ops/`.

These examples use the standalone Claude Code skill. For the Claude Code plugin use `/x-personal-ops:x-daily-report`. In Codex CLI, pick the skill with `$`. You can also ask for `x-daily-report` in plain language.

<p align="center"><img src=".github/en.jpg" width="360" alt="Sample X report"></p>

[x-daily-report](skills/x-daily-report/SKILL.md) · Claude Code · Codex · DeepSeek Harness · [MIT](LICENSE)

Follow [@KolemaTech](https://x.com/KolemaTech) on X and reply or mention me with feature requests. If you find this useful, give the repo a **Star**.
