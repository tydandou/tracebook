# Tracebook

<p align="center">
  <img src="assets/tracebook-hero.svg" alt="Tracebook — 跨越对话的工程记忆" width="100%">
</p>

<p align="center">
  <a href="https://github.com/tydandou/tracebook/actions/workflows/ci.yml"><img src="https://github.com/tydandou/tracebook/actions/workflows/ci.yml/badge.svg?branch=master" alt="CI"></a>
  <a href="https://github.com/tydandou/tracebook/releases/latest"><img src="https://img.shields.io/github/v/release/tydandou/tracebook" alt="最新版本"></a>
  <a href="LICENSE"><img src="https://img.shields.io/github/license/tydandou/tracebook" alt="Apache-2.0 许可证"></a>
  <img src="https://img.shields.io/badge/Python-3.10%2B-3776AB" alt="Python 3.10 或更高版本">
</p>

<p align="center"><strong>为编程 Agent 提供本地、可追溯、基于证据的项目记忆。</strong></p>

<p align="center">
  <a href="https://tydandou.github.io/tracebook/zh/">官网</a> ·
  <a href="#安装">安装</a> ·
  <a href="#一个任务两次会话">30 秒了解</a> ·
  <a href="https://tydandou.github.io/tracebook/demo/">在线演示</a> ·
  <a href="https://tydandou.github.io/tracebook/zh/#compare">方案对比</a> ·
  <a href="README.md">English</a>
</p>

编程 Agent 不应该在每次新对话里重新摸索同一套架构、事故根因或业务规则。Tracebook
会在仓库工作前只加载相关的项目知识，并在任务结束后只保留经过验证、值得复用且有证据
支撑的结论。

它是面向 Codex、Claude Code 和其他 Open Agent Skills 宿主的纯 Agent Skill：**不需要
服务器、数据库、后台进程、生命周期 Hook 或 API key，也不会向业务仓库写入文件。**
知识以人可以直接检查的 Markdown 保存在 `~/.tracebook`。当前版本在文档声明的范围内
已经稳定，并在 Ubuntu、Windows 和 macOS 上的 Python 3.10 与 3.13 CI 中验证。

## 安装

需要 Python 3.10 或更高版本。`4.1.0` 对应 `v4.1.0` tag。安装后启动新的 Agent 会话；
移除插件不会删除知识根。

**Codex**（带 tag 的版本，或用于开发的本地 clone）：

```text
codex plugin marketplace add tydandou/tracebook --ref v4.1.0
codex plugin add tracebook@tracebook

git clone https://github.com/tydandou/tracebook.git
cd tracebook
codex plugin marketplace add .
codex plugin add tracebook@tracebook
```

如果 `codex plugin add` 提示找不到插件，说明当前配置缺少 Marketplace 来源（用
`codex plugin marketplace list` 确认），重新添加即可。切换 tag 时，先执行
`codex plugin remove tracebook@tracebook` 和 `codex plugin marketplace remove tracebook`，
再重新安装。

**Claude Code**（marketplace，或本地 clone）：

```text
claude plugin marketplace add tydandou/tracebook
claude plugin install tracebook@tracebook

git clone https://github.com/tydandou/tracebook.git
cd tracebook
claude --plugin-dir ./plugins/tracebook
```

更新时执行 `claude plugin marketplace update tracebook` 和
`claude plugin update tracebook@tracebook`，然后重启或运行 `/reload-plugins`。

**其他 Open Agent Skills 宿主：** 把
[`plugins/tracebook/skills/tracebook/`](plugins/tracebook/skills/tracebook/)
以 `tracebook` 名称复制到宿主的 Skill 目录，`SKILL.md`、`references/`、`assets/` 和
`scripts/` 保持在一起。

## 一个任务，两次会话

```text
第一次会话
> 诊断退款重试缺陷，并验证根因。

Tracebook  →  Agent 对照源码与测试验证结论
           →  持久结论连同证据一起被捕获

几天后的第二次会话
> 修改退款重试策略，但不能破坏现有行为。

Tracebook  →  Agent 在编辑前加载相关的当前结论
           →  从已验证上下文开始，而不是重新摸索
```

捕获不是把聊天记录倒进文件。每个权威知识页都有稳定身份、状态、版本历史和来源证据：

```markdown
---
knowledge_id: refund-retry-policy
status: current
version: 2
---

## Current

退款最多重试两次，每次超时 3 秒。

Evidence:
- `src/order/RefundController.java:L87`
```

