# Changelog

This project follows semantic versioning. Release entries are tagged locally
before the matching Git tag is published.

## [Unreleased]

## [4.1.0] - 2026-11-29

### Upgrade notes

- Run `migrate-evidence-fingerprints --apply` once per project. Until then,
  existing knowledge is reported as `evidence_baseline_missing`.
- Upgrade every client that writes to a shared knowledge root together: 4.0.x
  drops the `evidence_fingerprints` line when it revises an entity.

### Breaking changes

- Evidence staleness is judged by content instead of file modification time.
  `source_mtime_newer` is removed; checks report `evidence_content_changed`
  (strong) and `evidence_line_shifted`, `source_content_changed`,
  `evidence_baseline_missing` (advisory). Checked against Git history, 15% of
  the 1145 items `source_mtime_newer` flagged had unchanged content, and 44% of
  those with line ranges had only moved.
- Changed cited lines are strong and raise the risk level to High. Advisory
  candidates and `status: pending` entities no longer raise it: the
  advisory count line is labelled `[Advisory]` instead of `[Medium]`, and
  pending entities move to the new `findings.pending_entities`.
  `Pending Confirmations`, and its Regular trigger at 10, count only standalone
  `Pending` markers in non-entity pages. On one real root, Medium projects fell
  from 10 to 4.
- Event IDs include evidence fingerprints, so a retry of a request written by
  4.0.x is not skipped: `create` reports that the entity exists and `revise`
  writes a new version.
- Capture rejects file evidence whose suffix is not `:Lx` or `:Lx-Ly`, such as
  `path:247-255` or a full-width colon. Use a line range, or a `command:` or
  `human:` entry for other locators. Revising an entity that still has such an
  entry must rewrite it.
- `check` returns structured `findings` only; the Markdown view stays on the
  health page, and `audit` still returns `report`. With `--changed`,
  `findings.review_candidates` lists only the changed pages' candidates, and the
  new `review_candidate_counts` counts the project's candidates by reason.
- `audit` `findings.missing_source_paths` covers only pages without schema-v2
  frontmatter; missing schema-v2 evidence is `source_missing` in `check`.

### Added

- `migrate-evidence-fingerprints [--apply]` backfills fingerprints for one
  project per call. It rebuilds each cited file as of the entity's `updated`
  date and moves line ranges whose content only moved. It leaves items it
  cannot attribute without a fingerprint and never edits a conclusion. On one
  measured root it corrected 348 line ranges in 148 entities.
- `capture --check` runs the post-write health check in the same call and
  returns it as `check`. A failed check is `check.state: failed`; the write
  still stands.
- Strong review candidate `evidence_line_out_of_range` for evidence citing a
  line past the file's end.
- `omitted_entities` items include `title`.
- `REFERENCE.md` and `REFERENCE.zh-CN.md` hold the runner commands, JSON fields,
  transaction recovery and PowerShell support levels formerly in the READMEs.

### Changed

- Retrieval ranks with BM25F (title / evidence / body weights 3.0 / 2.5 / 1.0,
  `k1=1.2`, `b=0.75`) instead of the 4.0.14 IDF sum, so a term repeated across
  heavy fields no longer outranks a page that matches more distinct terms.
  Admission, filters and budgets are unchanged; `score` values change.
- The opening read is `preflight` plus `context-read-path`; root rules, index,
  status and health pages are read on demand. `adaptive` returns 5 entities by
  default instead of 10 (median response 17.8K to 10.4K characters). Runner
  output is one line of compact JSON.
- Closeout reverse-queries the files a task modified with `--evidence-path` and
  moves cited line ranges that shifted. When a change alters a consumed
  contract, it reads each directly related project once with the pre-change
  identifier.
- The health page and health log list strong candidates one per line and count
  advisory ones by reason (38 measured pages: 275K to 43K characters).
- A Deep-level `check` writes the complete health page and records a Regular
  check. `audit` runs a full check under the same lock, writes the union of both
  results, and reviews only the `## Current` section of current entities.
- Wikilinks are no longer reported inside code, in health pages and logs, or in
  entity History.
- Document that a `Local` check persists nothing.
- Document two ways to restore automatic Skill invocation behind gateways that
  drop Claude Code's mid-conversation system message.

### Performance

- `check` no longer scans generated `health-logs/`, evidence owners are found by
  walking parent directories, and repeated Git and path resolution is removed.
  On the largest measured project, `check --changed` fell from about 8 s to 3 s
  and `capture --check` from about 6.1 s to 4.9 s.

### Fixed

- On Windows, a stored `path:247-255` entry resolved as an NTFS alternate data
  stream, so an existing file was reported as `source_missing`. It is now
  reported as invalid Current file evidence.

### Not Included

- CJK substring collisions under character bigrams, cross-language matches,
  synonym expansion and a persistent index.
- Fingerprints cannot detect evidence that was already wrong when written.
- Impact on consumers of a changed contract is a closeout rule, not a health
  check.

## [4.0.14] - 2026-10-17

### Fixed

- Exclude single ASCII-letter components such as the `x` split from
  `x_customer_record` from ordinary candidate admission when other effective query
  terms remain. A query that is itself one letter keeps its existing behavior,
  and complete identifier admission remains unchanged.

