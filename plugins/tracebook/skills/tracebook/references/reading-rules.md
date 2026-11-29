# Reading Rules

For repository work, the opening read is `preflight` followed by
`context-read-path --profile adaptive --query <task text>` for the registered
current project. Use `context-read` for explicitly selected project IDs. Both are
read-only; use `resolve` only for required activation or maintenance. Read only
the returned authority pages that are relevant to the work.

The `read_paths` returned by `preflight` are read on demand: root rules before the
first capture or when a rule is in question; the project index when there is no
concrete search key; project status for recent changes or ongoing work; the
project's full `health-status.md` (including manual notes) and the global health
overview when the task concerns knowledge health or a reported finding. The
overview preserves scope risks, check dates, counters and issue counts with
`Details` links; follow other scopes only for explicitly scoped or global review.
Legacy top fields are not totals, and an overview is not a new check. Preflight
and context reads do not rebuild old verbose overviews.

Retrieval returns Current results by default, ordered deterministically by
stable ID, title, evidence/source-path, and body matches. Use
`--include-history` to attach history to already matched entities; use the explicit
`--profile audit` for history-based discovery, and `--as-of YYYY-MM-DD` to
reconstruct a prior state. Do not load logs, archives, raw files, or every
knowledge page by default. If structured context fails, say so and fall back
to index navigation; do not claim a search was completed.

The current project is the default search boundary. Select another project or
system only through the explicit cross-project reading rules.

Read the complete body and evidence of decisive entities with `--knowledge-id
<id> --full-content` (add `--kind` when needed). The body comes from the same read
snapshot as its version and evidence, not a separately read mutable authority.
For domain/pattern or an explicit legacy fallback, full-content uses the same
single authority-page read as its metadata; no project-snapshot guarantee is
added to those scopes. read_snapshots describes selected projects only.
If the complete item cannot fit, it is omitted with a truncation signal; increase
the budget deliberately or disclose the gap. Without full-content, excerpt is
only a deterministic 500-character prefix; excerpt_truncated is independent of
result-set truncated. Historical version state is not entity lifecycle status.

max-results limits entities in current_context, including as-of selected entities;
returned_count also includes attached historical versions. max-chars covers the
compact JSON contents of current_context, historical_context, warnings,
omitted_entities and history_omitted_entities, including item separators but not
array brackets, fixed envelope, request echoes or selected-project provenance.
budget_chars_used reports that sum. Omission samples have at most 10 entities,
each with knowledge_id, title and path; counts remain complete. history_available is null when history_inspected is false.
