# Tracebook

<p align="center">
  <img src="assets/tracebook-hero.svg" alt="Tracebook — memory that survives the chat" width="100%">
</p>

<p align="center">
  <a href="https://github.com/tydandou/tracebook/actions/workflows/ci.yml"><img src="https://github.com/tydandou/tracebook/actions/workflows/ci.yml/badge.svg?branch=master" alt="CI"></a>
  <a href="https://github.com/tydandou/tracebook/releases/latest"><img src="https://img.shields.io/github/v/release/tydandou/tracebook" alt="Latest release"></a>
  <a href="LICENSE"><img src="https://img.shields.io/github/license/tydandou/tracebook" alt="Apache-2.0 license"></a>
  <img src="https://img.shields.io/badge/Python-3.10%2B-3776AB" alt="Python 3.10 or newer">
</p>

<p align="center"><strong>A local, evidence-backed memory layer for coding agents.</strong></p>

<p align="center">
  <a href="https://tydandou.github.io/tracebook/">Website</a> ·
  <a href="#install">Install</a> ·
  <a href="#one-task-two-sessions">30-second tour</a> ·
  <a href="https://tydandou.github.io/tracebook/demo/">Live demo</a> ·
  <a href="https://tydandou.github.io/tracebook/#compare">Compare</a> ·
  <a href="README.zh-CN.md">简体中文</a>
</p>

Your coding agent should not rediscover the same architecture, incident root
cause, or business rule every time a chat starts. Tracebook loads only relevant
project knowledge before repository work, then preserves only conclusions that
are verified, durable, and backed by evidence.

It is a pure Agent Skill for Codex, Claude Code, and other Open Agent Skills
hosts: **no server, database, daemon, lifecycle hook, API key, or file written
to your business repositories.** Knowledge stays as inspectable Markdown under
`~/.tracebook`. The current release is stable for its documented scope and
verified in CI on Python 3.10 and 3.13 across Ubuntu, Windows, and macOS.

## Install

Requires Python 3.10 or newer. The `4.1.0` release uses the `v4.1.0` tag. Start
a new agent session after installing; removing the plugin never touches the
knowledge root.

**Codex** (tagged release, or a local clone for development):

```text
codex plugin marketplace add tydandou/tracebook --ref v4.1.0
codex plugin add tracebook@tracebook

git clone https://github.com/tydandou/tracebook.git
cd tracebook
codex plugin marketplace add .
codex plugin add tracebook@tracebook
```

If `codex plugin add` reports the plugin was not found, the
marketplace source is absent from the active profile
(`codex plugin marketplace list`); re-add it.
To switch tags, run `codex plugin remove tracebook@tracebook` and
`codex plugin marketplace remove tracebook`, then install again.

**Claude Code** (marketplace, or a local clone):

```text
claude plugin marketplace add tydandou/tracebook
claude plugin install tracebook@tracebook

git clone https://github.com/tydandou/tracebook.git
cd tracebook
claude --plugin-dir ./plugins/tracebook
```

Update with `claude plugin marketplace update tracebook` and
`claude plugin update tracebook@tracebook`, then restart or run
`/reload-plugins`.

**Other Open Agent Skills hosts:** copy
[`plugins/tracebook/skills/tracebook/`](plugins/tracebook/skills/tracebook/)
as `tracebook` into the host's Skill directory, keeping `SKILL.md`,
`references/`, `assets/`, and `scripts/` together.

## One task, two sessions

```text
Session 1
> Diagnose the refund retry bug and verify the root cause.

Tracebook  →  the agent verifies the finding against source and tests
           →  the durable conclusion is captured with its evidence

Session 2, days later
> Change the refund retry policy without breaking existing behavior.

Tracebook  →  the relevant current conclusion is loaded before editing
           →  the agent starts from verified context instead of rediscovery
```

Capture is not a transcript dump. A stored authority page has a stable identity,
status, version history, and source evidence:

```markdown
---
knowledge_id: refund-retry-policy
status: current
version: 2
---

## Current

Refunds retry at most twice with a 3-second timeout.

Evidence:
- `src/order/RefundController.java:L87`
```