### Changed

- Weight shared retrieval terms by inverse document frequency computed from
  the current request's candidate set. Rare test names, identifiers and
  configuration keys can outrank common words without adding an index, cache,
  service or dependency. The JSON `score` remains an integer relevance value,
  but its numeric value is now corpus-relative and may differ from earlier
  releases.
- Let `context-read-path` return an already registered location without a
  second Git remote probe. Preflight and maintenance paths retain full
  location/remote conflict checks, while a location miss still allows remote
  identity resolution.
- Document the `CLAUDE_CODE_MODEL_CAPABILITIES=-mid_conv_system` client
  workaround for third-party gateways that silently discard Claude Code's
  mid-conversation system message containing the Skill list.

### Tests

- Add a fixed retrieval evaluation suite with 53 synthetic knowledge pages and
  80 cases covering identifiers, Chinese and mixed queries, troubleshooting,
  feature work, deployment, databases, lifecycle, budgets and explicit
  cross-project reads. Known lexical and field-weight boundaries remain
  explicit fixtures; latency is reported rather than used as a gate.

### Scope

- Keep storage schema, CLI options, lifecycle and scope filters, result budgets
  and dependencies unchanged. CamelCase decomposition, synonym expansion,
  stemming and further field-weight tuning remain outside this release.

## [4.0.13] - 2026-10-04

### Fixed

- Admit complete identifier matches even when their ordinary tokens are all
  stopwords. Preserve scoring, filtering and budgets for Current and History
  discovery without changing supported identifier syntax.

### Changed

- Reuse one page read for project health checks and relation candidates, and
  one read per analyzed page for Deep Audit. Keep findings, triggers, risk
  classification and persistence behavior unchanged.
- Align ordinary reading instructions with the existing lock-free context-read
  commands; activation and maintenance commands remain available.
- Direct the Agent to load SKILL.md from Tracebook's path in the skill catalog.

### Scope

- Keep CLI/JSON contracts, storage schema, dependencies, lifecycle filters,
  scoring and budgets unchanged. Complete identifier matches now qualify for
  admission; unsupported identifier syntax is outside this fix.
- Add regression coverage for identifier admission, read reuse, relation
  candidates, scoped locking and relative knowledge roots. Scripted workflows
  do not establish autonomous Skill-loading accuracy or semantic recall.

## [4.0.12] - 2026-09-27

### Changed

- Let the Agent select a registered related project when feature work needs its
  interface contract or debugging reveals a specific evidence gap, without
  requiring the user to name the provider again. Keep identity and permitted
  scope explicit; prefer lock-free, targeted context-read calls.
- Read decisive evidence in full before choosing a provider or closing a gap.
  Local matches may describe only symptoms; a successful provider call does not
  identify the failing service. Share existing follow-up budgets across projects
  and stop when the task has sufficient verified context.
- Clarify that context with a system includes the cwd project and recorded
  members. A registered relation alone does not trigger a system-wide scan.

### Scope

- This is a Skill workflow update. Retrieval algorithms, CLI/JSON contracts,
  storage schema, and dependencies are unchanged. Scripted retrieval workflows
  do not establish autonomous Agent diagnosis accuracy or a performance gain.

## [4.0.11] - 2026-09-27

### Fixed

- Preserve complete identifier signals and discover hyphenated identifiers by
  component. Keep explicit Current evidence-path matches first and prioritize
  exact knowledge IDs and complete identifiers without a general title tier.
- Parse queries once and reuse candidate tokens for admission and scoring.
  Text queries retain related references; exact reads still use knowledge-id.
  Response fields, budgets, project boundaries and adaptive fallback are unchanged.

### Tests

- Add fictional identifier fixtures and source/copied-plugin CLI coverage for
  multi-project isolation, shared scopes, system membership, version history,
  lifecycle filters, snapshot provenance and read-only retrieval.

## [4.0.10] - 2026-09-26

### Fixed

- Resolve the closeout source root through the same Git-aware resolver as capture,
  including calls from subdirectories and external GIT_DIR/GIT_WORK_TREE setups.
  Resolution failures preserve the capture receipt without replaying the write.

### Changed

- Global health overviews retain scope risks, dates and counters, with issue counts
  and links to full reports instead of repeating issue text. The current project's
  complete health report remains required; read-only commands do not rebuild old
  overviews or overwrite installed root rules.
- Project status keeps the newest 80 events in a managed block. Monthly logs and
  authority history remain intact; manual and unmarked legacy text are preserved.
  Malformed blocks reject capture before commit.
- Document portable ripgrep glob selection and update plugin manifests, bilingual
  installation guides and website references to v4.0.10.

### Scope

- Retrieval scoring, response fields and shared-evidence audit behavior remain at
  the v4.0.9 baseline. This maintenance release makes no retrieval-quality or
  across-the-board latency improvement claim.

## [4.0.9] - 2026-09-10

### Added

- A packaged executable closeout example consumes an existing capture receipt,
  validates its paths and scope, invokes check with every changed/new path, and
  runs audit when a Deep check requests it. Capture and health remain separate
  commands; no schema, Runner API, dependency or background service was added.
