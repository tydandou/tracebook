---
name: tracebook
description: MUST invoke before any software-development work in the session. This includes analysis, scaffolding a new project, debugging, review, code changes, tests, builds, deploys, CI/CD, and incidents. It applies to work outside the current repository too. Loads external project knowledge context first. After task completion, evaluates the write gate for durable knowledge capture. Skip only for general Q&A or non-project conversations. Load SKILL.md using Tracebook’s path in the skill catalog.
---

# Tracebook

Use Tracebook as the external, durable knowledge layer for a coding task. Keep
business code and long-lived project analysis separate.

## Quick Start

Copy these commands. `SKILL_DIR` holds this `SKILL.md`; `ROOT` is
`TRACEBOOK_ROOT` when set, else `~/.tracebook`; `CWD` is the target project root
(its Git root when available), not necessarily your shell's cwd.

```bash
# 1. Before any work: read-only check. If it returns blocked:true, run the
#    command in required_action.argv, then continue with step 2.
python "$SKILL_DIR/scripts/tracebook_runner.py" preflight --root "$ROOT" --cwd "$CWD"

# 2. Load task context (lock-free read). Add --evidence-path <file> to find
#    knowledge backed by a specific source file.
python "$SKILL_DIR/scripts/tracebook_runner.py" context-read-path \
  --root "$ROOT" --cwd "$CWD" --profile adaptive --query "<task text>"

# 3. After the task, once per knowledge item that passes the write gate.
#    Wrap UTF-8 as an integrity-checked ASCII envelope; never write a temp file.
#    --check runs the post-write health check in the same call.
{
  python "$SKILL_DIR/scripts/tracebook_request_envelope.py" --request - <<'JSON'
{
  "operation": "create",
  "knowledge_id": "refund-retry-policy",
  "scope": "project",
  "kind": "decision",
  "title": "Refund retry policy",
  "body": "Refunds retry at most twice, 3s timeout each.",
  "evidence": ["src/order/RefundController.java:L87"]
}
JSON
} | python "$SKILL_DIR/scripts/tracebook_runner.py" capture \
  --root "$ROOT" --cwd "$CWD" --request - --today "$(date +%F)" --check
```

On Windows PowerShell 5.1 or 7, put the same JSON in a here-string and pipe
`New-TracebookRequestEnvelope.ps1 -Json $request` to the Runner. The envelope
is ASCII-only and carries the original UTF-8 SHA-256, so native-command pipe
encoding and console code pages cannot alter it. Legacy raw UTF-8 JSON remains
accepted, but it is unsafe for non-ASCII text through PowerShell 5.1's default
pipeline. A request with high-confidence lossy-text markers is rejected before
project resolution; use `--allow-suspicious-encoding` only for intentional
ASCII question-mark runs or replacement-marker text.

Its response includes the write and its `check` (see Verify Knowledge Writes). For a complete
capture → immediate user summary → check → conditional audit → final review
sequence, read the [closeout workflow](references/closeout-workflow.md) and use
the packaged [executable example](examples/verify_capture.py) with the retained
capture response. It preserves separate write/check/audit results and never
replays capture. The block above
settles only which command to run; the sections below govern when each step
applies and what may be captured.

Every runner command prints one compact UTF-8 JSON object on stdout. Read that
output as it is returned. Do not truncate it with `head`, re-print it, or parse
it with an ad-hoc script: in real sessions that post-processing, not the
runner, caused most failed Tracebook calls (missing keys, cut-off JSON, console
encoding errors). Extract a single documented key only when a following
command needs its value, such as a new `system_id`.

## Hard Boundaries

- Use `TRACEBOOK_ROOT` when set; otherwise use `~/.tracebook` as the default external knowledge root.
- Do not modify business repositories to install or operate Tracebook.
- Do not discover, import, copy, or modify an existing external knowledge root automatically.
- Do not create a project-level `AGENTS.md` in a knowledge directory.
- Do not store raw chat transcripts, complete logs, or unverified AI assertions
  as durable knowledge.
