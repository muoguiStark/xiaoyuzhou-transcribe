# 小宇宙播客转录（xiaoyuzhou-transcribe）

把你的小宇宙播客变成可检索、可复习的 Markdown 笔记（保存路径由你指定）——自动完成**下载 → 转写 → 说话人标注 → 分层笔记落库**。

支持任何 SKILL.md 兼容的 AI agent 框架（Claude Code / Codex / Cursor 等）。脚本仅依赖 python3 标准库，转录调用阿里云百炼 OpenAI 兼容接口。

## 功能

- **关注播客**：直接说播客名（或粘贴小宇宙主页链接），加入关注清单
- **今天有哪些新内容**：一键列出关注播客的最新单集（标题 / 简介 / 时长 / 日期）
- **转录某期**：全自动链路——下载音频 → 切段 → ASR 转写 → 说话人标注 → 三层结构笔记落库 → 删除本地音频
- **三层结构笔记**：要点速览 + 章节目录 + 全文（关键句加粗），长播客也能快速复习
- **零配置迁移**：路径、模型、API 端点全部可配置（config.json + 环境变量覆盖）

## 安装

### 方式 A：git clone（推荐）

```bash
git clone https://github.com/muoguiStark/xiaoyuzhou-transcribe.git ~/.claude/skills/xiaoyuzhou-transcribe
```

### 方式 B：Claude Code 插件市场（如果发布了 marketplace）

```bash
claude plugin marketplace add muoguiStark/xiaoyuzhou-transcribe
claude plugin install xiaoyuzhou-transcribe@xiaoyuzhou-transcribe
```

### 方式 C：手动复制

把本仓库整个目录复制到 `~/.claude/skills/`（或其他框架的 skills 目录）即可。

## 首次使用配置（约 3 分钟）

### 1. 安装依赖

| 依赖 | macOS | Linux | Windows |
|---|---|---|---|
| python3 ≥ 3.10 | 系统自带 | `sudo apt install python3` | python.org |
| ffmpeg | `brew install ffmpeg` | `sudo apt install ffmpeg` | `winget install Gyan.FFmpeg` |
| uv + xyz-dl | `curl -LsSf https://astral.sh/uv/install.sh \| sh` 后执行 `uv tool install --from "git+https://github.com/shiquda/xyz-dl.git" xyz-dl` | 同左 | `irm https://astral.sh/uv/install.ps1 \| iex` 后同左 |

> 提示：uv 默认把工具装到 `~/.local/bin`，若不在 PATH 中没关系——脚本会自动回退查找。

### 2. 设置转写 API Key（阿里云百炼）

到 [阿里云百炼控制台](https://bailian.console.aliyun.com/) 获取 API Key，然后：

```bash
export DASHSCOPE_API_KEY=sk-你的key
```

建议写进 shell 配置（`~/.zshrc` / `~/.bashrc` / 系统环境变量）。**Key 只存在环境变量里，不写入任何文件**。

### 3. 编辑 config.json（个性化配置，全部由你指定）

打开 `config.json`，按你的情况修改：

```json
{
  "vault": "~/PodcastNotes",                          // ← 笔记保存路径，完全由你指定（任意目录，不限于 Obsidian）
  "dashscope_base_url": "https://YOUR-WORKSPACE.cn-beijing.maas.aliyuncs.com/compatible-mode/v1",  // ← 你的百炼工作空间
  "asr_model": "qwen3-asr-flash"                      // ← ASR 模型，由你指定（见下）
}
```

- **`vault`**：你想保存转录笔记的目录——可以是 Obsidian vault、任何文件夹，甚至空目录（脚本会自动创建 `little_universe/` 结构）。
- **`dashscope_base_url`**：你在阿里云百炼控制台看到的**工作空间**专属地址（`https://{你的工作空间ID}.cn-beijing.maas.aliyuncs.com/compatible-mode/v1`）。
- **`asr_model`**：语音识别模型，完全由你选择——只要你的 API 端点支持 OpenAI 兼容的音频转写即可（默认 `qwen3-asr-flash` 实测可用；也可以用 `qwen3-asr-flash-realtime`、`fun-asr-flash` 等）。**注意**：不同模型的单次音频时长上限可能不同，换模型后先用 `--max-segments 1` 验证。

> 也可以不改文件，用环境变量覆盖：`export XIAOYUZHOU_VAULT=...`、`export DASHSCOPE_BASE_URL=...`、`export XIAOYUZHOU_ASR_MODEL=...`

### 4. 运行自检，确认全绿

```bash
cd ~/.claude/skills/xiaoyuzhou-transcribe
python3 scripts/selfcheck.py
```

看到全部 `✓` 即配置完成。缺失项会给出对应平台的安装命令。

## 日常用法

对 AI agent 说这三句话即可（首次使用时 agent 会自动加载本 skill）：

| 你想做的事 | 对 agent 说 |
|---|---|
| 关注一个播客 | 「关注播客 **十字路口Crossing**」 |
| 看最新更新 | 「**今天有哪些新内容**」 |
| 转录一期 | 「**转录** #664」 |

转录完成后，笔记会出现在 `<vault>/little_universe/<播客名>/` 下，例如：

```
little_universe/
└── 跨国串门儿计划/
    └── #664. Huberman Lab - 你的免疫系统如何运作及如何改善它.md
        ├── 要点速览（一页纸核心论点）
        ├── 目录（10 章导航）
        └── 转录全文（说话人标注 + 关键句加粗）
```

## 配置项速查

| 配置 | 默认值 | 环境变量覆盖 |
|---|---|---|
| `vault` | 笔记保存目录（用户自定） | `XIAOYUZHOU_VAULT` |
| `workdir` | `~/.local/share/xiaoyuzhou-transcribe` | `XIAOYUZHOU_WORKDIR` |
| `dashscope_base_url` | 百炼 OpenAI 兼容端点 | `DASHSCOPE_BASE_URL` |
| `chunk_seconds` | `120`（ASR 单次时长上限） | `XIAOYUZHOU_CHUNK_SECONDS` |
| `asr_model` | ASR 模型（默认 `qwen3-asr-flash`，由用户指定） | `XIAOYUZHOU_ASR_MODEL` |

## 常见问题

- **换 ASR 模型？** 设 `XIAOYUZHOU_ASR_MODEL`。注意不同模型单次音频时长上限可能不同，换模型后先用 `--max-segments 1` 验证。
- **转录要多久？** 1 小时节目约 8-12 分钟（下载 1-2 分钟 + 30 段串行转写），成本约 1-2 元。
- **音频会保留吗？** 不会，转录完成、笔记落库后自动删除本地音频。
- **隐私？** API Key 只存环境变量；关注清单只存本机 workdir；转录内容仅供个人学习。

## 免责声明

本工具仅供个人学习使用，转录内容请勿公开传播，请尊重播客版权。小宇宙页面结构可能变化，脚本已内置重试与降级，如失效请提交 Issue。

## License

MIT