- Closeout guidance covers the write gate, immediate user summary, Bash/Zsh and
  PowerShell pipelines, JavaScript path literals, partial success, diagnostic
  layers, and final-state knowledge re-evaluation.
- Regression coverage includes malformed receipts, non-fatal capture warnings,
  skipped events, health failures, Deep audit failures, Unicode/quoted paths,
  and documented PowerShell 5.1/7 native pipelines. Existing source and copied
  package lifecycle/retrieval flows now exercise the closeout example.

### Changed

- Write commitment, check completion, audit completion and review findings are
  reported separately. The example never retries capture, repairs authority
  pages, or equates a completed health command with factual correctness.
- Plugin manifests and public installation guidance identify v4.0.9.

### Fixed

- Decode Git repository roots and origin URLs explicitly as UTF-8. On Windows
  using a GBK default locale, a Unicode Git path could previously crash
  preflight/resolve before any knowledge operation. Unicode path and remote
  identity regressions now run alongside the complete copied-package flows.

## [4.0.8] - 2026-09-06

### Added

- Added the bounded `adaptive` retrieval profile. It searches Current first and,
  only after zero eligible Current matches, retries History discovery while still
  returning the selected Current/as-of version without attaching History by
  default. Results expose `adaptive_history_fallback` for verification.
- Retrieval acceptance and copied-package CLI workflows cover adaptive hits,
  misses, exact-ID bypass, Current fast paths, snapshot purity, and all three
  supported project modes: plain directories, Git without a remote, and Git
  repositories with equivalent remotes.

### Changed

- The Skill's normal opening read now uses `--profile adaptive`; explicit
  historical, version, regression, commit, and change-rationale analysis still
  uses the larger `audit` profile.
- The durable-knowledge write gate is evaluated against the task's final state.
  A source, test, configuration, commit, tag, deployment, or release change after
  capture requires the affected knowledge IDs to be read and evaluated again.
- Plugin manifests, tagged installation guidance, public site surfaces, and
  release validation identify v4.0.8. Git remains optional and the schema,
  project identity, snapshot, and external-only storage contracts are unchanged.

## [4.0.7] - 2026-09-05

### Added

- The read-only `audit` retrieval profile discovers eligible knowledge through
  historical terminology, returning the selected current/as-of version with an
  explicit match source and matched version. Plain `--include-history` continues
  to attach history only to already-matched entities.
- Exact `--knowledge-id` lookup with `--full-content` reads complete bodies and
  evidence from the same committed snapshot. Oversized complete items are omitted
  explicitly rather than silently clipped. Read results expose snapshot provenance,
  excerpt truncation, version state, result counts, and bounded omission samples.
- Source and copied-package CLI regressions cover non-Git directories, Git without
  a remote, equivalent HTTPS/SSH remotes, build/capture/check/read, idempotence,
  revisions, historical discovery, as-of, rejected writes, lifecycle replacements,
  domain/pattern scopes, evidence follow-ups, and read-only fingerprints.

### Fixed

- Concurrent first-time initialization validates the knowledge schema under the
  maintenance lock, so an active initializer's unfinished templates are not
  mistaken for a legacy root. Unsupported schemas remain rejected, lock timeouts
  remain explicit, and normal context reads remain lock-free.
- Result-content character limits cover Current and History items, warnings and
  omission samples using compact JSON character lengths. Metadata samples cannot
  grow with the full corpus; counts remain complete and uninspected history is
  reported as unknown rather than absent.

### Changed

- The Skill follows insufficient retrieval with concrete new keys, reads complete
  decisive entities, verifies applicability, and bounds follow-ups and aggregate
  output. English/Chinese initialization rules and public guides align with this
  workflow without rewriting existing external knowledge-root rules.
- Default Current-only reads skip unused History parsing. No persistent index,
  daemon, vector service, process cache, Git-evidence dependency, or business-specific
  conflict heuristic is introduced. Project identity and snapshot contracts remain
  unchanged; historical version state is not entity lifecycle status.
- Plugin manifests and tagged installation/site surfaces identify v4.0.7. An
  already-installed older plugin must still be updated by its host; publishing a
  repository release does not silently replace an installed cache.

## [4.0.6] - 2026-08-21

### Fixed

- A first direct `check` or `audit` now seeds the initial immutable project
  snapshot before returning, so subsequent lock-free context reads never fall
  back to the mutable authority tree during the first capture.
- First-time Local health commands refresh the global aggregate even when no
  scope status or log is persisted, keeping the project registry and global
  health page consistent.

### Changed

- Health preparation resolves project identity once, preserves transaction
  recovery and missing-snapshot repair, and skips the duplicate resolve-side
  aggregate rebuild. Existing-project health commands do not create another
  snapshot version.
- Health command regression coverage and a copied-plugin runtime test verify
  first direct `check`/`audit` registration, snapshot creation, and aggregate
  refresh through the distributable plugin tree.
- CI transport smoke tests derive `--today` from the executing Python runtime
  instead of a release-specific hard-coded date.
- Internal implementation plans remain local-only, and tracked design notes,
  website sources, launch collateral, and demo assets are excluded from formal
  Release ZIP/TAR archives while required product documentation remains.