- Do not run an MCP service, daemon, cloud service, vector database, or
  API-key-dependent workflow.

## Initialize and Resolve Context

1. Set `SKILL_DIR` to the directory containing this `SKILL.md`. Identify the
   intended target path, not merely the agent's current working directory.
   For an existing project, resolve its Git root when available and read its
   `AGENTS.md` when present. For a new or uncertain target, first run
   `$SKILL_DIR/scripts/tracebook_runner.py preflight --root <external-root>
   --cwd <intended-target>` before creating files. `preflight` is read-only:
   it must not initialize a root or register a project.
2. Set the external root to `TRACEBOOK_ROOT` when configured, otherwise
   `~/.tracebook`. Run `$SKILL_DIR/scripts/tracebook_runner.py preflight --root
   <external-root> --cwd <project-root>` first. For an already registered
   project, load task context with `context-read-path --root <external-root>
   --cwd <project-root> --profile adaptive --query <task text>`. This is the normal lock-free read
   path: it does not initialize, register, repair health, recover transactions,
   or create lock files.
   If `preflight` returns `blocked: true`, execute the command in
   `required_action.argv`, then run `context-read-path` before beginning
   software-development work.
3. Run `$SKILL_DIR/scripts/tracebook_runner.py resolve --root <external-root>
   --cwd <project-root>` only to activate an unregistered project, repair a
   root, seed a legacy project's first snapshot, or before a write/health
   operation that requires maintenance permission. `resolve` may acquire locks
   and modify the external knowledge root; do not present it as a read command.
4. New roots are initialized as schema version 2. A pre-existing root without
   the schema-v2 marker is rejected explicitly: never migrate, infer IDs for,
   or mix legacy knowledge pages with schema-v2 authority pages.
5. The runner creates or repairs only missing external-root template files,
   resolves the project from its registered location and optional normalized
   Git remote, and returns the required `read_paths` plus `knowledge_language`.
6. Do not initialize a project directory beyond `index.md` and
   `project-status.md` until there is durable knowledge to write.
7. If `resolve` refuses transaction recovery, do not edit
   `.tracebook-state` manually. Run
   `$SKILL_DIR/scripts/tracebook_runner.py transactions --root <external-root>`
   first. This diagnostic command is read-only and reports whether each
   transaction is recoverable or blocked. Run `recover-transactions` only for
   an explicit safe roll-forward; it never discards, quarantines, or overwrites
   a changed target.
8. Use the returned `knowledge_language` for future human-readable knowledge
   content. `zh` means write new explanatory prose in Chinese; `en` means
   English. Do not translate or rewrite existing entries merely because the
   root preference changed. Keep paths, Markdown links, lifecycle values,
   evidence references, and structured JSON fields unchanged.

Do not decide that knowledge is irrelevant before the preflight/read phase.
An empty structured result is valid; skipping Tracebook because the target is
new, outside the current repository, or of uncertain relevance is not valid.

## Load Knowledge Before Engineering Work

For nontrivial software-repository work, default to this read phase even when
the user did not explicitly request Tracebook. The opening read is two calls:
`preflight`, then `context-read-path`. The `read_paths` that `preflight` returns
are read on demand, not by default:

- the external root `AGENTS.md` before the first capture in a session, or when
  a root rule is in question;
- the project `index.md` when there is no concrete search key, or when a
  structured read returned nothing useful;
- `project-status.md` when the task asks about recent changes or ongoing work;
- the project `health-status.md`, including manual notes, and the global health
  overview when the task concerns knowledge health, an audit, a stale or
  missing source, or a finding a read just reported.

The global overview is persisted state, not a fresh check; follow other scope
links only for an explicitly scoped task or a global health review. Then select
only documents relevant to the task.
Repository-local design documents are task input even when they are ignored or
untracked by Git. Discover relevant project documents from the filesystem, not
from `git ls-files` or an ignore-aware file list alone. Use each document's
declared status, baseline, and later superseding decisions to judge authority;
Git tracking is release-review metadata, not a truth or relevance boundary.
For portable `rg` searches, use this sequence:

1. Set the working directory to the search root and use `.` as the path.
2. Pass quoted file patterns with `-g`.
3. When scope matters, list the selected files first:
   `rg --files . -g 'ddl/*.sql' -g 'test_*.py'`.
4. Search the selected files:
   `rg -n -e '<pattern>' . -g 'ddl/*.sql' -g 'test_*.py'`.

If already in `ddl`, use `-g '*.sql'`. This keeps commands portable across
PowerShell, Bash, and Zsh; check stderr and the file list when completeness matters.

Do not load the knowledge root's own complete logs, raw material, archive
directories, or `99-archive` without a tracing, audit, deep-health, or
explicit-user reason. This bounds what is read out of the knowledge base; a log
the user supplies for analysis is task input and is unaffected. After
`preflight`, call `tracebook_runner.py context-read-path --cwd
<project-root> --profile adaptive --query <task text>` and read only the returned schema-v2
authority pages. It returns the last committed project snapshot without
blocking on a same-project writer. A `PROJECT_ACTIVATION_REQUIRED` response
means the target has not been registered and must be activated with `resolve`
before project context can be read. Context failure must be reported and may
fall back to index navigation; do not pretend a structured search succeeded.
Retrieval matches literal tokens (CJK bigrams, whole English words and identifier
components) with no stemming or synonyms, so query with words that appear in the
knowledge; if a query returns nothing, retry with terms from the project index or
an exact `knowledge_id` rather than a paraphrase. Identifier matches do not
establish business applicability.

The adaptive opening profile returns at most 5 entities by default; truncated
results list the rest by `knowledge_id` and `title` in `omitted_entities` for a
follow-up `--knowledge-id` read. It searches Current first. Only when that query has
zero eligible Current matches does it use History to discover an entity, and it
still returns the selected Current/as-of version without attaching History by
default. Check `adaptive_history_fallback`, `match_source`, and
`matched_version`; adaptive does not infer synonyms, judge relevance, widen
scope, or replace the explicit audit required for historical analysis. For
history, versions, changes, commits, regressions, or why a decision changed, use
`--profile audit` before concluding; `--include-history` alone only attaches
history to entities already found.

An empty, truncated, or merely related result is not enough to establish a
conclusion: read decisive entities in full with `--knowledge-id <id>
--full-content`, because a 500-character `excerpt` is a discovery aid, not a full
fact. To find knowledge backed by a source file from a stack trace or log, pass
`--evidence-path <path>` once per file; formal `## Current` evidence matches are
marked `evidence_match: true` and ranked first.

The opening read is not the only retrieval. Query again whenever a new file path,
identifier, or `knowledge_id` is in hand, and treat a retrieved conclusion that
contradicts a log or the current source as a finding rather than as truth. Follow
[retrieval timing rules](references/retrieval-timing-rules.md) for follow-up
budgets, History, and when to stop.

## Related Projects and System Relations

Start with the active project. Read a related project only when the task depends
on its interface, service, or shared contract, or when a specific information gap
needs its evidence; identify it from `preflight` relations plus source,
configuration, logs, or verified knowledge, and use `project-search` when its ID
is unknown. Read it with the lock-free `context-read --root <external-root>
--project-id <project-id> --profile adaptive --query <concrete-key>`. Results keep
their source project; never scan all registered projects. Use `--profile
reference` only when the user asks to reuse an existing project's architecture.

Register a system relation yourself only when both projects are already
registered, the link is a stable delivery dependency, and its direction and kind
are unambiguous; otherwise do nothing and do not ask. Report a created relation
in the final task report.

Read [cross-project reading rules](references/cross-project-reading-rules.md)
before any of these steps: it holds the selection rules, the `reference` and
system-context commands, and the relation commands.

Follow [reading rules](references/reading-rules.md) for selection and length
limits. Load these references only when their rule applies:

- [directory rules](references/directory-rules.md)
- [automatic creation rules](references/auto-creation-rules.md)
- [writing rules](references/writing-rules.md)
- [frontmatter rules](references/frontmatter-rules.md)
- [source attribution rules](references/source-attribution-rules.md)
- [index maintenance rules](references/index-maintenance-rules.md)
- [log and status rules](references/log-status-rules.md)
- [knowledge lifecycle rules](references/knowledge-lifecycle-rules.md)
- [synthesis rules](references/synthesis-rules.md)
- [health check rules](references/health-check-rules.md)
- [cross-project reading rules](references/cross-project-reading-rules.md)
- [retrieval timing rules](references/retrieval-timing-rules.md)

## Evaluate the Write Gate After the Task

Every engineering task must evaluate the write gate before the final response.
The final report must state a capture and health result when verified durable
knowledge was written. Routine work with no durable conclusion needs no skip
message; explain a skipped capture only when the user asks, capture fails, or
an important unverified/conflicting conclusion remains.

Treat tests and logs as evidence, not durable knowledge by themselves. A root
cause backed by logs **plus** source, configuration, or reproduction does pass
the gate: a defect investigation that read the code to locate the fault normally
qualifies, and that conclusion is worth keeping. What fails is a conclusion
resting on logs alone, temporary Q&A, unverified inference, or when the user
prohibits a write. Never capture raw logs as the knowledge itself.

Evaluate against the task's final state. If source, tests, configuration, Git
commit or tag, deployment, or release state changes after a capture, re-read the
affected `knowledge_id` and evaluate the write gate again. A release entity is
created or revised only after its final tag target, verification results, and
published state are known. Preserve an earlier verified event in History; do not
rewrite it as though it never occurred.

When the task modified files in the current repository, reverse-query them
once before evaluating the write gate: `context-read-path --profile adaptive`
with one `--evidence-path` per modified file and no `--query`. Compare each
`evidence_match: true` Current entity with this task's diff. Revise it from its
returned `version` only when its conclusion no longer holds; read an
`omitted_entities` item by `--knowledge-id` only when its `title` relates to the
change. If `omitted_samples_truncated` is true, some matches were not listed at
all: repeat the lookup with one `--evidence-path` per call. When a matched
entity cites line ranges in a file the diff changed, confirm the cited lines
still hold what the conclusion relies on; if they moved, revise the evidence to
the new range even when the conclusion itself is unchanged. List the checked IDs
and outcomes in the final report. This lookup is how a task finds knowledge its
own edits may have outdated before any check runs. To re-confirm an unchanged
conclusion against changed code, revise it with the same content: capture
records fresh fingerprints.

That lookup covers only the current project. When the task changed something
other services consume — a route, request or response field, message schema, or
shared configuration key — and `preflight` lists related projects, run one
`context-read --project-id <related-id>` per directly related project with the
pre-change identifier as `--query`. Report hits as consumer knowledge that may be
affected; revise another project's entity only after verifying its source, and
otherwise name it as unverified in the final report. Health checks cannot flag
this: each project's evidence lives in its own repository.

A revise records a material change to the durable entity: its conclusion,
governed evidence, title, or lifecycle facts. New evidence warrants a revise
when it replaces a moved or obsolete source, resolves a health finding, or
materially changes the support for the conclusion. Formatting-only edits and
incidental investigation notes do not; keep those out of durable knowledge or
capture a genuinely independent fact as its own entity.

A proposed direction that has not been authorized for implementation is never
the current version of the main entity. Record it as its own entity with
`status: pending` and `change-status` it to `deprecated` once it is dropped;
writing it as the main entity's Current costs an extra version the moment it is
overturned.

Evaluate the write gate per atomic knowledge item, never per whole task. A task
that produces several independent facts commits each that is new or
materially changed, useful after the conversation, and has a governed
destination — one `capture` call each. Never let one unverified item block the capture of an
already-verified item. Skip an item only when it cannot be split further and its
core conclusion has no evidence. An explicit no-write request disables capture,
not relevant read-only context loading.

