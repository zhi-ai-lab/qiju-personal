# Qiju · 起居

> **Qiju 个人版 1.0.0** · 通过 [Codex 插件](#codex-插件)、[Claude Code 插件](#claude-code-插件)
> 或 [uv](#uv-命令行) 安装。
> [从 0.7 升级](#升级-qiju) · [检查和修复 skill](#qiju-doctor) · [备份和换机说明](docs/cli-reference.md#memory-and-recovery)

<div align="center">
  <img src="https://raw.githubusercontent.com/zhi-ai-lab/qiju-personal/main/assets/logo.svg" alt="Qiju logo" width="440">
</div>

<p align="center">
  <strong>你的编程 agent 忘了，Qiju 替它记着。</strong>
</p>

<p align="center">
  本地优先、结构化的会话记录，让 Claude Code、Codex、Kiro、Cursor 以及未来的
  agent 都能从可验证的开发历史中接着做下去。
</p>

<p align="center">
  <img src="https://img.shields.io/badge/python-3.11%2B-216C83.svg" alt="Python 3.11+">
  <img src="https://img.shields.io/badge/platform-macOS%20%7C%20Linux-475A60.svg" alt="Platform: macOS | Linux">
  <a href="LICENSE"><img src="https://img.shields.io/pypi/l/qiju.svg" alt="License: Apache-2.0"></a>
  <img src="https://img.shields.io/badge/version-1.0.0-27644A.svg" alt="Qiju 个人版 1.0.0">
  <a href="https://discord.com/channels/1529020921518624950/1529020922734968884"><img src="https://img.shields.io/badge/discord-社区-5865F2.svg" alt="Discord 社区"></a>
</p>

<p align="center">
  <a href="#安装">安装</a> ·
  <a href="#使用方法">使用方法</a> ·
  <a href="#常见使用场景">常见场景</a> ·
  <a href="docs/overview.zh.md">深入了解</a> ·
  <a href="README.md">English</a>
</p>

Qiju 是你的秘书。你是老板——项目你说了算：说一句要记什么——历史、交接、文档在哪。
Qiju 不会照抄项目文件里已有的内容——项目是什么，代码自己会说；Qiju 记下的，是它如何
从无到有、一步步长成今天的样子。之后问一句，Qiju 什么都记得——不管你用的是哪个 agent。

**Qiju 能做什么：**

- **一句话变成一条记录**——说一句“记录交接”，一条结构化记录（标题、标签、下一步、
  完整经过）就替你写好了。
- **像在场一样回答**——“昨天我们做了什么？”“当时为什么没用 xyz？”用大白话问，
  拿回来的是当时的真实记录，不是猜的。
- **跨项目的记忆**——查当前项目、按名字查别的项目、或搜遍你记过的一切；上个月做过的
  功能，一句话就能拿来复用。
- **挖出金矿**——`/qiju-review` 把上周的记录变成下一轮开发的具体改进。

**最值钱的一点：** 记录比一切都活得久——会话会结束、上下文会被压缩、agent 会换，
记录默认保存在你的电脑上。只有明确执行备份才会向配置的 Git 托管平台发送快照。

**跨平台：** 一个记录库，所有 agent 通用。Qiju 把同样的三个 skill 装进 Claude Code、
Codex、Kiro、Cursor——在这个 agent 里记的，在那个 agent 里问，换着用也不丢任何东西。

> [!NOTE]
> 想了解设计理念、记录格式、存储架构和当前状态？请读
> [深入了解 Qiju](docs/overview.zh.md)。

## RAG、CAG，还是 Qiju？

RAG 在你提问时检索上下文，CAG 把上下文带在 prompt 里；Qiju 则把跨会话、跨项目、跨 agent
发生过的事保留为可验证的记录。

![RAG、CAG 与 Qiju 会话连续性对比动画](https://raw.githubusercontent.com/zhi-ai-lab/qiju-personal/main/assets/qiju-rag-cag-animation.gif)

## 先看演示

两分钟，什么都不用装——一段模拟会话：**Claude Code** 写下记录，**Codex** 接着干：

**[▶ 打开交互演示（中文）](https://claude.ai/code/artifact/4802c293-90e2-48d6-94c9-e6684d3eb1d6)** ·
[English demo](https://claude.ai/code/artifact/4394e12e-677b-4ccf-af11-477e38c3e0e7)

## 安装

以下三种方式任选一种。请先安装 [uv](https://docs.astral.sh/uv/getting-started/installation/)。
在 macOS 和 Linux 上，两个插件都会通过 uv 安装共享的 Qiju 命令行工具，并包含加密备份依赖。
已有用户请看[升级 Qiju](#升级-qiju)。

### Codex 插件

安装好 Codex CLI 后，在终端运行以下命令。

```bash
codex plugin marketplace add zhi-ai-lab/qiju-personal
codex plugin add qiju@qiju-plugins
```

如果 Codex 桌面版已经打开，请先重启应用以刷新插件列表。
打开项目，选择 Qiju 插件的 **setup** 技能，请它安装 Qiju 个人版。

### Claude Code 插件

安装好 Claude Code 后，在终端运行以下命令。

```bash
claude plugin marketplace add zhi-ai-lab/qiju-personal
claude plugin install qiju@qiju-plugins
```

在项目目录中打开 Claude Code，在对话中输入 `/qiju:setup`，请它安装 Qiju 个人版。
如果两个工具都用，请分别运行一次插件设置，第二个工具可以沿用已安装的 CLI。

### uv 命令行

也可以直接在终端安装。Windows 用户请选这种方式。

```bash
uv tool install qiju
qiju setup
qiju doctor --fix --host claude,codex
```

只用其中一个工具时，将最后一行的参数改为 `--host codex` 或 `--host claude`。
如需加密 Git 备份，第一步改用 `uv tool install 'qiju[encryption]'`。
另见[其他安装方式与源码安装](docs/overview.zh.md#其他安装方式与源码安装)。

### 验证安装

首次设置会询问电脑数量，以及是否使用 Git 手动备份。默认使用一台电脑，仅在本机保存。
之后可随时运行 `qiju setup` 修改。运行 `qiju backup --local` 可创建本机快照。
[加密备份和换机](docs/cli-reference.md#memory-and-recovery)需要专用的 GitHub 或 Bitbucket
私有仓库。传输由你手动发起，两台电脑不会自动同步。

```bash
qiju --version
qiju doctor
```

本版应显示 `qiju 1.0.0`。请在**每台电脑**上分别核对 [doctor 检查结果](#qiju-doctor)。
如果终端找不到命令，请将 `uv tool dir --bin` 输出的目录
加入 PATH，再重启应用。详见[插件安装说明](docs/host-integration.md#install-from-a-plugin)。

<details>
<summary>换机时如何恢复记录</summary>

先在两台电脑上用 `qiju setup` 配置同一个私有备份仓库。在原机运行 `qiju backup`。
在新机的 Bash 或 Zsh 终端中恢复到一个尚不存在的目录，核对记录后再切换。

```bash
qiju restore --into "$HOME/qiju-restored"
QIJU_HOME="$HOME/qiju-restored" qiju search --scope all --limit 5
```

确认后让本机各工具使用这个 `QIJU_HOME`，沿用原项目名，并保留旧目录以便核对。

</details>

<a id="从项目开始"></a>

## 第一次使用

在项目中**新开一个会话**，试试下面的对话指令。

| 操作 | Codex | Claude Code |
| --- | --- | --- |
| 保存交接记录 | `$qiju-log 保存今天的交接记录` | `/qiju-log 保存今天的交接记录` |
| 查找记录 | `$qiju-search 查找今天的交接记录` | `/qiju-search 查找今天的交接记录` |
| 回顾工作 | `$qiju-review 回顾本周的工作` | `/qiju-review 回顾本周的工作` |

Git 项目第一次保存记录时会自动登记。在普通目录里，首次保存时确认目录和项目名即可。
使用同一本地记录库时，在 Codex 保存的记录也能在 Claude Code 里查到。

## 升级 Qiju

升级前请单独备份数据。Qiju 个人版 1.0 可以原地读取 0.7 的记录和按月保存的 Parquet 归档。

> [!IMPORTANT]
> **从 TestPyPI 安装过 1.0.0？** 早期测试包也显示这个版本号，但无法恢复格式为 2 的备份。
> 请先重新安装[正式版 1.0.0 wheel](https://github.com/zhi-ai-lab/qiju-personal/releases/tag/v1.0.0)，再恢复数据。
> 用 uv 安装的用户可以运行以下命令。
>
> ```bash
> uv tool install --reinstall 'qiju[encryption] @ https://github.com/zhi-ai-lab/qiju-personal/releases/download/v1.0.0/qiju-1.0.0-py3-none-any.whl'
> ```

**用插件安装的用户**请先在应用内更新插件，再运行一次插件设置，明确要求升级 Qiju。插件会固定 CLI 版本。

**用 `uv tool install qiju` 安装的用户**如果没有固定版本，请运行以下命令。

```bash
uv tool upgrade qiju
qiju --version
```

如果 uv 安装固定在 0.7，可执行 `uv tool install 'qiju[encryption]==1.0.0'`，
或在[插件设置](docs/host-integration.md#install-or-upgrade-the-cli)中要求升级。

通过 pipx 或 pip 安装的用户请看[深入了解 Qiju](docs/overview.zh.md#其他安装方式与源码安装)。

### 每次升级后检查 skill

用 uv 升级 CLI 时，已有的 skill 文件会保持原样。即使版本号正确，也请在**每台电脑**上
分别检查你使用的工具。以 Claude Code 为例，在项目目录中运行以下命令。

```bash
qiju doctor --host claude
```

如果某个 skill 显示 `needs setup`，请安装或更新它，然后再次检查。

```bash
qiju doctor --fix --host claude
qiju doctor --host claude
```

只用 Codex 时，把以上命令的参数都换成 `--host codex`。两者都用时，换成
`--host claude,codex`。其他工具和冲突处理见 [qiju doctor](#qiju-doctor)。
**新开一个会话**，在 Claude Code 中试用 `/qiju-search`，在 Codex 中试用
`$qiju-search`。也可以在终端运行 `qiju search --scope current_project --limit 1` 核对已有记录。

## 更新项目

只使用共享 skill 时，完成上面的检查即可。如果项目里还单独装了 skill，请先预览，再更新。

```bash
qiju update --dry-run   # 先预览会改动什么
qiju update             # 刷新项目中已启用的 skill
```

`qiju update` 会跳过没有启用项目级 skill 的项目，也可能刷新已有的用户级安装。
对于注册表出现之前初始化的老项目，运行一次 `qiju update --scan-projects` 即可查找并补登记。

## qiju doctor

在项目目录中运行 `qiju doctor`，可以检查用户级 skill 和当前项目的身份信息。
加上 `--fix` 可以安装或修复用户级 skill。项目级 skill 和已有记录会保持原样。

| 命令 | 用途 |
| --- | --- |
| `qiju doctor` | 检查共享 skill 和自动识别到的工具。 |
| `qiju doctor --fix` | 修复共享 skill，并为自动识别到的工具配置 skill。 |
| `qiju doctor --host claude` | 检查共享 skill 和 Claude Code 目录中的对应文件或链接。 |
| `qiju doctor --fix --host claude,codex` | 同时为 Claude Code 和 Codex 配置 skill。 |
| `qiju doctor --host all` | 检查所有支持的工具，包括你没用的工具。仅在需要全部配置时加上 `--fix`。 |
| `qiju doctor -h` 或 `qiju doctor --help` | 查看命令帮助。 |

省略 `--host` 时，Qiju 根据配置目录或可执行文件自动识别工具。也可以指定一个名称、
用英文逗号分隔多个名称，或指定 `all`。共享目录默认为 `~/.agents/skills/`。
Qiju 先在这里检查 `qiju-log`、`qiju-search` 和 `qiju-review`，再检查各工具的目录。

| `--host` | 默认 skill 目录 | 安装方式 |
| --- | --- | --- |
| `codex`、`cursor`、`grok` | `~/.agents/skills/` | 直接使用共享文件。 |
| `claude` | `~/.claude/skills/` | 为每个 skill 创建指向共享目录的软链接，无法创建时改用副本。 |
| `kiro` | `~/.kiro/skills/` | 使用软链接或副本。 |
| `workbuddy` | `~/.workbuddy/skills/` | 写入独立副本。 |

也可以使用别名。`claude-code` 和 `claude-cli` 对应 `claude`，
`codex-desktop` 和 `codex-cli` 对应 `codex`，`kiro-cli` 对应 `kiro`。

**Claude Code 找不到 skill？** 请检查每个 skill 是否都有对应的 Claude 目录条目。
如果只有共享目录显示 `ready`，运行 `qiju doctor --fix --host claude`，再新开会话。
如果自定义过配置目录，请核对 doctor 输出的路径。Qiju 依次使用 `CLAUDE_HOME`、
`CLAUDE_CONFIG_DIR`、默认的 `~/.claude`。`AGENT_HOME` 指定 `.agents/` 的上级目录。
设置 `CURSOR_HOME`、`KIRO_HOME` 或 `WORKBUDDY_HOME` 后，对应工具使用该目录下的 `skills/`。

### 如何看检查结果

| 状态 | 含义和处理方式 |
| --- | --- |
| `ready` | 文件与当前 Qiju 版本一致。 |
| `installed` | Qiju 刚刚写入或更新了文件。再次检查时应显示 `ready`。 |
| `linked` 或 `copied` | 工具已通过软链接或内容一致的副本使用共享 skill。两种方式都正常。 |
| `needs setup` | 文件缺失或内容不同。保持相同的工具选择，加上 `--fix` 修复，再次检查。 |
| `conflict` | Qiju 保留了冲突路径的原有内容。请先检查该路径，保留自己的修改后再重试。 |

即使命令执行成功，也要逐行查看状态。只有 `needs setup` 或警告时，退出码仍可能为 0。
发生冲突时退出码为 1。`existing project skill` 表示项目里另有副本，可能与共享 skill
一起出现在列表里。项目路径缺失或项目身份不一致的警告需要单独核对。

`backup=local` 或 `backup=manual-git` 表示当前备份模式。`version=` 表示记录库的格式版本，
没有记录库清单时可能显示 `None`。查看 CLI 版本请用 `qiju --version`。

## 使用方法

下方示例使用 Claude Code 的 `/` 前缀。在 Codex 中请改用 `$`，例如 `$qiju-search`。

### `/qiju-log` —— 想记什么，直接说

像交代一个人那样，说出你想留下的内容：

```text
/qiju-log 交接记录
/qiju-log 总结我们这次的讨论
/qiju-log 记一下我们明天要做 xyz
```

agent 会把你的话变成一条结构化记录——标题、标签、检索词、下一步和完整的 Markdown
正文——并验证它已落盘。

记录也可以保存本次会话使用的精确 `model` 和 `model_effort`。可以在 JSON 中提供这两个
可选字段，或在 `qiju log` 中使用 `--model <exact-model>` 和
`--model-effort <exact-effort>`；命令行参数会覆盖 JSON 中的值。只使用本次会话中有权威
来源确认的值，未知时省略，不要根据 host 名称或正文猜测。

> [!TIP]
> 把 Qiju 当成你的秘书：告诉它你想记什么，剩下的交给 Qiju。

### `/qiju-search` —— 直接问

只要记录过，问一句就能拿回来：

```text
/qiju-search 昨天我们做了什么？
/qiju-search 当时为什么用（或没用）xyz？
/qiju-search 我记得在项目 Y 里开发过这个功能——相关文件有哪些？
```

可以在当前项目、指定项目或全部项目中搜索。同一记忆库（`QIJU_HOME`）里，
同一会话切换项目后，自动生成的记录编号会接着往下排。用 `qiju show '<uuid>:1'`
查看一条记录。如果多个项目的旧记录同号，先用 `qiju search --scope all --ids-only`
查出项目名，再用 `qiju show '<uuid>:1' --project my-project` 选择项目。旧编号保持不变。

需要精确检索元数据时，使用 `qiju search --model <exact-model>` 或
`--model-effort <exact-effort>`。文本检索也会查找存在的元数据，使用
`--fields model,model_effort` 可以返回这两个可选字段。明确指定元数据过滤条件时，缺少该
字段的旧记录不会匹配。

> [!TIP]
> Qiju 是你的秘书——只要记过，问就行了。你甚至可以问：
> `/qiju-search 我想做项目 X，它是关于 Y 的——我的项目里有哪些现成功能可以复用？`

### `/qiju-review` —— 挖出记录里的金矿

一个很强的 skill：它读取你近期的项目与全局记录，提炼其中隐藏的错误、教训和反复出现的
摩擦，并对接下来怎么干提出具体改进建议。它只给建议——除非你明确要求，不会改动任何文件。

```text
/qiju-review 读一下最近 7 天的记录——接下来的开发里有什么可以优化的？
```

## 常见使用场景

让 Qiju 尽快产生价值，最有效的办法是把两个时刻变成习惯：一次会话的结束，
和下一次会话的开始。

| 时刻 | 你对 agent 说的话 |
| --- | --- |
| 结束一次工作会话 | `/qiju-log 记录今天做了什么、决定了什么、下一步是什么。` |
| 第二天早上开工 | `/qiju-search 昨天做到哪了？还有什么没做完？` |
| 中途换 agent | 在 Codex 里：`$qiju-search token 刷新决策` —— 同一个记录存储，不同的 host。 |
| 重试之前先查一下 | `/qiju-search 我们是不是已经试过缓存 auth token？结果如何？` |
| 发布之后 | `/qiju-log 记录：1.0.0 已发布到 PyPI，全部检查通过，所有项目 skill 已刷新。` |
| 记下一个决策 | `/qiju-log 记录决策：停在 0.5.9、观察记录质量；R1/R2 被否决。` |
| 每周自我改进 | `/qiju-review 这周的教训里，哪些应该改变我们的工作方式？` |
| 跟进某条具体记录 | `我刚更新了 skill X——查一下记录 <uuid>:1，然后在这个项目里测试 skill X。` |

## 参与贡献

Qiju 刻意做得很小，但交接问题很大。有价值的贡献包括：失效的 host 工作流、真实的交接案例、
Linux 验证、文档清晰度，以及记录持久性的测试。

在一次真实的编程会话里试试 Qiju。切换 agent，检索记录，然后告诉我们交接还在哪里断掉——
提 issue，或者来 [Discord](https://discord.com/channels/1529020921518624950/1529020922734968884) 聊。

## 许可证

基于 [Apache License 2.0](LICENSE) 授权。Copyright 2026 Jason Shen。