- Plugin manifests, tagged installation commands, and English, Chinese, and
  machine-readable site surfaces now expose v4.0.6 consistently.

## [4.0.5] - 2026-08-17

### Added

- `preflight` and `resolve` now report root provenance and initialization state,
  and warn when an explicit `--root` overrides a different `TRACEBOOK_ROOT`.
- `check` and `audit` now emit structured `findings` beside their existing
  Markdown reports. Capture returns non-fatal snapshot-prune diagnostics in
  `warnings` without changing an already durable write to a failure.
- Added a real-CLI, non-Git end-to-end workflow covering root construction,
  project/domain/pattern capture and retrieval, idempotency, Pending isolation,
  revision history, superseding, health checks, audits, and failed-write
  immutability.

### Changed

- Repository-local design documents are discovered independently of Git ignore
  and tracking state; their declared status and later decisions determine
  authority.
- `check` and `audit` use a health-specific preparation path that retains crash
  recovery and health layout setup while skipping snapshot seeding and the
  duplicate resolve-side global-health rebuild.
- Health checks now report unsupported lifecycle states, missing authority index
  entries, and index titles that drift from authority frontmatter.
- PowerShell compatibility documentation now separates executed engine
  versions, the stable 7.x syntax/API contract, and forward-looking 8+
  expectations. Windows CI records the exact `pwsh` and Windows PowerShell
  engine versions used by each transport smoke run.
- Plugin manifests, tagged installation commands, and the English, Chinese,
  and machine-readable website surfaces now expose v4.0.5 consistently.

### Fixed

- Context results now set `truncated: true` whenever eligible results were
  omitted by either result-count or character limits.
- Deep Audit excludes generated `health-logs/` from authority-page analysis,
  preventing its own persisted findings from recursively becoming new fact
  candidates.
- Repository-level `*.local.md` overrides are ignored so local Claude
  instruction files do not depend on each developer's global ignore settings.

## [4.0.4] - 2026-08-12

### Added

- Added a versioned, ASCII-only `base64+utf-8` capture envelope with strict
  Base64 validation and SHA-256 integrity verification. The legacy raw UTF-8
  request remains compatible.
- Added first-party envelope helpers for Windows PowerShell 5.1/7 and Python,
  plus CI coverage on Windows, Ubuntu, and macOS with PowerShell, Bash, and Zsh
  transport smoke tests.
- Knowledge health checks now report high-confidence replacement characters,
  common mojibake markers, and runs of three or more ASCII question marks with
  file-and-line evidence.

### Changed

- Capture transport and schema validation now run before project resolution or
  knowledge-root initialization, so malformed or visibly lossy requests have
  no knowledge-side effects. Intentional suspicious text requires the explicit
  `--allow-suspicious-encoding` override and is recorded in the response.
- Release source archives now exclude the GitHub Pages site, launch copy,
  promotional images, demo collateral, and their dedicated tests through
  `export-ignore`. Published GitHub Releases also receive clean ZIP and TAR.GZ
  assets plus SHA-256 checksums, built from the tagged commit.

## [4.0.3] - 2026-08-01

### Changed

- A refused `superseded` capture now says why. A missing successor names the
  directory that was searched — `no \`settlement-window\` in project scope kind
  \`decision\`` — and a self-reference reports `must differ from knowledge_id`
  rather than sharing one message with the missing case. The previous wording,
  "must reference an existing entity in the same collection", did not reveal
  that for project scope the successor has to share the entity's `kind`.
- `SKILL.md` and `references/knowledge-lifecycle-rules.md` define what a
  collection is and record that the supersede constraint differs by scope:
  project entities are stored under `knowledge/<kind>/` and can only be
  superseded within one kind, while domain and pattern entities sit in a flat
  per-scope directory that accepts any kind. The asymmetry follows from the path
  layout rather than from a rule about what may replace what, and both scopes
  now have tests so neither can change silently. Both files also note that a
  successor of a different project kind is usually a different fact, making
  `deprecated` — which needs no replacement pointer — the right operation.
- `SKILL.md` and `references/knowledge-lifecycle-rules.md` state when a revise
  is warranted: a material conclusion, evidence, title, or lifecycle change.
  Evidence repairs remain versioned when a source moves, a health finding is
  resolved, or support changes materially; formatting-only churn does not.
- Both files also state that a direction not yet authorized for implementation
  is never the main entity's current version: it belongs in its own entity with
  `status: pending`, moved to `deprecated` when dropped. Recorded as Current, it
  costs an extra version as soon as it is overturned and leaves a proposal in
  History that never described the system.

### Fixed

- Historical results from an explicit project or system read now retain the
  actual source project's stable ID and name. Positional construction had put
  the boolean historical flag into `source_project.project_id`, returning
  `true` instead of the project ID for prior versions.
- `superseded` capture now accepts only a matching schema-v2 replacement whose
  status is `current`; a `pending` proposal can no longer retire confirmed
  knowledge. Non-Superseded entities reject stray replacement pointers.
- Domain and pattern replacement health validation now follows their flat
  per-scope storage identity, matching capture behavior for cross-kind
  successors instead of reporting a valid replacement as missing.
- Capture validates a Superseded replacement before creating the authority
  collection, so a rejected request leaves no empty directory behind.

