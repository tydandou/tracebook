# Tracebook Runner Reference

[README](README.md) covers installation and everyday use. This page is for
integrations, diagnosis, and anyone who needs reproducible runner commands.
Natural-language use through the Skill remains the primary interface; the
Agent-facing rules live in
[`SKILL.md`](plugins/tracebook/skills/tracebook/SKILL.md).

The examples assume the shell is at the business repository root, `SKILL_DIR`
points to the installed Tracebook Skill, and `TRACEBOOK_ROOT` is set as
described in [README](README.md#knowledge-root-and-language).

## Daily Workflow

### What the Skill reads and writes

Before engineering work, the Skill makes two calls, `preflight` and
`context-read-path`, and reads only the relevant documents they return. The root
rules, project index, project status and health pages listed in `read_paths`
are read on demand: the rules before the first capture, the index when there is
no concrete search key, and the health pages when the task concerns knowledge
health.
After the task, it reverse-queries the files the task modified with
`--evidence-path`, compares the matched knowledge with the diff, and then
applies the durable-write gate.

Capture retains its newest 80 events in a marked project-status block; every
event remains in the monthly log. Manual summaries and legacy text outside the
block are preserved, so existing large pages are not automatically compacted.
The global health table retains all scope risks, check dates and counters, with
an `Issues` count and `Details` links instead of repeating issue text. Other scopes'
details are loaded only for explicitly scoped tasks or global health review.
Its legacy top fields are not totals, and it is not a fresh or atomic cross-scope
check. Existing verbose tables change only on an authorized health rebuild;
preflight/context stay read-only and installed root rules are not overwritten.

### Root selection

The `preflight` and `resolve` responses identify whether the selected root came
from `--root`, `TRACEBOOK_ROOT`, or the default. An explicit `--root` that
differs from `TRACEBOOK_ROOT` remains authoritative but returns a warning, so a
second empty knowledge root is visible instead of being silently mistaken for
the intended store.

### Preflight a new or uncertain target

Before creating a new project outside the current repository, run the read-only
preflight. It reports whether a target is already registered and never creates
the root, project metadata, or target directory:

```sh
python "$SKILL_DIR/scripts/tracebook_runner.py" preflight \
  --root "$TRACEBOOK_ROOT" \
  --cwd /workspace/new-service
```

### Resolve

With the default knowledge root, the concise command is:

```text
python "$SKILL_DIR/scripts/tracebook_runner.py" resolve --cwd .
```

To pass the configured root explicitly:

```sh
python "$SKILL_DIR/scripts/tracebook_runner.py" resolve \
  --root "$TRACEBOOK_ROOT" \
  --cwd .
```

`resolve` initializes or repairs only missing template files in the configured
external root. Every project has an immutable `project_id`; the current local
path and optional normalized Git remote resolve to that ID. It returns `root`,
`project`, and the ordered `read_paths`. It does not search for or import a
different existing knowledge root. It is an activation/maintenance command and
may acquire write locks.

### Read an activated project without blocking

For ordinary development work on an already registered project, use the
lock-free snapshot reader. It does not initialize the root, register a project,
repair health, recover transactions, or create lock files:

```sh
python "$SKILL_DIR/scripts/tracebook_runner.py" context-read-path \
  --root "$TRACEBOOK_ROOT" --cwd . --query "order retry behavior"
```

If it returns `PROJECT_ACTIVATION_REQUIRED`, run `resolve` once with write
permission, then retry the read. A project capture builds a complete immutable
knowledge snapshot and atomically switches its pointer only after all snapshot
pages are ready. Readers therefore see the previous or the next complete
snapshot, never a partial write.

### Update a project location or remote

Project metadata lives outside the business repository at
`01-projects/<readable-name>--<id-suffix>/project.json`. Names are the primary
human-facing label and may repeat; the suffix disambiguates folders while the
immutable `project_id` remains the actual identity. `01-projects/index.md`
lists projects by name for browsing and search. Locations and remotes are unique
signals that resolve to a `project_id`. When a project moves, replace its
complete location list (repeat `--location` for multiple clones):

```text
python "$SKILL_DIR/scripts/tracebook_runner.py" project-update \
  --root "$TRACEBOOK_ROOT" \
  --project-id prj-... \
  --location /workspace/project
```

Bind a later remote explicitly. A remote already owned by another project is
rejected; Tracebook never automatically merges knowledge:

```text
python "$SKILL_DIR/scripts/tracebook_runner.py" project-bind-remote \
  --root "$TRACEBOOK_ROOT" \
  --project-id prj-... \
  --remote github.com/acme/project
```

### Inspect or recover pending transactions

`resolve` attempts a safe roll-forward only when every prepared transaction
still matches its recorded hashes. If it refuses recovery, inspect the external
root before taking any manual action:

```sh
python "$SKILL_DIR/scripts/tracebook_runner.py" transactions \
  --root "$TRACEBOOK_ROOT"
```

`transactions` is read-only: it does not need `--cwd`, acquire a lock, create
templates, or change knowledge files. Its JSON reports each transaction as
`recoverable`, `blocked`, `cleanup-ready`, `writer-or-crash`, or `invalid`, with
structured issue codes such as `TARGET_CHANGED`.

`writer-or-crash` means the transaction published an intent but has no manifest
yet: either a writer is still staging files, or a process died before the commit
point. A read-only diagnosis takes no lock and so cannot tell them apart — only
`recover-transactions` can, under the scope lock. Do not delete such a directory
by hand; let recovery handle it.

Use the explicit maintenance command only to roll forward transactions already
judged safe; it never discards, quarantines, or overwrites a changed target:

```sh
python "$SKILL_DIR/scripts/tracebook_runner.py" recover-transactions \
  --root "$TRACEBOOK_ROOT"
```

Project and system metadata writers reject a pending transaction in their
shared `registry` scope with `TRANSACTION_RECOVERY_REQUIRED`. Run the read-only
diagnostic and explicit recovery above before retrying; a later write is never
allowed to overwrite prepared targets and make the earlier transaction
unrecoverable.

### Capture

Send capture requests through the versioned ASCII-safe envelope. It preserves
the exact UTF-8 bytes and verifies them with SHA-256 before parsing, so the same
request works through Windows PowerShell 5.1/7.x, Bash, and Zsh without depending
on the active console code page. Example request body:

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
  "status": "current"
}
```

On Linux and macOS (Bash or Zsh), wrap a UTF-8 request and pipe the ASCII-only
envelope to the Runner:

```bash
{
  python "$SKILL_DIR/scripts/tracebook_request_envelope.py" --request - <<'JSON'
{
  "operation": "create",
  "knowledge_id": "order-retry-eligibility",
  "scope": "project",
  "kind": "business-rule",
  "title": "Order retry eligibility",
  "body": "Only orders in the retryable state may re-enter fulfillment.",
  "evidence": ["src/order.py:L20-L38"]
}
JSON
} | python "$SKILL_DIR/scripts/tracebook_runner.py" capture \
  --root "$TRACEBOOK_ROOT" --cwd . --request -