An implemented-but-not-yet-accepted change is durable knowledge: capture the
fact that the code or configuration was changed with `status: current`, and
state its verification status and uncovered scope explicitly. Do not write it as
"risk fully closed". Capture a long-lived, clearly unresolved risk as its own
entity with `status: pending`. Do not withhold the confirmed facts because a
dependency — often third-party — cannot yet be confirmed; record that dependency
as a separate `pending` item instead.

Write only verified, durable knowledge: business rules, terminology, scenarios,
module relationships, architecture changes, code paths, API or database
changes, bug root causes, verification conclusions, important risks, and
reusable cross-project patterns.

Classify the destination before writing. Use project documents for
project-specific facts, `02-domain` for reusable business knowledge, and
`03-patterns` for reusable engineering knowledge. Update indexes and status
summaries. Add source references for critical facts; mark incomplete evidence
as `Pending`. Pipe an explicit, ASCII-safe envelope through stdin as shown in
Quick Start, and consume the response's `changed_paths` and `new_paths`. Never
write a temporary request file. (`--request <path>` stays supported for a
pre-existing file outside both governed trees; a path resolving inside the
knowledge root or the business repository is rejected with `INVALID_REQUEST`.)

Each entity body should make explicit: the conclusion as a concrete fact with no
inference mixed in; the evidence located in source, config, logs, tests, or a
Git diff; the verification status (static / runtime / end-to-end / pending); the
scope of services and entry points the conclusion applies to; and only the open
items directly tied to that entity. Prefer "code changed, SIT acceptance
pending, gateway network isolation unverified" over "security fix fully closed".

The request must declare `operation` and a stable lowercase-hyphenated
`knowledge_id`. Use `create`
only for a missing entity. Use `revise` or `change-status` with
`expected_version` for an existing entity; title, body, evidence, and lifecycle
changes retain the original ID. `event_id` remains content-event idempotence,
not entity identity. The runner renders one Markdown authority page per entity
with a Current section and versioned History. `event_id` is output only: the
runner generates it and echoes it in the capture response and as a
`<!-- tracebook:event:... -->` page marker. Never copy it back into a capture
request — an `event_id` field is rejected as unknown.
Never submit raw transcripts, complete logs, temporary answers, or an
unverified inference as a capture. Use `status: current` with an `evidence`
list for confirmed knowledge. Write file evidence as a relative `path`,
`path:L12` or `path:L12-L40`, one entry per range; put any other locator (a
spreadsheet sheet and row, a document section, a log excerpt, a query) in a
`command:` or `human:` entry, since capture rejects other suffixes. Use `status: pending` for a durable item that is
confirmed to exist but not yet verified or resolved — a known open risk or
awaited acceptance, not an evidence-poor guess; it may have an empty `evidence`
list. Use
`status: deprecated` for information that no longer applies. Use
`status: superseded` only with a `replacement_knowledge_id` for an existing
`current` successor knowledge entity. A replacement pointer is invalid for all
other statuses. The successor is resolved beside the entity
it replaces, so a project entity requires a successor of the same `kind`;
domain and pattern paths carry no kind and accept any. When the successor is a
different project kind it is usually a different fact rather than a new version
— use `deprecated`, which needs no replacement, instead of forcing a pointer.

The same entity event is idempotent. A changed body, evidence, title, or
lifecycle state requires an explicit revise/status operation and preserves the
prior version in History. Do not use a repeated title as an implicit overwrite.

Use a lowercase-hyphenated `kind` to select the governed destination; project
kinds include `architecture`, `api`, `business-rule`, `database`, `module`,
`source-map`, `terminology`, `decision`, `incident`, and `change`. `domain`
and `pattern` scopes also use a stable kind. Retired request fields such as
`category`, `topic`, and `replacement` are rejected; use `kind` and
`replacement_knowledge_id` as the schema-v2 contract defines.
Project entity paths are derived from scope, kind, and `knowledge_id`; domain
and pattern paths use scope plus `knowledge_id`, while `kind` remains governed
metadata. Do not create aggregate pages or use a topic split to route schema-v2 knowledge. Apply
frontmatter and lifecycle labels when required.
## Verify Knowledge Writes