If a task produces no verified, reusable conclusion, Tracebook writes nothing.
`python demo/cross_session_demo.py` runs the same flow with the real runner in a
temporary repository and knowledge root
([live demo](https://tydandou.github.io/tracebook/demo/)).

## The difference

| Without Tracebook | With Tracebook |
| --- | --- |
| Each new session reopens the same files | Relevant conclusions are loaded before work |
| Important context disappears with the chat | Durable knowledge lives outside the chat and repository |
| A stale note can look authoritative | Lifecycle states, history, and evidence fingerprints make change explicit |
| Memory systems add services or repo files | Local Markdown; no service and zero business-repo writes |
| Cross-project context is copied manually | Stable project IDs and explicit system relations bound retrieval |

Tracebook is most useful for long-lived repositories, recurring incident work,
multi-repository systems, and teams that need to inspect why an agent believes a
project fact. It is intentionally not a semantic search service or an automatic
dump of everything an agent sees. If you want this solved,
[star Tracebook](https://github.com/tydandou/tracebook) to follow it.

## Quick Start

1. Open a new agent session in the project root. Git is optional; clones with
   the same `origin` share one project.
2. Ask for normal repository work, such as `Diagnose this issue and verify the
   root cause.` The host selects Tracebook from its Skill metadata, and
   `$tracebook` invokes it explicitly.
3. Before work, Tracebook preflights the target and reads only the relevant
   knowledge from the latest committed project snapshot, without taking a lock.
4. Before closing a task that modified files, it looks up knowledge that cites
   those files and revises any conclusion the change made outdated.
5. It then captures only a new, verified, durable conclusion and runs the
   required health check. Temporary Q&A, pure log analysis, unverified
   inference, or a user prohibition produces no write.

You can steer it in plain language:

- `Use Tracebook while debugging this incident, but do not capture anything unless the root cause is verified.`
- `Capture this verified settlement term as reusable domain knowledge with its source evidence.`
- `Run a Deep Tracebook audit for the current project; keep findings as candidates for human review.`

Knowledge changes through `Current`, `Pending`, `Deprecated`, `Superseded`, and
`Historical` states; a revision keeps the former conclusion in History. Runner
commands, JSON fields, and recovery procedures are in
[REFERENCE.md](REFERENCE.md); the Agent-facing rules are in
[`SKILL.md`](plugins/tracebook/skills/tracebook/SKILL.md).

## Choose a Knowledge Scope

| Scope | Use it for | Stored under |
| --- | --- | --- |
| `project` | Facts specific to one project | `01-projects/<readable-name>--<id-suffix>` |
| `domain` | Reusable business terminology, rules, processes, or industry knowledge | `02-domain` |
| `pattern` | Reusable engineering practice | `03-patterns` |

Choose the narrowest accurate scope. Project facts should not be promoted to
domain or pattern knowledge merely because they might be useful elsewhere.

## Knowledge root and language

Knowledge is stored at `~/.tracebook` by default. To use another root, set
`TRACEBOOK_ROOT` before starting the agent:

```sh
export TRACEBOOK_ROOT="$HOME/team-knowledge"
```

```powershell
$env:TRACEBOOK_ROOT = Join-Path ([Environment]::GetFolderPath('UserProfile')) 'team-knowledge'
```

Created templates and project pages are in English. For Chinese, create
`<TRACEBOOK_ROOT>/.tracebook-state/config.json` yourself **before the first
`resolve`** for that root:

```json
{
  "version": 1,
  "knowledge_language": "zh"
}
```

The only values are `en` and `zh`. Changing it
never translates, rewrites, moves, or deletes existing knowledge; it affects
only documents created or repaired later. Paths, links, lifecycle values, and health machine fields stay
English.

## Knowledge Layout and Multi-Project Isolation

```text
~/.tracebook/
├── 00-global/          # shared rules, workflow, and health state
├── 01-projects/        # one readable, isolated directory per project
├── 02-domain/          # reusable business knowledge
├── 03-patterns/        # reusable engineering knowledge
├── 04-systems/         # explicit microservice members and directed relations
├── raw/                # original material awaiting organization
└── 99-archive/         # historical material
```

Each project is identified by an immutable `project_id`. The same normalized
remote or registered location resolves to the same project, so clones share
knowledge while unrelated projects stay isolated; a path and remote that match
different projects are reported as a conflict, never merged. Each capture
publishes a complete immutable snapshot, so readers never see a partial write
and different projects do not contend for locks.

## Link Policy

Markdown links are the canonical output format: Tracebook generates relative
Markdown links that stay portable across tools.
Wikilinks are accepted as compatibility input for hand-edited Obsidian
knowledge; health checks audit them, but Tracebook does not generate them.

## Privacy and Boundaries

- Knowledge and health state stay in the configured local root. Business files
  are read only for context or evidence validation, never copied.
- Operating Tracebook writes nothing to business repositories, including no
  project-level `AGENTS.md` or configuration.
- Nothing confirms a business statement or Deep-audit finding automatically;
  evidence and human review remain authoritative.
- Existing external knowledge is **not imported automatically**. Pointing
  `TRACEBOOK_ROOT` at a location is an explicit choice, not an import.

## Health Checks and Human Review

| Level | Typical behavior |
| --- | --- |
| Local | Reports on the selected scope when no higher trigger applies; persists nothing. |
| Light | Follows a knowledge write; checks links, indexes, sources, evidence fingerprints, and status. |
| Regular | Triggered by elapsed time or accumulated changes; adds orphan, drift, duplicate, and log review. |
| Deep | Requested by a threshold or an explicit audit; samples durable conclusions against evidence. |

Changed cited lines and integrity problems raise a project to High risk;
advisory prompts and pending entities do not. A `check` can request Deep work,
but only `audit` performs it. Audit scans every active durable Markdown page in
the scope and evaluates each level-two knowledge entry (for a schema-v2 entity,
only its `## Current` section). Its findings are candidates for human review;
an empty list does not prove the knowledge is correct, and no health command
modifies business code. See the
[`health check rules`](plugins/tracebook/skills/tracebook/references/health-check-rules.md).

## Troubleshooting

- **The Plugin is unavailable:** confirm the marketplace source as described in
  [Install](#install), then start a new session.
- **Unexpected project resolution:** start the agent in the project root. Check
  `git remote get-url origin` when clones should share knowledge; a path/remote
  conflict is resolved with `project-update` or `project-bind-remote`
  ([REFERENCE.md](REFERENCE.md#update-a-project-location-or-remote)).
- **Knowledge is in an unexpected location:** check `TRACEBOOK_ROOT` in the
  environment that launched the agent. The `root_source`, `root_initialized`,
  and any `root_warning` fields in `preflight` or `resolve` show the selected
  root.
- **Capture is rejected:** `Current` knowledge needs evidence and an allowed
  scope/kind combination. Use `Pending` only for a durable unresolved item.
- **A pending transaction is reported:** follow
  [REFERENCE.md](REFERENCE.md#inspect-or-recover-pending-transactions); do not
  delete transaction directories by hand.

### Skill not triggering automatically?

Some third-party API gateways silently drop Claude Code's mid-conversation
system message, which carries the skill listing, the deferred tool list, and
environment details. Codex is not affected. Use either fix, or both:

1. Next to the gateway URL in `~/.claude/settings.json`:

   ```json
   "env": {
     "ANTHROPIC_BASE_URL": "<your gateway URL>",
     "CLAUDE_CODE_MODEL_CAPABILITIES": "-mid_conv_system"
   }
   ```

   This undocumented internal switch moves that content into the user message.
   Recheck it after Claude Code upgrades, and remove it together with
   `ANTHROPIC_BASE_URL`.

2. In your user-level `~/.claude/CLAUDE.md` (not a business repository's),
   which travels in the user message:

   ```markdown
   ## Tracebook
   - Before any software-development work in a repository (analysis, debugging, review, changes, tests, builds, deploys), invoke the Skill `tracebook:tracebook` to load project knowledge; after the task, evaluate its write gate for capture.
   - Do not invoke it for general Q&A or conversations unrelated to a project.
   ```

   Tracebook never edits this file; remove the lines if you uninstall it.

## Development and Release Verification

From a repository clone:

```text
python -m unittest discover -s tests -v
python plugins/tracebook/skills/tracebook/scripts/validate_skill_package.py
python -m compileall -q plugins/tracebook/skills/tracebook/scripts plugins/tracebook/skills/tracebook/examples tests
git diff --check
```

CI runs the same checks with Python 3.10 and 3.13 on Ubuntu, Windows and macOS;
symlink boundary cases may be skipped on Windows hosts without symlink
privileges. PowerShell support levels are in
[REFERENCE.md](REFERENCE.md#powershell-transport-compatibility).

## Contributing

Keep changes narrow, evidence-backed, and consistent across the Skill, runner,
tests, and both README languages. Run the verification commands above before
opening a pull request. Changes that add runtime capabilities must update tests
and must not weaken the external-root or human-review boundaries.

## License

Apache-2.0. See [LICENSE](LICENSE).