```

On Windows PowerShell 5.1 or PowerShell 7.x:

```powershell
$request = @'
{"operation":"create","knowledge_id":"order-retry-eligibility","scope":"project","kind":"business-rule","title":"Order retry eligibility","body":"Only orders in the retryable state may re-enter fulfillment.","evidence":["src/order.py:L20-L38"]}
'@
& "$SKILL_DIR/scripts/New-TracebookRequestEnvelope.ps1" -Json $request |
  python "$SKILL_DIR/scripts/tracebook_runner.py" capture `
    --root "$env:TRACEBOOK_ROOT" --cwd . --request -
```

The Runner still accepts legacy raw UTF-8 JSON for compatibility. Do not pipe
raw non-ASCII JSON from Windows PowerShell 5.1: its default native-command
pipeline encoding is ASCII and irreversibly replaces those characters before
Python receives them. Suspicious replacement markers or runs of ASCII `?` are
rejected before any knowledge write; `--allow-suspicious-encoding` is reserved
for text where those characters are intentional.

`--request <path>` remains available for a pre-existing file outside both the
knowledge root and business repository. Files inside either governed tree are
rejected; do not create a temporary request there.

`current` knowledge requires an evidence list. A durable, explicitly unresolved
item may use `pending` with an empty evidence list; `pending` must not be
presented as a confirmed fact. The source format
`src/order.py:L20-L38` identifies the business-repository evidence without
copying source into the knowledge root.

Create is idempotent for the same entity event. To change an entity, first use
`context` to obtain its `knowledge_id` and current version, then send `revise`
or `change-status` with `expected_version`. The Runner preserves the former
Current section in History. A version mismatch is an explicit conflict; it is
never silently merged. For a replaced conclusion, use `superseded` with an
existing `replacement_knowledge_id`.