## [4.0.2] - 2026-07-30

### Added

- New `references/retrieval-timing-rules.md` states when to retrieve again after
  the opening read: whenever the work yields a new retrieval key — a file path,
  class or function name, `knowledge_id`, table name, error code, or config key
  that was not in hand at the last query. It documents deterministic local
  retrieval, log/stack-trace evidence reverse lookup, and the rule that current
  source evidence outranks a conflicting stored conclusion.

### Fixed

- A project's knowledge index no longer accumulates one entry per title. Entries
  are keyed on the entity's stable storage link — project paths contain kind while
  domain/pattern paths use scope and `knowledge_id` — rather than on the rendered
  `- [title](link)` line, so a revise that changes the
  title updates the existing entry instead of appending a second one. A write to
  an entity also collapses duplicates earlier releases left for that link.
  Observed before this fix: a project with 4 knowledge files listed 9 entries,
  three naming titles its authority pages no longer carried.
- `check` reports an index that links one entity page more than once, under
  `Schema-v2 Entity Integrity`. `_duplicate_pages` skips `index.md` by design, so
  this accumulation was invisible to every health check. The check resolves the
  link and verifies schema-v2 frontmatter, so repeated links to an ordinary
  Markdown page are not misreported as duplicate entities.
- A registered system is now reachable by browsing. `04-systems/index.md` gains a
  generated navigation block listing each system with its id, and a system's own
  page lists its member projects and directed relations, rebuilt from its record
  on every `system-create` / `system-bind-project` / `system-relate`. Both are
  keyed on stable ids, and hand-written content outside the generated block is
  preserved. Previously the directory existed with nothing linking to it. The
  system id stays outside the generated block, so rebuilding a page written
  before the block existed does not leave two copies of it.
- System metadata commands validate every config and navigation target before
  their first authority write, then commit changed files through the existing
  registry-scope recoverable transaction. An invalid system page or total index
  can no longer make a command report failure after silently persisting a member
  or relation. Metadata operations use the fixed `registry -> systems-registry`
  lock order. After acquiring the registry lock, a new metadata command now
  rejects an unfinished transaction in that scope with
  `TRANSACTION_RECOVERY_REQUIRED`; this prevents a later command from changing
  prepared targets and turning a recoverable crash into a blocked transaction.
  Lock-free inspection also deduplicates transaction IDs, rechecks entries that
  disappear during diagnosis, and confirms unknown-scope findings with a second
  snapshot, so concurrent initialization is not misreported as corruption while
  persistent orphaned or invalid state remains blocked.
- Repeating an existing `system-bind-project` or `system-relate` now reconciles
  missing or stale generated navigation instead of returning before maintenance.
  `project-update --name` refreshes every member system page in the same
  registry-scope transaction, so project display-name changes do not leave stale
  system navigation.

### Changed

- Both knowledge-root `AGENTS.md` templates now send the reader to the root
  `index.md` as step 3 of the required read order, and replace the
  project-only "default location" section with one covering all four
  destinations — `01-projects`, `02-domain`, `03-patterns`, and `04-systems`
  (noting that systems are maintained by command, never by hand) — plus
  `99-archive`. `02-domain`, `03-patterns`, and `04-systems` appeared nowhere in
  either template before, even though the root `index.md` links all of them.
  `00-global/agent-workflow.md` joins the rule-file list. The root path is now
  stated on its own line rather than concatenated into a project path, which also
  ends the mixed `D:\root/01-projects/...` separators.
  **Existing knowledge roots are unaffected**: `initialize` never overwrites an
  existing file. Delete `AGENTS.md` and re-run `initialize`, or edit it by hand.
- The Chinese knowledge-root `AGENTS.md` template now matches the English one.
  It carries the same required read order, rule-file list, knowledge destination
  guidance, and task-end report. Both templates name `context-read-path`, state
  that the opening read is not the only retrieval, and clarify that the
  no-complete-logs rule bounds knowledge-root content rather than a log supplied
  for analysis. Repository `AGENTS.md` remains conditional on the file existing.
- The write gate now leads with what passes — a root cause backed by logs **plus**
  source, configuration, or reproduction — instead of burying it under the
  prohibition on log-only conclusions. The instruction not to load complete logs
  now explicitly bounds reads out of the knowledge root, not task input.

## [4.0.1] - 2026-07-28

### Added

- `preflight` reports a registered project's `systems` membership, listing each
  system's id, name, member projects, and recorded relations. Without it a
  caller could not tell whether a task spans a recorded system, which is what
  `context --system-id` requires. The field is omitted when the project belongs
  to no system.
- `check` reports `system_relation_candidate` (advisory) when a project's
  Current evidence resolves into another registered project's working tree and
  no system relation joins them. Attribution uses the deepest registered
  location, so a project nested inside another does not flag for citing its own
  sources. Shared topic words are deliberately not a signal.
- `SKILL.md` and the cross-project reading rules now state when to register a
  system relation — both projects already registered, a stable delivery
  dependency rather than a passing reference, and an unambiguous direction and
  kind — with copyable `system-create` / `system-bind-project` /
  `system-relate` commands. These three commands were previously absent from the
  skill, so relations were only ever created when a user asked for them by name.
  The skill also states that a relation makes a cross-project read possible
  without widening the default project scope, so a task spanning system members
  must pass `context --system-id`.