如果任务没有产生经过验证、值得复用的结论，Tracebook 不会写入任何持久知识。
`python demo/cross_session_demo.py` 用真实 Runner 在临时仓库和临时知识根中跑通同一流程
（[在线演示](https://tydandou.github.io/tracebook/demo/)）。

## 它带来的差异

| 没有 Tracebook | 使用 Tracebook |
| --- | --- |
| 每次新会话都重新打开同一批文件 | 工作前加载相关结论 |
| 重要上下文随着聊天结束而消失 | 持久知识独立于聊天与业务仓库 |
| 过时笔记也可能显得权威 | 生命周期状态、历史和证据指纹明确表达变化 |
| 记忆方案通常需要服务或仓库文件 | 本地 Markdown、无需服务、业务仓库零写入 |
| 跨项目上下文依靠手工复制 | 稳定项目 ID 与显式系统关系约束检索范围 |

Tracebook 最适合长期维护的仓库、反复出现的事故处理、多仓库系统，以及需要检查
“Agent 为什么相信这个项目事实”的团队。它刻意不做语义搜索服务，也不会自动倾倒
Agent 看到的所有内容。如果你也希望解决这个问题，可以为
[Tracebook 点 Star](https://github.com/tydandou/tracebook) 关注后续进展。

## 快速开始

1. 在项目根目录中启动新的 Agent 会话。Git 为可选；同一 `origin` 的多个 clone 共享同一个
   项目。
2. 直接提出普通仓库任务，例如：`诊断这个问题并验证根因。` 宿主根据 Skill metadata 选择
   Tracebook，也可以用 `$tracebook` 显式调用。
3. 工作开始前，Tracebook 预检目标，并从最近一次完整的项目快照中无锁读取相关知识。
4. 任务改过文件时，收尾前先查出引用这些文件的知识，修订被本次改动推翻的结论。
5. 之后只捕获新的、经过验证的持久结论，并执行要求的健康检查。临时问答、纯日志分析、
   未经验证的推断或用户禁止写入时，不会写入。

也可以用自然语言引导它：

- `Use Tracebook while debugging this incident, but do not capture anything unless the root cause is verified.`
- `Capture this verified settlement term as reusable domain knowledge with its source evidence.`
- `Run a Deep Tracebook audit for the current project; keep findings as candidates for human review.`

知识通过 `Current`、`Pending`、`Deprecated`、`Superseded` 和 `Historical` 状态变化；
修订会把原结论保留在 History 中。runner 命令、JSON 字段和恢复步骤见
[REFERENCE.zh-CN.md](REFERENCE.zh-CN.md)；面向 Agent 的规则见
[`SKILL.md`](plugins/tracebook/skills/tracebook/SKILL.md)。

## 选择知识范围

| 范围 | 适用内容 | 存储位置 |
| --- | --- | --- |
| `project` | 单个项目特有的事实 | `01-projects/<可读名称>--<ID短码>` |
| `domain` | 可复用的业务术语、规则、流程或行业知识 | `02-domain` |
| `pattern` | 可复用的工程实践 | `03-patterns` |

应选择最窄且准确的范围。不能仅因为项目事实可能对其他地方有用，就把它提升为领域或
模式知识。

## 知识根与语言

知识默认保存在 `~/.tracebook`。如需使用其他根目录，在启动 Agent 前设置
`TRACEBOOK_ROOT`：

```sh
export TRACEBOOK_ROOT="$HOME/team-knowledge"
```

```powershell
$env:TRACEBOOK_ROOT = Join-Path ([Environment]::GetFolderPath('UserProfile')) 'team-knowledge'
```

新建的模板和项目页默认使用英文。如需中文，在该根目录第一次执行 `resolve` **之前**
手工创建 `<TRACEBOOK_ROOT>/.tracebook-state/config.json`：

```json
{
  "version": 1,
  "knowledge_language": "zh"
}
```

仅支持 `en` 和 `zh`。修改它不会翻译、改写、移动或删除已有知识，只影响以后创建或补齐
文档的语言。路径、链接、生命周期值和健康机器字段仍保持英文。

## 知识目录与多项目隔离

```text
~/.tracebook/
├── 00-global/          # 共享规则、工作流和健康状态
├── 01-projects/        # 每个项目一个可读、隔离的目录
├── 02-domain/          # 可复用业务知识
├── 03-patterns/        # 可复用工程知识
├── 04-systems/         # 显式微服务成员与有向关系
├── raw/                # 等待整理的原始材料
└── 99-archive/         # 历史材料
```

每个项目以不可变 `project_id` 标识。同一个规范化 remote 或已登记路径解析到同一项目，
因此多个 clone 共享知识，无关项目保持隔离；路径与 remote 命中不同项目时报告冲突，
不会自动合并。每次 capture 发布完整的不可变快照，读取方不会看到部分写入，不同项目
也不会争用锁。

## 链接策略

Markdown 链接是规范的输出格式：Tracebook 生成相对路径的标准 Markdown 链接，便于在不同
工具间移植。Wikilink 作为手工编辑的 Obsidian 知识的兼容输入，健康检查会审计它，但
Tracebook 不会生成 Wikilink。

## 隐私与边界

- 知识和健康状态都留在已配置的本地根目录。业务文件只在读取上下文或验证证据时读取，
  不会被复制。
- 运行 Tracebook 不向业务仓库写入任何内容，包括项目级 `AGENTS.md` 或配置。
- 不会自动确认业务陈述或 Deep 审计发现为真；证据和人工复核仍具有权威性。
- 现有外部知识**不会被自动导入**。把 `TRACEBOOK_ROOT` 指向某个位置是显式配置选择，
  而不是导入操作。

## 健康检查与人工确认

| 级别 | 典型行为 |
| --- | --- |
| Local | 没有更高级别触发条件时，只报告所选范围；不持久化任何结果。 |
| Light | 在知识写入后执行；检查链接、索引、来源、证据指纹和状态。 |
| Regular | 由时间间隔或累计改动触发；增加孤立页面、漂移、重复和日志检查。 |
| Deep | 达到阈值或显式请求审计时执行；对照证据抽样检查持久结论。 |

引用行内容变化和完整性问题会让项目风险变为 High；提示类候选和 pending 实体不抬高风险。
`check` 可以要求 Deep 工作，但只有 `audit` 才会真正执行。audit 扫描所选范围内
每个活跃的持久 Markdown 页面，并分别判断每个二级标题知识条目（schema-v2 实体只看
`## Current` 段）。
发现只是待人工复核的候选，候选为空也不能证明知识正确；任何健康命令都不会修改业务代码。
详见[`健康检查规则`](plugins/tracebook/skills/tracebook/references/health-check-rules.md)。

## 故障排查

- **Plugin 不可用：** 按[安装](#安装)中的说明确认 marketplace 来源，再启动新会话。
- **项目解析与预期不符：** 在项目根目录启动 Agent。多个 clone 应共享知识时，检查
  `git remote get-url origin`；路径与 remote 指向不同项目时，使用 `project-update` 或
  `project-bind-remote` 处理（见
  [REFERENCE.zh-CN.md](REFERENCE.zh-CN.md#更新项目位置或-remote)）。
- **知识出现在意外位置：** 检查启动 Agent 的环境中的 `TRACEBOOK_ROOT`。`preflight` 或
  `resolve` 返回的 `root_source`、`root_initialized` 和可选 `root_warning` 说明实际选中的
  根目录。
- **Capture 被拒绝：** `Current` 知识需要证据和允许的 scope/kind 组合。`Pending` 只用于
  持久但未解决的条目。
- **提示存在未完成事务：** 按
  [REFERENCE.zh-CN.md](REFERENCE.zh-CN.md#检查或恢复未完成事务) 处理，不要手工删除事务目录。

### Skill 没有自动触发？

部分第三方 API 网关会静默丢弃 Claude Code 的中途 system 消息，而 Skill 列表、延迟工具清单
和环境信息都在这条消息里。Codex 不受影响。以下两种方式任选其一，也可同时使用：

1. 在 `~/.claude/settings.json` 的 `"env"` 中，和网关地址放在一起：

   ```json
   "env": {
     "ANTHROPIC_BASE_URL": "<你的网关地址>",
     "CLAUDE_CODE_MODEL_CAPABILITIES": "-mid_conv_system"
   }
   ```

   这个未公开的内部变量让上述内容改随 user 消息发送。Claude Code 升级后请重新检查；
   改用官方 API 时和 `ANTHROPIC_BASE_URL` 一起删除。

2. 在用户级 `~/.claude/CLAUDE.md`（不是业务仓库的 CLAUDE.md）中加入以下内容，它随
   user 消息发送：

   ```markdown
   ## Tracebook
   - 在任何仓库开始软件开发工作（分析、调试、评审、修改、测试、构建、部署）前，先调用 Skill `tracebook:tracebook` 加载项目知识；任务结束后按其写入门禁评估是否捕获。
   - 通用问答或与项目无关的对话不调用。
   ```

   Tracebook 不会修改该文件；卸载时一并删除这段指令。

## 开发与发布验证

在仓库 clone 中执行：

```text
python -m unittest discover -s tests -v
python plugins/tracebook/skills/tracebook/scripts/validate_skill_package.py
python -m compileall -q plugins/tracebook/skills/tracebook/scripts plugins/tracebook/skills/tracebook/examples tests
git diff --check
```

CI 会在 Ubuntu、Windows 和 macOS 上使用 Python 3.10 与 3.13 运行同样的检查；缺少符号
链接权限的 Windows 主机可能跳过符号链接边界用例。PowerShell 支持等级见
[REFERENCE.zh-CN.md](REFERENCE.zh-CN.md#powershell-传输兼容性)。

## 参与贡献

改动应保持克制、有证据支持，并在 Skill、runner、测试和两种语言 README 之间保持一致。
提交 pull request 前，请运行上述验证命令。新增 runtime 能力的改动必须更新测试，且不能
削弱外部根目录或人工复核边界。

## 许可证

Apache-2.0。详见 [LICENSE](LICENSE)。
