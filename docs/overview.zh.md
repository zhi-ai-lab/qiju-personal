# 深入了解 Qiju

[README](../README.zh.md) 的配套文档：Qiju 背后的设计理念、记录格式、存储架构与当前状态。

## 一次会话结束，记录留存。

```mermaid
flowchart LR
    A["Claude Code 排查一个 bug"] -->|"用户调用 qiju-log"| B["结构化 Qiju 记录"]
    B --> C["项目热层<br/>.qiju/short.jsonl"]
    B --> D["持久历史<br/>~/.qiju/long/project.jsonl"]
    D --> E["Parquet 归档<br/>~/.qiju/archive/..."]
    C --> F["qiju search"]
    D --> F
    E --> F
    F --> G["Codex / Kiro / Cursor / 下一次会话"]
```

重点不在于 AI 获得了“更多记忆”，而在于那些决策、证据、走过的弯路和下一步，能够在产生它们的
会话结束之后留存下来。

| 没有 Qiju 的 AI 编程 | 有 Qiju 的 AI 编程 |
| --- | --- |
| 上下文随线程或压缩一起消失。 | 重要的工作被写入持久的本地记录。 |
| 下一个 agent 只拿到有损的摘要。 | 下一个 agent 可以检索并查看保存下来的记录。 |
| 决策和失败的尝试被反复重新发现。 | 决策、证据、走过的弯路和下一步都能被保留。 |
| 历史被绑死在某一个 AI 厂商上。 | 记录是纯本地文件，可在受支持的 agent 间通用。 |
| 移除一个工具可能连同它的状态一起移除。 | 可以移除 Qiju 接入，而记录依然保留。 |

## Qiju 提供什么

| 层面 | 能力 | 证据 |
| --- | --- | --- |
| 捕获 | 有意的结构化会话记录 | `qiju temp-entry`、`qiju log` |
| 交接 | 面向 Claude Code、Codex、Kiro、Cursor 的可移植 skill | `qiju init --host ...` |
| 检索 | 按项目、时间、来源、agent、标签、关键词、正则和 session 过滤 | `qiju search`、`qiju show` |
| 持久 | 项目热层加用户级持久历史 | `.qiju/short.jsonl`、`~/.qiju/long/*.jsonl` |
| 归档 | 由维护流程创建的本地 DuckDB/Parquet 归档 | `qiju maintain` |
| 安全 | 写入时与事后的尽力而为脱敏 | `qiju redact`、`redaction_log.jsonl` |
| 生命周期 | 项目注册表与升级后的 skill 刷新 | `qiju update`、`~/.qiju/registry.d/` |
| 迁移 | 既有存储规范化、安全 slug 修复与 Kedu→Qiju 复制迁移 | `qiju migrate` |
| 移除 | 清理接入，且默认保留记录 | `qiju uninstall` |

## 一条记录长什么样

Qiju 保存的是结构化的交接记录，而不是原始聊天记录。简化示例：

```json
{
  "schema_version": 2,
  "id": "9b8b8df9-9d67-47de-b96d-91de7e5b7c4c:1",
  "project": "checkout-service",
  "agent": "claude",
  "source": "manual",
  "title": "Selected token refresh strategy",
  "tags": ["auth", "architecture"],
  "search_terms": ["refresh token", "401 retry", "session expiry"],
  "next_steps": ["implement bounded retry", "add expiry regression test"],
  "redactions": [],
  "body_md": "Decision, evidence, rejected alternatives, and handoff notes..."
}
```

正文是人类可读的 Markdown。元数据让记录可过滤、可审计，并对之后的 agent 有用。

## 工作原理

### 本地优先的设计

| 层 | 位置 | 用途 |
| --- | --- | --- |
| 热层 | `<project>/.qiju/short.jsonl` | 近期项目上下文，保存在仓库旁 |
| 持久层 | `~/.qiju/long/<project>.jsonl` | 该项目完整保留的记录 |
| 归档 | `~/.qiju/archive/project=<name>/month=<YYYY-MM>/entries.parquet` | 维护之后高效的长期历史 |