- `SKILL.md` opens with a Quick Start block holding runnable `preflight`,
  `context-read-path`, and `capture` commands, and shows `check` as a command
  rather than a prose parameter list. Capture is demonstrated only through
  stdin (`--request -`); `--request <path>` is documented as a parenthetical so
  a temporary request file is no longer presented as an equal option. Behavior
  is unchanged — both forms were already supported and still are.
- `SKILL.md` documents the `source_outside_root` review candidate, which the
  engine and its tests already implemented but the skill never mentioned.

### Changed

- `transactions` now also reports transactions that have published an intent but
  have no manifest yet, instead of skipping them. These get the new
  `writer-or-crash` disposition and `staging` state: a read-only diagnosis takes
  no lock, so it cannot distinguish an active writer from a crash before commit —
  only recovery can, under the scope lock. A staging directory with no intent at
  all predates the intent protocol and is still reported `cleanup-ready`; an
  intent that does not match its own transaction id is reported `invalid`,
  matching what recovery does with it. A caller that exhaustively matches on
  `disposition` will see the new value.

### Fixed

- Corrected the documented contract for `--evidence-path`. The 4.0.0 entry below
  and `SKILL.md` said it "returns only knowledge whose `## Current` section lists
  that file", which was inaccurate whenever `--query` was also supplied. The
  released behavior is unchanged: evidence matches are marked
  `evidence_match: true` and ranked first; without `--query` the result set
  contains those matches only; with `--query`, query hits are also returned
  marked `evidence_match: false`, so callers filter on that field for the
  reverse-lookup set alone.

## [4.0.0] - 2026-07-27

The major version is required because this release enforces previously
advisory capture-input boundaries.

### Added

- Evidence reverse query: `context-read-path`/`context-read` accept repeatable
  `--evidence-path` (repo-relative or project-absolute). Returns only knowledge
  whose `## Current` section lists that file as formal evidence
  (`evidence_match: true`), never a prose mention or a History reference.
  Exactly one project at the current snapshot only. `context-read` resolves a
  project-absolute path against the selected project's registered locations.
- Knowledge review candidates: with `--source-root`, `check` reports Current
  knowledge whose evidence files are missing (`source_missing`, strong) or
  changed after the knowledge was last updated (`source_mtime_newer`,
  advisory). `--review-after-days N` adds a `review_age_exceeded` advisory.
  These are review prompts and never change a knowledge status automatically.
  A stored evidence path that resolves outside `--source-root` is reported as
  `source_outside_root` (strong) without probing the external target.
- `capture --request -` reads the JSON request from stdin, so no temporary
  request file has to be created. `--request <path>` remains supported for
  pre-existing files outside governed trees.

### Changed

- Write-gate guidance is now per atomic knowledge item, not per whole task: a
  task's verified facts are each captured even when a separate, unverified
  dependency remains, which is captured as its own `status: pending` item.
  `pending` means a confirmed-but-unresolved item (known risk / awaited
  acceptance), not an evidence-poor guess.
- A capture request that includes the output-only `event_id` field now returns
  a specific hint instead of a bare "unknown fields" error.
- Health check report (`to_markdown`) now renders the `Duplicate Pages`,
  `Log Growth`, and `Review Candidates` sections that were previously computed
  but omitted.
- Retrieval ranking: on a score tie, the more recently updated knowledge now
  sorts first (was oldest-first).
- Risk level: a `source_missing` review candidate raises the scope risk level
  to High; advisory candidates raise it to Medium. Existing projects with
  missing evidence files may move from Low/Medium to High on the next check.
- Snapshot storage is now bounded: after each project capture the store keeps
  at most 10 valid versions including the live snapshot. Pruning atomically
  retires an old directory before deletion; a lock-free reader whose resolved
  root is retired retries from the current pointer instead of returning partial
  or empty context.

### Breaking Changes

- Removed the retired capture request fields `category`, `topic`, and
  `replacement`. They were accepted and then discarded by every code path;
  they are now rejected as unknown fields. A caller still sending any of them
  receives `INVALID_REQUEST` where the request previously succeeded.
- A capture request file resolving inside the knowledge root or the business
  repository is rejected with `INVALID_REQUEST`. Pipe the request through stdin
  with `--request -`, or use a pre-existing file outside both governed trees.

### Fixed

- Transaction recovery no longer deletes an active writer's manifestless
  staging directory. Writers publish a scope-bound internal intent before the
  transaction directory becomes visible; recovery waits for that scope and
  rechecks state before cleanup. Internal intent/manifest reads allow a
  concurrent Windows delete and normalize vanished paths to `FileNotFoundError`.
  First-use lock files are atomically published fully initialized, so competing
  processes no longer write the empty file before acquiring its byte lock. CLI,
  knowledge schemas, lock-free reads, and cross-project parallelism are unchanged.
- Capture gate rejections no longer carry a doubled `INVALID_REQUEST:` prefix.
  The gate's messages are already coded, so the runner passes them through
  instead of prefixing them a second time. A caller matching on the error code
  now sees one prefix.
