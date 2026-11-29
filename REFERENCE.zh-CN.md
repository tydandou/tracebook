# Tracebook Runner 参考

[README](README.zh-CN.md) 介绍安装和日常使用。本页面向集成、问题诊断，以及需要可复现
runner 命令的场景。自然语言调用 Skill 仍是主要入口；面向 Agent 的规则见
[`SKILL.md`](plugins/tracebook/skills/tracebook/SKILL.md)。

下面的示例假定 shell 位于业务仓库根目录，`SKILL_DIR` 指向已安装的 Tracebook Skill，
并且已按 [README](README.zh-CN.md#知识根与语言) 设置 `TRACEBOOK_ROOT`。

## 日常工作流

### Skill 的读取与写入

工程工作开始前，Skill 只执行两次调用：`preflight` 和 `context-read-path`，然后只读
返回的相关文档。`read_paths` 中的根目录规则、项目索引、项目状态和健康页按需读取：
首次写入前读规则，没有具体检索词时读索引，任务涉及知识健康时读健康页。任务结束后，它先用
`--evidence-path` 反查本次修改过的文件，对照 diff 核对命中的知识，再执行持久写入门禁。

capture 在项目状态页的受管区块中保留最近 80 条事件，每个事件仍写入月度日志。
区块外人工摘要和旧内容原样保留，因此既有大页面不会自动缩小。
全局健康表保留所有范围的风险、检查日期和计数，将告警正文替换为 `Issues` 总数和
`Details` 链接；仅在任务明确涉及其他范围或要求全局审查时读取其他详情。
顶部旧字段不是全局合计，概览也不代表本次检查或跨范围原子快照。旧版长表只在获准
执行的健康重建时更新；preflight/context 保持只读，不覆盖已安装知识根的规则。

### 根目录选择

`preflight` 与 `resolve` 响应会说明根目录来自 `--root`、`TRACEBOOK_ROOT` 还是默认值。
显式 `--root` 与 `TRACEBOOK_ROOT` 不一致时仍以参数为准，但会返回 warning，避免把第二个
空知识根误认为预期存储位置。

### 新项目或不确定目标的预检

在当前仓库外创建新项目、或尚不能确定目标项目是否已有知识时，先运行只读 `preflight`。它不会创建目标目录、初始化知识根目录或注册项目：

```sh
python "$SKILL_DIR/scripts/tracebook_runner.py" preflight \
  --root "$TRACEBOOK_ROOT" \
  --cwd D:\workspace\new-service
```

### 解析

使用默认知识根目录时，可运行简短命令：

```text
python "$SKILL_DIR/scripts/tracebook_runner.py" resolve --cwd .
```

如需显式传入已配置的根目录：

```sh
python "$SKILL_DIR/scripts/tracebook_runner.py" resolve \
  --root "$TRACEBOOK_ROOT" \
  --cwd .
```

`resolve` 只在已配置的外部根目录中初始化或修复缺失的模板文件。每个项目拥有不可变的
`project_id`；当前项目路径和可选的标准化 Git remote 都会解析到该 ID。它返回 `root`、
`project` 和有序的 `read_paths`，不会搜索或导入另一个现有知识根目录。

`resolve` 是项目激活与维护命令，可能获得写锁。日常读取已激活项目的知识时，应使用下方无锁快照读取命令。

### 无阻塞读取已激活项目

已登记项目的日常开发读取使用 `context-read-path`。它不会初始化知识根、注册项目、修复健康状态、恢复事务或创建锁文件：

```sh
python "$SKILL_DIR/scripts/tracebook_runner.py" context-read-path \
  --root "$TRACEBOOK_ROOT" --cwd . --profile adaptive --query "订单重试规则"
```

如果返回 `PROJECT_ACTIVATION_REQUIRED`，先在具有写权限的环境执行一次 `resolve`，再重试读取。项目知识写入会生成完整的不可变快照；只有全部页面准备完成后才原子切换指针。因此读取方只能看到旧完整快照或新完整快照，不会看到部分写入。

### 更新项目位置或 remote

项目配置保存在外部知识根的 `01-projects/<可读名称>--<ID短码>/project.json`。项目名称是用户浏览、
检索时的主标签，可以重复；目录短码仅用于区分，完整 `project_id` 才是唯一身份。`01-projects/index.md`
按项目名称提供导航。路径与 remote 是解析到 `project_id` 的唯一索引。移动项目目录时，用下面的命令
替换完整 location 列表（重复 `--location` 可保留多个 clone）：

```text
python "$SKILL_DIR/scripts/tracebook_runner.py" project-update \
  --root "$TRACEBOOK_ROOT" \
  --project-id prj-... \
  --location D:\\workspace\\project
```

后续配置 remote 时，可显式绑定到既有项目；相同 remote 已属于另一个项目时会拒绝，而不会
自动合并知识：

```text
python "$SKILL_DIR/scripts/tracebook_runner.py" project-bind-remote \
  --root "$TRACEBOOK_ROOT" \
  --project-id prj-... \
  --remote github.com/acme/project
```

### 检查或恢复未完成事务

只有当每个 prepared 事务仍与其记录的哈希一致时，`resolve` 才会尝试安全地继续完成它。
如果恢复被拒绝，在采取任何手工操作前先检查外部根目录：

```sh
python "$SKILL_DIR/scripts/tracebook_runner.py" transactions \
  --root "$TRACEBOOK_ROOT"
```

`transactions` 是只读命令：不需要 `--cwd`，不会获取锁、创建模板或修改知识文件。其 JSON
会将每个事务标记为 `recoverable`、`blocked`、`cleanup-ready`、`writer-or-crash` 或
`invalid`，并返回诸如 `TARGET_CHANGED` 的结构化问题代码。

`writer-or-crash` 表示该事务已发布 intent 但尚无 manifest：它可能是仍在写入的活跃写者，
也可能是提交前崩溃的残留。只读诊断不取锁，因而无法区分两者——只有
`recover-transactions` 在 scope 锁下才能裁决。**不要手工删除这类目录**，
交给恢复命令处理。

仅当事务已确认安全时，才使用显式维护命令继续完成；它绝不会丢弃、隔离或覆盖已变更的目标：

```sh
python "$SKILL_DIR/scripts/tracebook_runner.py" recover-transactions \
  --root "$TRACEBOOK_ROOT"
```

项目与系统元数据写命令发现共享 `registry` scope 中存在未完成事务时，会返回
`TRANSACTION_RECOVERY_REQUIRED`。必须先执行上述只读诊断和显式恢复再重试；后续写入
不会覆盖已准备目标并把先前事务变成不可恢复状态。

### 捕获

捕获请求应先转换为带版本号的 ASCII 安全信封，再通过 stdin（`--request -`）交给
Runner。信封保留原始 UTF-8 字节并用 SHA-256 校验，因此不依赖控制台代码页，同一请求
可用于 Windows PowerShell 5.1/7.x、Bash 和 Zsh。请求体示例：

```json
{
  "operation": "create",
  "knowledge_id": "order-retry-eligibility",
  "scope": "project",
  "kind": "business-rule",
  "title": "Order retry eligibility",
  "body": "Only orders in the retryable state may re-enter fulfillment.",
  "evidence": [
    "src/order.py:L20-L38"
  ],
  "status": "current",
  "write_intent": "durable",
  "content_kind": "knowledge"
}
```

Linux 与 macOS（Bash 或 Zsh）使用：

```bash
{
  python "$SKILL_DIR/scripts/tracebook_request_envelope.py" --request - <<'JSON'
{"operation":"create","knowledge_id":"order-retry-eligibility","scope":"project","kind":"business-rule","title":"订单重试资格","body":"只有可重试状态的订单才能重新进入履约。","evidence":["src/order.py:L20-L38"]}
JSON
} | python "$SKILL_DIR/scripts/tracebook_runner.py" capture \
  --root "$TRACEBOOK_ROOT" --cwd . --request -
```

Windows PowerShell 5.1 或 PowerShell 7.x 使用：

```powershell
$request = @'
{"operation":"create","knowledge_id":"order-retry-eligibility","scope":"project","kind":"business-rule","title":"订单重试资格","body":"只有可重试状态的订单才能重新进入履约。","evidence":["src/order.py:L20-L38"]}
'@
& "$SKILL_DIR/scripts/New-TracebookRequestEnvelope.ps1" -Json $request |
  python "$SKILL_DIR/scripts/tracebook_runner.py" capture `
    --root "$env:TRACEBOOK_ROOT" --cwd . --request -
```

为保持兼容，Runner 仍接受原始 UTF-8 JSON。不要从 Windows PowerShell 5.1 直接把含
非 ASCII 字符的原始 JSON 管道给 Python：其原生命令管道默认使用 ASCII，字符到达
Python 前就会被不可逆地替换。系统会在任何知识写入前拒绝替换字符、常见乱码标记或
连续 ASCII `?`；只有原文确实需要这些字符时才使用 `--allow-suspicious-encoding`。

`--request <path>` 仍可读取知识根和业务仓库之外的既有文件；位于任一受治理目录内的请求
文件都会被拒绝，不要在这些目录中创建临时请求。

`Current` 知识必须包含证据列表。持久但明确尚未解决的条目可以使用 `Pending` 并提供
空证据列表；不能把 `Pending` 表述为已确认事实。证据格式 `src/order.py:L20-L38`
指向业务仓库中的依据，不会把源码复制到知识根目录。

普通 capture 是内容事件幂等的：重复同一内容事件会被跳过；正文、证据或生命周期状态发生
变化时会创建新事件，并保留先前条目。重复标题不表示隐式覆盖；结论被替代时，应使用
`Superseded` 及其 `replacement_knowledge_id` 明确记录。

### 检索

词面检索保留 `load_user_profile`、`src/load-user.py` 等完整标识符，并允许用 `load`
这样的组件发现连字符标识符。显式 Current 证据路径命中优先，其次为精确知识 ID、完整
标识符命中，其余按 BM25F 词面分数排序：标题、证据和正文分别加权，同一个词重复出现的加分
有上限，命中更多不同查询词的知识排在前面。分数只在同一次读取的候选范围内可比，不同知识库或
不同版本之间的数值不可直接比较。`--query refund-policy` 不会仅因共同的 `policy`
扩大结果，也不会隐藏引用 `refund-policy` 的其他知识；精确读取使用 `--knowledge-id`。
这些信号不代表业务适用性，采用结论前仍须完整读取正文并核验证据。

`adaptive` 先检索 Current，仅在合格 Current 零命中时用 History 发现实体；仍返回所选当前/as-of
版本，默认不附带 History，未显式指定 `--max-results` 时最多返回 5 个实体、20,000 字符，并输出
`adaptive_history_fallback`。不指定 `--profile` 时使用 Current-only 的
`default` 预设。涉及历史、版本、变更、Git 提交、代码演进、回归或“为什么修改”时，使用有界的审计预设；当前工作树的 `git status` 或 `git diff` 检查不要求读取 History，除非任务明确要求历史背景：

```sh
python "$SKILL_DIR/scripts/tracebook_runner.py" context-read-path \
  --root "$TRACEBOOK_ROOT" --cwd . \
  --profile audit --query "为什么重试行为发生变化"
```

`--profile audit` 允许通过 Current 或 History 发现符合条件的实体，默认上限为 30 个
实体和 50,000 个结果内容字符。历史命中后返回所选当前版本，并通过 `match_source`、
`matched_version` 标明命中来源；项目、kind、生命周期和 as-of 边界保持不变。
单独使用 `--include-history` 仍只附带已命中实体的历史。

对决定结论的实体，读取同一快照中的完整正文和证据：

```sh
python "$SKILL_DIR/scripts/tracebook_runner.py" context-read-path \
  --root "$TRACEBOOK_ROOT" --cwd . --knowledge-id order-retry-eligibility \
  --full-content --include-history
```

`--full-content` 必须配合 `--knowledge-id`；不同 kind 存在同 ID 时可加 `--kind`。
完整条目超出预算会明确省略，不静默裁剪正文。默认 `excerpt` 只取前 500 字符，
`excerpt_truncated` 与结果集合的 `truncated` 分开表示。历史同样受预算限制，不能无条件
声称已取得完整版本链。`historical`、`version_state` 与实体生命周期 `status` 含义不同。
domain/pattern 和明确的 legacy fallback 从同一次权威页读取取得正文与元数据；
`read_snapshots` 只表示项目快照，不承诺跨 scope 的原子快照。

显式上限覆盖预设。`max-results` 限制 current_context 中的实体数，`returned_count` 还包含
附带的历史版本。`max-chars` 计算 current_context、historical_context、warnings、
omitted_entities、history_omitted_entities 的紧凑 JSON 数组内容字符数（含条目间逗号）；
固定外壳、数组括号、请求回显和显式选择的项目来源不计入，因此不是格式化 JSON 整包上限。
`budget_chars_used` 报告用量；省略样本最多 10 个，每个含 `knowledge_id`、`title` 和权威页路径，
共享预算，计数保持完整。
`history_available: null` 表示尚未检查历史，而不是没有历史。

零结果、截断或依据不足时，使用源码路径、ID 或已记录术语定向补查。adaptive 可在 Current
零命中后找回只存在于 History 的术语；历史分析仍使用 audit。
组合读取时核对 `read_snapshots` 和版本，采用结论前核验适用性和源码。Skill 限制补查次数与总预算，
无法确认时说明缺口。只读的 audit 检索预设与会持久化 Deep 健康报告的 `audit` 命令不同。

### 有边界地读取关联微服务

当前项目始终是默认读取边界。用户明确点名其他服务时，先用 `project-search` 查找候选项目，再把选定的稳定 `project_id` 传给只读的 `context-read --project-id`；不能因共用知识根目录而扫描全部项目。

```sh
python "$SKILL_DIR/scripts/tracebook_runner.py" project-search \
  --root "$TRACEBOOK_ROOT" --query order-service

python "$SKILL_DIR/scripts/tracebook_runner.py" context-read \
  --root "$TRACEBOOK_ROOT" \
  --project-id prj-... --query "OrderPaid 事件契约"
```

可为一组微服务创建 `system`，登记成员与有向 API 或事件关系；`context --system-id sys-...` 选择当前目录项目与该系统成员的并集。该命令可能执行维护；日常只读查询优先使用 `context-read`。新项目明确参考某个来源项目时，使用没有 `--cwd` 的只读命令，因而不会注册尚未创建的目标项目：

```sh
python "$SKILL_DIR/scripts/tracebook_runner.py" context-read \
  --root "$TRACEBOOK_ROOT" --project-id prj-... \
  --profile reference --query "图片生成架构"
```

此视图只返回架构、模块和决策知识。跨项目结果保留来源项目，不能把来源服务事实写成当前服务事实。

功能开发或排障需要关联服务的接口契约、执行行为时，即使用户没有点名提供者，
Agent 也可以根据任务证据定位已注册项目，确认身份和允许读取的范围后定向执行
`context-read`，并读取关键条目的全文。本地有命中不代表上下文完整。
跨项目读取共用既有补查预算，证据足够便停止；检索引擎本身不推断依赖或自动扩大范围。

### 检查捕获范围

集成必须保持以下精确数据依赖：

```text
capture.changed_paths -> repeated check --changed
capture.new_paths     -> repeated check --new-path
capture.health_scope  -> check --scope
check_type Deep       -> audit --scope with the same health_scope
```

例如，根据返回的每条路径重复相应参数，组装检查命令：

```sh
python "$SKILL_DIR/scripts/tracebook_runner.py" check \
  --root "$TRACEBOOK_ROOT" \
  --cwd . \
  --source-root . \
  --changed "$CHANGED_PATH_1" \
  --changed "$CHANGED_PATH_2" \
  --new-path "$NEW_PATH_1" \
  --scope "$HEALTH_SCOPE"
```

未跟随 capture 的直接 `check` 或 `audit` 调用在省略 `--scope` 时默认使用
`project`。但在 capture 之后，缺失或无效的 `health_scope` 是错误：应停止并报告响应
不完整，绝不能回退到 `project`。

不带 `--changed`、也没有 Regular 或 Deep 触发条件的检查返回 `check_type: Local`：
只返回结果，不写健康页，健康页和风险等级保持上一次 Light、Regular 或 Deep 检查的结果。
`status: pending` 实体列在 `findings.pending_entities`，健康页只显示一行提示类计数。
pending 是生命周期状态，不是知识缺陷：不抬高风险等级，也不计入 `Pending Confirmations`；
后者只统计非实体页面中单独成行的 `Pending` 标记。

### 执行要求的 Deep 审计

`check_type: Deep` 表示需要执行 Deep 审计，不表示审计已经完成。必须复用同一个 capture
`health_scope`：

```sh
python "$SKILL_DIR/scripts/tracebook_runner.py" audit \
  --root "$TRACEBOOK_ROOT" \
  --cwd . \
  --source-root . \
  --scope "$HEALTH_SCOPE"
```

audit 会在同一把锁内跑一次完整的 Deep 级别 check，并把两者的合集写入健康页，不会覆盖
check 已发现的问题。单独的 Deep 级别 `check` 完成的是一次 Regular 检查：更新
`Last Regular Check`，不更新 `Last Deep Check`，因此在 audit 运行前后续 check 仍返回 Deep。
audit 只复查 current 状态的 schema-v2 实体的 `## Current` 段，跳过 History 以及
deprecated、superseded、pending 实体。schema-v2 实体的缺失证据只在 `check` 中以
`source_missing` 报告一次；`findings.missing_source_paths` 只覆盖没有 schema-v2
frontmatter 的页面。

审计报告包含候选发现。任何发现成为持久结论前，都必须由人对照证据进行确认。

### 证据指纹

capture 为每条 Current 文件证据记录内容指纹，写在实体 frontmatter 的
`evidence_fingerprints` 一行：`path:Lx-Ly` 记录引用行，不带行号的路径记录整个文件。
换行风格和行尾空白不参与比较。检查按内容比对，`git checkout`、`pull` 只刷新修改时间
时不会提示。引用行原样换了位置时报告新行号（`evidence_line_shifted`，提示类）；
引用行内容变化报告 `evidence_content_changed`（强信号）。代码变化后结论仍成立时，
重新提交同样的结论会产生新事件并更新指纹。

### 收尾流程

完整入库收尾可使用随包分发的
[收尾流程](plugins/tracebook/skills/tracebook/references/closeout-workflow.md)和
[可执行示例](plugins/tracebook/skills/tracebook/examples/verify_capture.py)。
它将 capture 返回的全部路径和 scope 传给 check，按需执行 Deep audit，分别保留写入、
警告、检查和审计结果；不会重试 capture，也不会把待复核发现认定为事实。
自动触发仍依赖宿主，确定性 CLI 测试不代表宿主触发可靠性。

## 结构化 JSON 字段

| 命令 | 返回字段 | 含义 |
| --- | --- | --- |
| `resolve` | `root`、`root_source`、`root_existed`、`root_created`、`root_initialized_before`、`root_initialized`、`project`、`read_paths` | 根目录来源和初始化结果、按 `project_id` 解析的项目记录与聚焦上下文路径 |
| `preflight` | `root_source`、`root_existed`、`root_initialized`、`target`、`registered`、`project`、`read_paths` | 只读检查根目录与目标；不初始化、不注册 |
| `project-search` | `projects` | 按名称、ID 或已登记信号查找项目候选项 |
| `context-read` | `current_context`、`historical_context`、`warnings`、`truncated` 及结果/截断元数据 | 不激活目标项目，仅读取选定的已登记项目 |
| `context-read-path` | `current_context`、`historical_context`、`warnings`、`truncated` 及结果/截断元数据 | 无锁读取已激活目标的最近一次完整项目快照 |
| `project-update` | `project` | 显式更新项目名称或完整 location 列表 |
| `project-bind-remote` | `project` | 将一个规范化 remote 绑定到既有项目 |
| `system-create` | `system` | 创建显式的多项目系统 |
| `system-bind-project` | `system` | 将已登记项目加入系统 |
| `system-relate` | `system` | 为两个系统成员登记有向关系 |
| `transactions` | `root`、`transactions` | 只读事务诊断与每个事务的处置状态 |
| `recover-transactions` | `recovered_paths` | 显式安全恢复结果；绝不执行丢弃或隔离 |
| `capture` | `changed_paths`、`new_paths`、`skipped`、`health_scope`、`event_id`、`warnings`、`check`（带 `--check` 时） | 知识事务结果、非致命清理告警、后续检查必须使用的范围，以及同次调用的检查结果 |
| `check` | `check_type`、`changed_paths`、`findings`、`review_candidate_counts` | 要求的健康级别、已持久化健康路径、结构化发现，以及按 reason 统计的项目复查候选数；带 `--changed` 时 `findings.review_candidates` 只列出变更页面的候选 |
| `audit` | `changed_paths`、`report`、`findings`、`check` | 已持久化 Deep 健康路径、Markdown 审计报告与结构化发现，以及同时跑的完整 check；`check.findings.review_candidates` 只列强信号候选，`check.review_candidate_counts` 按 reason 统计全部候选 |

当 `event_id` 可用时，它标识幂等的捕获事件。`skipped: true` 表示 capture 没有产生新的
知识写入。capture 的 `warnings` 不会回滚已经持久化的写入，例如尽力而为的快照剪枝失败
会在这里报告。`findings` 是供自动化消费的稳定 JSON；`audit` 另外返回面向人的 Markdown `report`。
消费者只能使用对应命令实际返回的字段。

## PowerShell 传输兼容性

兼容性按证据等级声明：

- Windows PowerShell 5.1 已通过真实原生命令管道做发布实测；v4.0.6 本地验证版本为
  5.1.26100.9168。
- PowerShell 7.x 由 Windows CI 的 `pwsh` 冒烟任务覆盖，并输出 hosted runner 的精确
  版本；v4.0.6 本地还实测了 7.6.5。辅助脚本只使用长期稳定的 PowerShell 语法及 .NET
  UTF-8、Base64、SHA-256 API，因此 7.4、7.5、7.6 均属于设计兼容范围；这不等于每次
  CI 都分别固定执行每个补丁版本。
- PowerShell 8 及未来版本在发布前无法声明“已实测”。由于原生命令管道只接收 ASCII，
  且脚本不依赖 7.x 专属能力，设计上预期可以向前兼容；升级后必须重新运行 PowerShell
  传输冒烟测试，才能把该引擎标记为已验证。