记录留在开发者自己的机器上。Qiju 不要求任何托管服务，不把记录发送到 embedding API，也不需要
向量数据库。如果开发者愿意，项目内记录可以随仓库一起走。外部 AI agent 仍可能把内容发送给它们
自己的厂商；Qiju 不会改变那些厂商的数据处理策略。

### 先检索，再让模型推理

Qiju 的检索刻意分两阶段：

1. `qiju search` 应用明确的项目、时间、来源、agent、标签、关键词、正则或 session 过滤。
2. search 返回候选记录的 id。
3. `qiju show '<uuid>:N'` 水合选中的完整记录。
4. 由 agent 决定哪条记录相关、如何使用。

没有 embedding，没有隐藏的相似度打分，也没有外部 embedding 服务。这个取舍是诚实的：Qiju
目前不提供语义相似度搜索，因此有用的关键词、标签或模式很重要。

## 方案架构一览

Qiju 把记录锚定到确定性的项目身份：

1. `QIJU_PROJECT_ROOT`
2. 最近的 `.qiju/config.json` 标记
3. Git 根
4. 安全时回退到当前目录

项目名被规范化为小写 slug，因此大小写笔误不会分裂历史。读取时合并热层、持久层和归档层，并按
记录 id 去重。

日常记录时不要传 `--project`：Qiju 会使用权威 `.qiju/config.json` 标记中的项目身份（先
`QIJU_PROJECT_ROOT`，再最近标记）。显式
slug 与标记冲突时，CLI 会在写入前拒绝操作。若旧记录被错误 slug 分裂，先用
`qiju search --scope all` 检查，再安全修复：

```bash
qiju migrate --retag-from wrong-project-slug --dry-run
qiju migrate --retag-from wrong-project-slug
```

目标只能是当前标记中的项目；修复会合并短期层、持久层和归档层，并保留记录 ID。

## 为比单次会话更长久的记录而生

- **维护（Maintain）**——滚动近期项目层，清扫过期的暂存文件，并把较旧的持久记录归档为
  Parquet。
- **迁移（Migrate）**——规范化既有项目名，并把旧的 Kedu 存储复制进 Qiju，且不删除旧存储。
- **脱敏（Redact）**——跨 JSONL 和 Parquet 各层移除已知的敏感字面值，并留下审计记录。
- **更新（Update）**——CLI 升级后，刷新所有已注册项目中的 Qiju skill 文件。
- **安全卸载（Uninstall safely）**——移除接入文件，且默认保留记录。`--purge-data` 是单独的
  显式路径，需要确认。

## 记录层，而非又一个记忆层

| Qiju 是 | Qiju 不是 |
| --- | --- |
| 有意的结构化记录 | 自动的对话抓取 |
| 确定性检索 | 向量相似度搜索 |
| 开发者自有的本地文件 | 厂商托管的记忆 |
| 面向既有 agent 的交接层 | Agent 框架 |
| 证据与下一步的保存 | Git 的替代品 |

Git 记录代码如何变化。Qiju 记录解释“为什么这样决定、用了什么证据、下一步该做什么”的开发
上下文。它记录的是有据可查的理由和交接笔记，而非隐藏的模型推理。

展示与会话分享工具可以帮人类审阅某一次会话。Qiju 保存结构化的本地记录，让之后的 agent 能
检索并继续工作。两者的工作流是互补的。

## 为什么叫 “Qiju”？

在中国古代，**起居郎**记录重要的言论、行动与决策，好让后来的人能查考究竟发生了什么。

Qiju 为 AI 辅助开发提供同样的持久记录：

> The agent does the work. Qiju keeps the record.（agent 负责做事，Qiju 负责留下记录。）

## `qiju init` 会做什么

在项目根目录下运行 `qiju init`，它会：