- Chinese task-sentence retrieval: the tokenizer no longer builds bigrams across
  punctuation and word boundaries, so multi-clause queries recall the right
  entities.
- CRLF-saved authority pages are normalized on read and no longer silently drop
  out of retrieval results.
- Stopword-only queries (e.g. "the a is of to") now return no results instead
  of arbitrary pages.
- `project-status.md` records the numeric knowledge version (`v1`) instead of
  the title text.
- Windows snapshot durability tests no longer fail on 8.3 short-path
  comparisons, restoring verification of the pointer-last-commit and
  crash/recover guarantees.
- Runner responses are written as UTF-8 bytes instead of through the console's
  locale codepage, so CJK titles and queries no longer reach the caller as
  non-UTF-8 JSON on a non-UTF-8 Windows console.
- A snapshot-pruning failure can no longer surface as a capture error: pruning
  runs after the write is durable, and every step is now contained.

## [3.3.2] - 2026-07-24

### Removed

- Legacy aggregate-document capture path: the schema-v2 entity path
  (`knowledge_entity.py`) is now the only write path. The CLI already required
  `operation` and `knowledge_id` since v3.3.0, so the legacy path was
  unreachable through normal usage.

## [3.3.1] - 2026-07-23

### Added

- `preflight` now returns `blocked`/`blocked_reason`/`required_action` so
  that unregistered targets carry a machine-readable next step instead of a
  silent empty result. The `required_action.argv` array lets the agent execute
  `resolve` without guessing the Python executable, runner location, or root
  path.

## [3.3.0] - 2026-07-23

### Added

- Non-blocking identity advisory: `resolve` and `preflight` surface an
  `identity_advisory` when a project has a local-path identity with no Git
  remote, naming the project so its location can be updated if the directory
  moves. It never blocks and never guesses.

### Fixed

- The evidence gate now also covers the schema-v2 durable write path, so a
  `current` capture cannot bypass the source-evidence requirement.
- Context search scoring no longer matches on bare substrings; layered scoring
  plus a meaningful-overlap gate remove spurious low-relevance results.
- Windows reads snapshot pages with shared access and a bounded retry, so a
  concurrent writer no longer causes transient read failures.
- Transaction recovery cleans orphaned staged directories that have no manifest.

## [3.2.0] - 2026-07-23

### Added

- Immutable per-project knowledge snapshots and atomic snapshot pointers for
  lock-free, complete context reads.
- `context-read-path` for reading an already activated target without root
  initialization, project registration, health maintenance, transaction
  recovery, or lock-file writes.

### Changed

- Project captures now commit materialized authority pages, snapshot pages, and
  the snapshot pointer in one recoverable project-scoped transaction. The
  pointer is replaced last, so readers observe the prior or next complete
  snapshot rather than a partial multi-file update.
- `resolve` seeds a snapshot for an existing activated project; the Skill now
  uses `preflight` plus `context-read-path` as its normal read path and reserves
  `resolve` for activation and maintenance.

## [3.1.0] - 2026-07-23

### Added

- Read-only `preflight` and `context-read` flows for new or uncertain target
  projects, so reference architecture can be loaded before the target exists
  or is registered.
- Explicit multi-project systems with stable system IDs, member projects, and
  directed API/event relationships for bounded microservice context reads.
- Explicit cross-project context selection, source-project attribution, and a
  `reference` profile limited to architecture, module, and decision knowledge.

### Fixed

- Context retrieval now returns an empty result when no authority page matches
  the query instead of returning unrelated Current entries by lifecycle score.
- Documented and regression-tested the full project registration, related
  project, empty project, iterative capture, and retrieval flow.

## [3.0.0] - 2026-07-22

### Added

- Immutable `project_id` project identity with location and normalized Git
  remote as explicit resolution signals. New non-Git projects are supported.
- Human-readable project knowledge directories using a display-name slug plus
  short ID suffix, and a generated project-name navigation index.

### Fixed

- Exclude generated project logs from Light Check orphan-page and
  missing-source findings.

### Breaking Changes

- Project registry v1 is replaced by registry v2. Existing registry-v1 roots
  are rejected explicitly and are not migrated, moved, or merged automatically.

## [2.1.0] - 2026-07-22

### Changed

- Removed the optional Codex lifecycle Hook implementation. Tracebook is now a
  pure Skill plugin with no Hook commands, stdin protocol handling, or Hook
  trust-review requirement.
- Strengthened the Skill description to instruct supported hosts to invoke it
  before repository work and evaluate the durable-knowledge write gate after
  task completion.

### Compatibility

- External knowledge-root formats, Runner behavior, and Skill workflow rules
  are unchanged. Automatic Skill selection remains host-dependent; users can
  invoke `$tracebook` explicitly at any time.

## [2.0.3] - 2026-07-22

### Fixed

- Pass the lifecycle event explicitly to the Windows PowerShell Hook and use
  the hook working directory for Git detection. The Hook now drains stdin
  without parsing its JSON, so malformed Windows hook input cannot silently
  suppress its context reminder.

### Compatibility

- The Hook remains non-blocking and non-writing, and retains the existing
  `systemMessage` response format. Users upgrading must re-review and trust
  the changed Windows Hook commands.

