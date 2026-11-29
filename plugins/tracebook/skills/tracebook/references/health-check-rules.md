# Health Check Rules

Run the required Light check after a successful capture. It checks links,
indexes, evidence, source paths, status, and schema-v2 entity integrity:
frontmatter, authority uniqueness, version continuity, event markers,
Current evidence, and valid active replacements. Checks report problems; they
never guess a repair or change business code.

Regular checks remain low-frequency and add duplicate, orphan, drift,
pending, and log-growth review; a Deep-level check runs the same review and
records it as Regular. Deep audit remains an explicit manual command
for evidence sampling and major re-entry work; it is not an automatic
task-completion gate. The
health report is a signal for human review, not proof of business truth.

The risk level rates the knowledge base, not the business. Strong review
candidates and integrity problems make it High; standalone `Pending` markers in
non-entity pages, duplicates, ambiguous wikilinks and log growth make it Medium.
Advisory review candidates and `status: pending` entities are shown as count
lines only: a pending entity is the lifecycle state the rules require for an
unapproved direction or an unresolved risk, not a defect. A `Local` check
persists nothing, so the health page keeps the last persisted risk level.