- 锚定项目身份（写入 `.qiju/config.json` 标记）；
- 把项目登记到 `~/.qiju/registry.d/` 注册表；
- 把三个 Qiju skill 安装进你选择的 host。

用 `--host all` 接入 Claude Code、Codex、Kiro 和 Cursor。只有当你想设置用户级 host
默认（而不是按项目接入）时，才用 `qiju init --host codex --global`。

这三个 skill 就是全部的使用界面：没有查询语言要学，也没有表单要填——用你的自然语言告诉
agent 想记什么、想找什么，skill 会把它翻译成对本地记录存储的调用。

## 支持的 agent

当前支持意味着 Qiju 会安装可移植的 Agent Skills。Qiju 不运行、不调度、也不编排 agent。

| Host | 项目接入 | Skill | 调用方式 |
| --- | --- | --- | --- |
| Claude Code | 支持 | `qiju-log`、`qiju-search`、`qiju-review` | `/qiju-log`、`/qiju-search`、`/qiju-review` |
| Codex | 支持 | `qiju-log`、`qiju-search`、`qiju-review` | `$qiju-log`、`$qiju-search`、`$qiju-review` |
| Kiro | 支持 | `qiju-log`、`qiju-search`、`qiju-review` | `/qiju-log`、`/qiju-search`、`/qiju-review` |
| Cursor | 支持 | `qiju-log`、`qiju-search`、`qiju-review` | `/qiju-log`、`/qiju-search`、`/qiju-review` |

诸如“在 Qiju 里搜认证决策”这样的自然语言请求，在支持 skill 发现的 host 中也能触发已安装的
skill。Host 接口可能变化；Qiju 让记录存储保持与 host 无关。

## 其他安装方式与源码安装

```bash
pipx install qiju          # 如果你使用 pipx
pip install qiju           # 在已激活的虚拟环境中
uvx qiju --help            # 一次性运行
```

用这些方式安装后的升级命令：

```bash
pipx upgrade qiju          # 通过 pipx 安装的
pip install -U qiju        # 在同一个虚拟环境中
```

包管理器安装能覆盖日常使用。只有在为 Qiju 本身开发，或安装可选的 macOS launchd 维护任务时，
才需要源码安装：

```bash
git clone https://github.com/zhi-ai-lab/qiju-personal.git
cd qiju-personal
bash install.sh
bash install.sh --install-launchd   # 可选的 macOS 定时维护
```

使用 `qiju --version` 检查源码安装结果。

## 社区

Qiju 还很年轻，交接问题的全貌要靠真实项目里的使用者一起摸清。欢迎加入 Discord，
分享你的用法、报告失效的 host 工作流，一起决定接下来做什么：

**[Qiju Discord 社区](https://discord.com/channels/1529020921518624950/1529020922734968884)**

## 当前状态

Qiju v0.5.x 是开发者预览版。

今天已经可用并经过测试：

- 会话记录摄取；
- 确定性搜索与精确检索；
- 本地热层与持久存储层；
- DuckDB/Parquet 归档；
- 项目身份与注册表；
- Claude Code、Codex、Kiro、Cursor 的 skill 接入；
- 维护；
- 迁移；
- 更新；
- 尽力而为的脱敏；
- 默认安全的接入卸载。

已知限制：

- 仅有意捕获；
- 没有自动对话摄取；
- 没有语义搜索；
- 仅支持 macOS 和 Linux；
- CLI 与记录格式仍可能演变。

## 文档

- [README（中文）](../README.zh.md)
- [架构](architecture.md)
- [存储与保留](architecture.md#storage-and-retention)
- [记录 schema](architecture.md#record-schema)
- [检索](architecture.md#retrieval)
- [脱敏与隐私](redaction-and-privacy.md)
- [Agent host 设置](host-integration.md)
- [CLI 参考](cli-reference.md)
- [English version](overview.md)
- [版本发布](https://github.com/zhi-ai-lab/qiju-personal/releases)