### Context

Run a bounded, deterministic search before detailed repository work:

```sh
python "$SKILL_DIR/scripts/tracebook_runner.py" context \
  --root "$TRACEBOOK_ROOT" \
  --cwd . \
  --profile adaptive \
  --query "order retry duplicate charge" \
  --max-results 10 \
  --max-chars 20000
```

Literal retrieval preserves complete identifiers such as `load_user_profile` and
`src/load-user.py`, and can discover hyphenated identifiers by a component such
as `load`. Explicit Current evidence-path matches rank first, followed by exact
knowledge IDs and complete identifier matches; other results use BM25F lexical
ranking, which weights the title, evidence and body separately, caps the credit
for a repeated term, and favors entries matching more distinct query terms.
Scores are comparable only within one read's candidates, not across knowledge
roots or releases. A whole `--query refund-policy` does not expand to unrelated
`policy` entries or hide other entries that reference `refund-policy`. Use
`--knowledge-id` for an exact read. These signals do not establish business
applicability; inspect the full conclusion and its evidence before adopting it.

The `adaptive` profile searches Current first and retries History discovery only
after zero eligible Current matches. It still returns the selected current/as-of
version, does not attach History by default, returns at most 5 entities within
20,000 characters unless `--max-results` says otherwise, and reports
`adaptive_history_fallback`. Omitting `--profile` selects the
Current-only `default` profile. Add
`--include-history` for prior versions, or `--as-of YYYY-MM-DD` to reconstruct
what was current on a date. The JSON includes stable IDs, score, evidence,
status, version state, update date, and a deterministic excerpt; it is not a vector
database or a claim that the returned result is business truth. For history,
version, change, regression, Git-commit, code-evolution, or change-rationale
questions, use the bounded audit preset. A current-worktree status or diff check
does not require History unless requested:

```sh
python "$SKILL_DIR/scripts/tracebook_runner.py" context-read-path \
  --root "$TRACEBOOK_ROOT" --cwd . \
  --profile audit --query "why retry behavior changed"
```

`--profile audit` discovers eligible entities through Current or History and
defaults to 30 selected entities / 50,000 result-content characters. A historical
match returns the selected current version, identified by `match_source` and
`matched_version`; it does not override status, kind, project, or as-of filters.
`--include-history` alone retains its attachment-only discovery behavior.

For a decisive entity, read its complete body and evidence from the same snapshot:

```sh
python "$SKILL_DIR/scripts/tracebook_runner.py" context-read-path \
  --root "$TRACEBOOK_ROOT" --cwd . --knowledge-id order-retry-eligibility \
  --full-content --include-history
```

`--full-content` requires `--knowledge-id`; use `--kind` when IDs exist in multiple
project collections. Complete items that do not fit are omitted, never silently
clipped. Without it, `excerpt` is a 500-character prefix; `excerpt_truncated` is
independent of result-set `truncated`. History can still be truncated, so this is
not an unconditional complete-version-chain guarantee.
Domain/pattern and explicit legacy fallback read the body and metadata from one
authority-page read; `read_snapshots` covers projects, not a cross-scope snapshot.

Explicit limits override presets. `max-results` limits entities in current_context;
`returned_count` also counts attached versions. `max-chars` budgets compact JSON
array contents (including separators) for current_context, historical_context,
warnings, omitted_entities and history_omitted_entities. Fixed envelope/brackets,
request echoes and selected-project provenance are excluded, so it is not a whole
pretty-printed JSON size limit. `budget_chars_used` reports usage. Omission samples
contain at most 10 entities, each with `knowledge_id`, `title` and `path`, and share
that budget; counts remain complete. `history_available: null` means history was not inspected.

For zero, truncated or insufficient results, follow up with concrete source paths,
IDs or recorded terminology. Adaptive recovers a history-only term after a zero
Current match; audit remains the explicit profile for historical analysis.
Compare `read_snapshots` and versions when combining reads, and verify applicability
against source before adopting a conclusion. The Skill bounds follow-ups and
discloses remaining gaps. The read-only audit profile is distinct from the `audit`
command, which persists a Deep health report.

### Read related microservices deliberately

The active project remains the default boundary. To read a service explicitly
named by the user, discover its stable ID first, then include only that ID:

```sh
python "$SKILL_DIR/scripts/tracebook_runner.py" project-search \
  --root "$TRACEBOOK_ROOT" --query order-service

python "$SKILL_DIR/scripts/tracebook_runner.py" context-read \
  --root "$TRACEBOOK_ROOT" \
  --project-id prj-... --query "OrderPaid event contract"
```

Register a system when a bounded set of microservices shares contracts or
directed relationships. A project may belong to multiple systems:

```sh
python "$SKILL_DIR/scripts/tracebook_runner.py" system-create --root "$TRACEBOOK_ROOT" --name "Commerce"
python "$SKILL_DIR/scripts/tracebook_runner.py" system-bind-project --root "$TRACEBOOK_ROOT" --system-id sys-... --project-id prj-...
python "$SKILL_DIR/scripts/tracebook_runner.py" system-relate --root "$TRACEBOOK_ROOT" --system-id sys-... --source-project-id prj-... --target-project-id prj-... --kind event
python "$SKILL_DIR/scripts/tracebook_runner.py" context --root "$TRACEBOOK_ROOT" --cwd . --system-id sys-... --query "OrderPaid event contract"
```

The system query includes the cwd project and recorded system members, and can
perform maintenance. Prefer `context-read` with selected project IDs for ordinary
lock-free reads.

For a new project that explicitly borrows another project's architecture, pass
that source project to the read-only command and use `--profile reference`.
It does not require `--cwd`, so it cannot initialize or register the new
target before development starts:

```sh
python "$SKILL_DIR/scripts/tracebook_runner.py" context-read \
  --root "$TRACEBOOK_ROOT" --project-id prj-... \
  --profile reference --query "image generation architecture"
```

The profile returns only architecture, module, and decision entries. Every
cross-project result identifies its source; Tracebook never scans every
registered project by default.

For feature work or debugging, the Agent can also select a registered provider
identified by task evidence when its interface contract or execution behavior
is needed, even if the user did not name that project. It confirms identity and
permitted scope, uses targeted `context-read` calls, and reads decisive entries
in full. A local hit is not proof of complete context. Related-project reads
share the existing follow-up budget and stop when the task has enough verified
evidence; the retrieval engine itself does not infer dependencies or widen scope.

### Check the captured scope

Integrations must preserve this exact data dependency:

```text
capture.changed_paths -> repeated check --changed
capture.new_paths     -> repeated check --new-path
capture.health_scope  -> check --scope
check_type Deep       -> audit --scope with the same health_scope
```

For example, assemble the check command by repeating flags for every returned
path:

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

A direct `check` or `audit` that is not following a capture defaults to
`project` when `--scope` is omitted. After a capture, however, a missing or
invalid `health_scope` is an error: stop and report the incomplete response;
never fall back to `project`.

A check without `--changed` and without a Regular or Deep trigger returns
`check_type: Local`. It returns findings but persists nothing, so the health
page and its risk level stay as the last Light, Regular, or Deep check left
them. `status: pending` entities are listed in `findings.pending_entities` and
shown on the health page as one advisory count. They are a lifecycle state, not
a defect: they do not raise the risk level and are not counted in
`Pending Confirmations`, which counts only standalone `Pending` markers in
non-entity pages.

### Run a requested Deep audit

`check_type: Deep` means a Deep audit is required; it does not mean the audit
has already run. Reuse the same capture `health_scope`:

```sh
python "$SKILL_DIR/scripts/tracebook_runner.py" audit \
  --root "$TRACEBOOK_ROOT" \
  --cwd . \
  --source-root . \
  --scope "$HEALTH_SCOPE"
```

Audit runs a full Deep-level check under the same lock and writes the union of
both to the health page, so it never replaces findings the check already found.
A Deep-level `check` on its own completes a Regular check: it updates
`Last Regular Check`, not `Last Deep Check`, so later checks keep returning Deep
until audit runs. Audit reviews only the `## Current` section of current
schema-v2 entities and skips History and deprecated, superseded or pending
entities. Missing schema-v2 evidence is reported once, as `source_missing` in
`check`; `findings.missing_source_paths` covers pages without schema-v2
frontmatter.

The audit report contains candidates. A person must compare them with their
evidence before any finding becomes a durable conclusion.

### Evidence fingerprints