Use [closeout workflow](references/closeout-workflow.md) when executing this
phase, especially across Windows host/shell boundaries or after partial
failure. A skipped capture is no new write, not proof of a new health check.
If verification fails after capture, report the committed write separately
from incomplete health verification; do not retry capture to fix a check.

After every successful capture, require `changed_paths`, `new_paths`, and
`health_scope` in its structured JSON. Stop and report an incomplete runner
response if `health_scope` is absent or is not `project`, `domain`, or
`pattern`; do not fall back to the default project scope.
Capture `warnings` are non-fatal cleanup diagnostics emitted after the durable
transaction, such as a best-effort snapshot-prune failure. Report them and
continue with the required health check; do not describe the capture as failed.

When a non-skipped capture with changed paths returns `user_summary`, display
it to the user verbatim in the next user-facing message. Do not defer it to
the Final Task Report, paraphrase it, or omit it: this confirms a file write
that has already occurred on the user's system.

With `--check`, as in Quick Start, capture runs this health check itself right
after the write and returns it as `check`: `state: completed` carries the same
`check_type` and `findings` as a separate check, so no further check
call is needed. `state: not_run` means the capture was skipped. `state: failed`
means the write is committed but its check did not complete: report that, do not
retry capture, and run the standalone check below.

Without `--check`, or after a failed inline check, run `check`, repeating
`--changed` for every capture `changed_paths` item and `--new-path` for every
`new_paths` item, and consume its structured JSON:

```bash
python "$SKILL_DIR/scripts/tracebook_runner.py" check --root "$ROOT" --cwd "$CWD" \
  --source-root "$CWD" --today "$(date +%F)" --scope "<health_scope>" \
  --changed "<changed_paths item>" --new-path "<new_paths item>"
```

`check` returns structured `findings` only; its Markdown view is persisted on the
health page. `audit` returns both `findings` and a Markdown `report` describing
the same result, plus `check` for the full check it runs. Neither authorizes
automatic edits to authority pages.

With `--source-root`, the report's `Review Candidates` section compares Current
evidence with the content fingerprints capture records, not file modification
times. It flags evidence files that are missing (`source_missing`, strong),
cited lines whose content changed (`evidence_content_changed`, strong), a cited
line past the file's end (`evidence_line_out_of_range`, strong), or paths
outside the source root (`source_outside_root`, strong). Cited lines that only
moved are `evidence_line_shifted` (advisory, with the new range); a changed file
cited without lines is `source_content_changed` (advisory); evidence with no
fingerprint to compare is `evidence_baseline_missing` (advisory). Advisory
candidates never raise the risk level. Add
`--review-after-days N` (N > 0) to also flag knowledge not updated in N days
(`review_age_exceeded`, advisory). These are review prompts, not proof a fact is
wrong — verify against evidence before changing any status. With `--changed`,
including `capture --check`, `review_candidates` lists only the changed pages'
own candidates and `review_candidate_counts` counts the project's candidates by
reason; the full list is in a check without `--changed`. The health page and
health log list strong candidates one per line and count advisory ones by reason.
`status: pending` entities are a lifecycle state, not a defect: they appear as
one advisory count (`findings.pending_entities`) and never raise the risk level.
A check returning `check_type: Local` (no `--changed` and no Regular or Deep
trigger) persists nothing, so the health page keeps its earlier risk level.

When `check_type: Deep` is returned, do not treat it as a completed Deep check;
it records a Regular check only. Run `$SKILL_DIR/scripts/tracebook_runner.py audit`
with the same `--root`, `--cwd`, `--today`, and `--source-root` values, plus the
same scope supplied to check as `--scope`. Audit also reruns the full check and
the health page keeps both results; its `check.findings.review_candidates` lists
strong candidates only. Its fact, source, root-cause, and status candidates,
drawn from current entities' `## Current` sections and from non-entity pages,
require human review before they become durable conclusions. Do not let either
command modify business code.

## Final Task Report

State business-code changes, external-knowledge changes, health-check result,
new durable knowledge, and unconfirmed assumptions.