## [2.0.2] - 2026-07-22

### Added

- Return a human-readable `user_summary` for every capture that actually
  changes knowledge files, so the host can confirm the write immediately.

### Fixed

- Reject missing, null, and blank schema-v2 `operation` values at the Runner
  boundary before they can reach the retired aggregate capture path.

## [2.0.1] - 2026-07-22

### Fixed

- Accept UTF-8 BOM capture request files, including the default UTF-8 output
  produced by Windows PowerShell 5.1.
- Return structured `UNSUPPORTED_SCHEMA` JSON for legacy knowledge roots rather
  than a Python traceback.
- Document the required marketplace replacement sequence when an existing
  Tracebook marketplace must move to a new tagged release.

## [2.0.0] - 2026-07-22

### Added

- Stable `knowledge_id` authority pages with versioned Current and History
  sections while retaining content-event `event_id` idempotence.
- Explicit `create`, `revise`, and `change-status` capture operations with
  optimistic `expected_version` conflict detection.
- Deterministic `context` retrieval with Current-by-default behavior, CJK-aware
  tokenization, evidence-aware scoring, history, and `as-of` queries.

### Breaking Changes

- Knowledge roots now require schema version 2. Existing pre-v2 roots are
  rejected explicitly and are not migrated, imported, or mixed with v2 pages.

## [1.2.1] - 2026-07-22

### Fixed

- Replaced the Windows lifecycle Hook launcher with a native PowerShell Hook,
  so `UserPromptSubmit` and `Stop` no longer depend on a `python` command in
  the user PATH.
- Added executable Windows Hook tests for a PATH without Python, missing Git,
  malformed input, non-Git directories, unknown events, and plugin paths that
  contain spaces.

### Compatibility

- The lifecycle Hook remains non-blocking and non-writing. POSIX Hook behavior,
  the Skill, Runner, and all external knowledge-root formats remain unchanged.
- Codex users must review and trust the changed Hook commands after upgrading.

## [1.2.0] - 2026-07-21

### Added

- Codex `UserPromptSubmit` and `Stop` lifecycle reminders for Git repository
  work. The Hooks never write knowledge, parse transcripts, or block task
  completion.
- Positive and negative trigger cases plus executable Hook behavior tests.
- A documented automatic-workflow design, compatibility contract, and rollback
  path.

### Changed

- Broadened implicit Skill discovery to cover repository analysis, debugging,
  review, code/configuration changes, tests, builds, deployments, CI/CD, and
  incident diagnosis.
- Separated default minimal context loading from conditional durable capture.
- Made the final write gate deterministic with four capture conditions and
  controlled skip reasons.

### Compatibility

- Existing knowledge roots, language preferences, paths, lifecycle values,
  and runner request/response contracts are unchanged.
- Plugin Hooks require Codex trust and can be disabled; enhanced Skill metadata
  remains the fallback.

## [1.1.1] - 2026-07-20

### Fixed

- Clarified the Codex recovery path when a plugin has been removed but its
  `tracebook` marketplace source is absent from the active Codex profile.
- Documented separate tagged-release and local-clone recovery commands so a
  missing marketplace source is restored before `tracebook@tracebook` is
  installed.

## [1.1.0] - 2026-07-20

### Added

- Manual per-root language selection through optional
  `.tracebook-state/config.json`: English remains the default and `zh` selects
  Chinese templates for future created or repaired knowledge documents.
- A complete Chinese knowledge-root template set, Chinese project bootstrap
  pages, and `knowledge_language` in the resolve payload for Agent workflows.
- Read-only pending-transaction diagnostics and an explicit safe recovery
  command, without automatic discard, quarantine, or overwrite of changed
  knowledge.

### Changed

- Regular health checks now recognize `Pending` only as a structured status,
  avoiding prose-substring false positives.
- The Skill now requires a final write-gate outcome and documents
  content-event idempotence instead of title-based overwrites.

### Compatibility

- Existing knowledge is never translated, rewritten, moved, or deleted by a
  language preference change. Paths, Markdown links, lifecycle values, event
  identifiers, evidence references, and health machine fields remain stable.

## [1.0.0] - 2026-07-19

### Added

- A Codex Skill for durable, traceable engineering knowledge stored outside the
  business repository.
- Markdown knowledge templates for project, domain, pattern, raw-material, and
  archive areas, with indexes, lifecycle metadata, source attribution, status
  summaries, logs, and health rules.
- A local runner that resolves Git project identity, initializes missing
  knowledge structure, captures governed durable knowledge, and performs
  local, Light, Regular, and explicit Deep health checks.
- Markdown as the canonical generated link format, with Wikilink compatibility
  auditing for manual Obsidian use.
- Local-only operation with configurable `TRACEBOOK_ROOT`, plus documented local
  validation for the Skill package, Python compilation, tests, and whitespace.

### Not Included

- Migration, discovery, import, copying, or modification of an existing
  external knowledge root.
- An MCP server, background daemon, cloud sync service, API key, vector
  database, or hook.
- Automatic assertion that business facts are correct; Deep audit findings are
  candidates that require evidence and human review.
- Business-repository changes required to install or operate Tracebook.