Capture records a content fingerprint for each Current file evidence item in
the entity's `evidence_fingerprints` frontmatter line: the cited lines for
`path:Lx-Ly`, the whole file for a bare path. Line endings and trailing spaces
are ignored. Checks compare content, so a `git checkout` or `pull` that only
refreshes modification times reports nothing. Cited lines that moved are
reported with their new range (`evidence_line_shifted`, advisory); cited lines
that changed are `evidence_content_changed` (strong). Resubmitting an unchanged
conclusion after the code changed is a new event that records fresh
fingerprints.

### Closeout sequence

For a complete post-capture sequence, use the packaged
[closeout workflow](plugins/tracebook/skills/tracebook/references/closeout-workflow.md)
and [executable example](plugins/tracebook/skills/tracebook/examples/verify_capture.py).
It forwards capture paths and scope to check, conditionally runs Deep audit, and
preserves write/warning/check/audit outcomes separately. It never retries capture
or treats review findings as proof. Automatic host invocation remains
host-dependent; deterministic CLI tests do not measure invocation reliability.

## Structured JSON fields

| Command | Emitted fields | Meaning |
| --- | --- | --- |
| `resolve` | `root`, `root_source`, `root_existed`, `root_created`, `root_initialized_before`, `root_initialized`, `project`, `read_paths` | Configured root provenance and initialization result, project record resolved by `project_id`, and focused context paths |
| `preflight` | `root_source`, `root_existed`, `root_initialized`, `target`, `registered`, `project`, `read_paths` | Read-only root and target inspection; does not initialize or register |
| `project-search` | `projects` | Deterministic registered-project candidates |
| `context-read` | `current_context`, `historical_context`, `warnings`, `truncated`, result/truncation metadata | Read selected registered projects without activating a target |
| `context-read-path` | `current_context`, `historical_context`, `warnings`, `truncated`, result/truncation metadata | Lock-free read of an already activated target's committed project snapshot |
| `project-update` | `project` | Explicitly update a project name or complete location list |
| `project-bind-remote` | `project` | Bind a normalized remote to an existing project |
| `system-create` | `system` | Create an explicit multi-project system |
| `system-bind-project` | `system` | Add a registered project to a system |
| `system-relate` | `system` | Add a directed relationship between two system members |
| `transactions` | `root`, `transactions` | Read-only transaction diagnostics and per-transaction disposition |
| `recover-transactions` | `recovered_paths` | Explicit safe roll-forward results; never a discard or quarantine action |
| `context` | `current_context`, `historical_context`, `warnings`, `truncated`, result/truncation metadata | Bounded deterministic authority-page retrieval |
| `capture` | `changed_paths`, `new_paths`, `skipped`, `health_scope`, `event_id`, `warnings`, `check` (with `--check`) | Versioned entity transaction result, non-fatal cleanup diagnostics, scope required by the following check, and the inline check result |
| `check` | `check_type`, `changed_paths`, `findings`, `review_candidate_counts` | Required health level, persisted health paths, structured findings, and the project's review candidates counted by reason; with `--changed`, `findings.review_candidates` lists only the changed pages' candidates |
| `audit` | `changed_paths`, `report`, `findings`, `check` | Persisted Deep-health paths, human-readable and structured audit findings, and the full check run with it; `check.findings.review_candidates` lists strong candidates only and `check.review_candidate_counts` counts every candidate by reason |

`event_id` identifies the idempotent capture event when one is available.
`skipped: true` means the capture made no new knowledge write. Consumers should
use fields only from the command that emitted them. Capture `warnings` do not
roll back an already durable write; for example, a failed best-effort
`snapshot-prune` is reported there. `findings` is the stable JSON view for automation;
`audit` also returns the Markdown `report` as the human view.

## PowerShell transport compatibility

Compatibility is stated by evidence level:

- Windows PowerShell 5.1 is release-tested through a real native-command
  pipeline; v4.0.6 local validation used 5.1.26100.9168.
- PowerShell 7.x is covered by the Windows CI `pwsh` smoke job, which prints the
  exact hosted-runner version. v4.0.6 local validation also used 7.6.5. The
  helper uses only long-stable PowerShell syntax plus .NET UTF-8, Base64, and
  SHA-256 APIs, so 7.4, 7.5, and 7.6 are within its compatibility contract;
  this is not a claim that every patch release runs in every CI build.
- PowerShell 8 and later cannot be claimed as tested before release. Because
  the native pipeline receives ASCII only and the helper has no 7.x-specific
  dependency, forward compatibility is expected, but an upgrade must rerun the
  PowerShell transport smoke test before that engine is marked verified.
