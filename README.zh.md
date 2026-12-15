# Qiju · 起居

> **个人版 1.0** 沿用 0.7 的本地记录。同一系统账户下的代理共用一份记忆。
> 普通目录可以直接使用，无需 Git。[备份和换机说明](docs/cli-reference.md#memory-and-recovery)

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

使用 uv 安装 CLI。

```bash
uv tool install qiju
qiju --version
qiju setup
```

首次设置可直接接受默认值，一台电脑、仅本地。日后可随时重跑 `qiju setup`。
使用 `qiju backup --local` 创建本机快照。要通过私有 GitHub 或 Bitbucket 仓库换机，
可用 `uv tool install 'qiju[encryption]'` 安装加密依赖，在原机设置仓库后运行 `qiju backup`。
在新机设置同一仓库，执行 `qiju restore --into "$HOME/qiju-restored"`，
再用 `QIJU_HOME="$HOME/qiju-restored" qiju search --scope all --limit 5` 核对。
确认后让本机各代理使用这个 `QIJU_HOME`。在新项目目录里用原项目名初始化，保留旧目录作核对。两台电脑各自记录，不会自动同步。

也可先安装 [Claude Code 或 Codex 插件](docs/host-integration.md#install-from-a-plugin)，
通过插件配置安装或升级共享的 `qiju` CLI，包含加密备份支持。

pipx/pip 安装与源码安装方式见
[深入了解 Qiju](docs/overview.zh.md#其他安装方式与源码安装)。

## 从项目开始

为 Claude Code 和 Codex 安装一次共享技能，也可以运行插件的首次配置。

```bash
qiju doctor --fix --host claude,codex
```

在 Git 项目打开新会话后，第一次主动保存记录时，Qiju 会自动登记项目。
普通目录第一次保存时，确认目录和项目名即可。后续记录直接沿用这次确认。

## 升级 Qiju

用 `uv tool install qiju` 安装的 0.7 沿用原包名。升级前请单独备份数据。
1.0 可直接读取原有记录和归档。

```bash
uv tool upgrade qiju
qiju --version
```

若原版本固定在 0.7，可执行 `uv tool install 'qiju[encryption]==1.0.0'`，
或要求[插件配置](docs/host-integration.md#install-or-upgrade-the-cli)升级。
用 `qiju search --scope current_project --limit 1` 核对已有记录。

通过 pipx 或 pip 安装的？见
[深入了解 Qiju](docs/overview.zh.md#其他安装方式与源码安装)。

## 更新项目

CLI 升级不会自动改写各项目里已安装的 skill 文件。一条命令把所有已注册项目刷新到最新：

```bash
qiju update --dry-run   # 先预览会改动什么
qiju update             # 刷新所有已注册项目中的 skill
```

`qiju update` 以注册表为准。如果你有在注册表出现之前初始化的老项目，运行一次
`qiju update --scan-projects` 来发现它们并补录注册表。升级永远不会碰你的记录——
只有 skill 文件会被刷新。

## 使用方法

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
