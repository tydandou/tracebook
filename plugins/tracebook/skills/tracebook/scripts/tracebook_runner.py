"""Deterministic internal operations used by the Tracebook Skill."""

from __future__ import annotations

import argparse
from collections import Counter
from dataclasses import dataclass, fields
from datetime import date
import json
import os
from pathlib import Path
import sys

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from scripts.capture import (
        CaptureRequest,
        CaptureResult,
        capture_knowledge,
    )
    from scripts.check_knowledge import (
        CheckReport,
        DeepAuditReport,
        ReviewCandidate,
        _check_pages,
        _load_page_contents,
        _trigger,
        run_check,
        run_deep_audit,
    )
    from scripts.context_search import context as build_context
    from scripts.errors import TracebookError, error_payload
    from scripts.evidence_migration import migrate_project
    from scripts.health_state import (
        finish_health_persistence,
        load_scope_state,
        persist_audit_under_lock,
        persist_check_under_lock,
        scope_lock_name,
        system_relation_candidates,
        ensure_health_layout,
        rebuild_global_health,
    )
    from scripts.knowledge_parse import is_absolute_evidence_path, parse_query_evidence
    from scripts.knowledge_root import language_for_root, repair_knowledge_root, validate_external_root
    from scripts.locking import file_lock
    from scripts.project_registry import (
        ProjectRecord,
        bind_remote,
        ensure_project_registration,
        find_projects,
        identity_advisory,
        load_projects,
        origin_remote_warning,
        project_lock_name,
        registered_project,
        repository_root,
        update_project,
    )
    from scripts.request_transport import DecodedRequest, decode_request
    from scripts.snapshots import ensure_project_snapshot, has_snapshot, project_knowledge_root
    from scripts.system_registry import add_relation, bind_project as bind_system_project, create_system, get_system, load_systems
    from scripts.transaction import TransactionDiagnostic, inspect_transactions, recover_transactions
else:
    from .capture import (
        CaptureRequest,
        CaptureResult,
        capture_knowledge,
    )
    from .check_knowledge import (
        CheckReport,
        DeepAuditReport,
        ReviewCandidate,
        _check_pages,
        _load_page_contents,
        _trigger,
        run_check,
        run_deep_audit,
    )
    from .context_search import context as build_context
    from .errors import TracebookError, error_payload
    from .evidence_migration import migrate_project
    from .health_state import (
        finish_health_persistence,
        load_scope_state,
        persist_audit_under_lock,
        persist_check_under_lock,
        scope_lock_name,
        system_relation_candidates,
        ensure_health_layout,
        rebuild_global_health,
    )
    from .knowledge_parse import is_absolute_evidence_path, parse_query_evidence
    from .knowledge_root import language_for_root, repair_knowledge_root, validate_external_root
    from .locking import file_lock
    from .project_registry import (
        ProjectRecord,
        bind_remote,
        ensure_project_registration,
        find_projects,
        identity_advisory,
        load_projects,
        origin_remote_warning,
        project_lock_name,
        registered_project,
        repository_root,
        update_project,
    )
    from .request_transport import DecodedRequest, decode_request
    from .snapshots import ensure_project_snapshot, has_snapshot, project_knowledge_root
    from .system_registry import add_relation, bind_project as bind_system_project, create_system, get_system, load_systems
    from .transaction import TransactionDiagnostic, inspect_transactions, recover_transactions


RETRIEVAL_PROFILES = {"default", "adaptive", "reference", "audit"}


def _retrieval_options(
    profile: str,
    include_history: bool,
    max_results: int | None,
    max_chars: int | None,
) -> tuple[bool, int, int]:
    """Resolve bounded retrieval presets without changing default behavior.

    `audit` expands version visibility and the default result budget, but never
    widens the selected project or system boundary.

    `adaptive` 是每个任务的开场读取，默认只返回 5 个实体：回放 109 个真实开场查询时
    99 个触及 10 个上限，而被 Agent 引用的条目约 99% 排在前 5；截断时
    `omitted_entities` 仍给出其余条目的 ID 与标题，供按标题判断后按 ID 补读。显式
    `--max-results` 照常覆盖。
    """
    if profile not in RETRIEVAL_PROFILES:
        raise ValueError("INVALID_REQUEST: profile is unsupported")
    if profile == "audit":
        include_history = True
        max_results = 30 if max_results is None else max_results
        max_chars = 50000 if max_chars is None else max_chars
    elif profile == "adaptive":
        max_results = 5 if max_results is None else max_results
        max_chars = 20000 if max_chars is None else max_chars
    else:
        max_results = 10 if max_results is None else max_results
        max_chars = 20000 if max_chars is None else max_chars
    if max_results < 1 or max_chars < 1:
        raise ValueError("INVALID_REQUEST: result limits must be positive")
    return include_history, max_results, max_chars


def _build_profile_context(
    root: Path,
    project: Path,
    project_id: str,
    name: str,
    slug: str,
    query: str,
    *,
    profile: str,
    **options: object,
) -> dict[str, object]:
    """Build one bounded result, with History as an adaptive zero-hit fallback.

    Adaptive reads keep the default Current-only cost when Current matches.  A
    natural-language query with no eligible Current match is retried with
    History discovery, while the selected Current/as-of version remains the
    returned result.  Exact ID and evidence-only reads already have deterministic
    lookup keys and therefore never need this fallback.
    """
    initial = dict(options)
    initial["discover_history"] = profile == "audit"
    payload = build_context(
        root, project, project_id, name, slug, query, **initial
    )
    fallback = (
        profile == "adaptive"
        and bool(query.strip())
        and options.get("knowledge_id") is None
        and payload["matched_count"] == 0
    )
    if fallback:
        retry = dict(options)
        retry["discover_history"] = True
        payload = build_context(
            root, project, project_id, name, slug, query, **retry
        )
    payload["adaptive_history_fallback"] = fallback
    return payload


def default_root() -> Path:
    configured = os.environ.get("TRACEBOOK_ROOT", "~/.tracebook").strip()
    return Path(configured or "~/.tracebook").expanduser()


def _select_root(explicit: str | None) -> tuple[Path, str, str | None]:
    configured = os.environ.get("TRACEBOOK_ROOT", "").strip()
    if explicit:
        selected = Path(explicit).expanduser()
        warning = None
        if configured:
            configured_path = Path(configured).expanduser()
            if configured_path.resolve() != selected.resolve():
                warning = (
                    f"Explicit --root {selected.resolve()} overrides "
                    f"TRACEBOOK_ROOT {configured_path.resolve()}"
                )
        return selected, "argument", warning
    if configured:
        return Path(configured).expanduser(), "environment", None
    return Path("~/.tracebook").expanduser(), "default", None


def _root_metadata(
    root: Path,
    source: str,
    existed_before: bool,
    initialized_before: bool,
    warning: str | None,
    *,
    after_maintenance: bool,
) -> dict[str, object]:
    resolved = root.expanduser().resolve()
    metadata: dict[str, object] = {
        "root_source": source,
        "root_existed": existed_before,
        "root_initialized": (
            resolved / ".tracebook-state" / "schema.json"
        ).is_file(),
    }
    if after_maintenance:
        metadata["root_created"] = not existed_before and resolved.exists()
        metadata["root_initialized_before"] = initialized_before
    if warning is not None:
        metadata["root_warning"] = warning
    return metadata


@dataclass(frozen=True)
class InitializeResult:
    root: Path
    created_paths: tuple[Path, ...]


@dataclass(frozen=True)
class ResolvedContext:
    """一次命令解析出的知识根与项目。

    ``repository`` 是 ``--cwd`` 所在的业务仓库根（Git 顶层或本地目录），capture 用它
    记录证据指纹，``capture --check`` 用它作默认源码根，避免同一次调用再跑一次 git。
    """

    root: Path
    record: ProjectRecord
    knowledge_language: str
    read_paths: tuple[Path, ...]
    remote_warning: str | None = None
    identity_advisory: str | None = None
    refresh_global_health: bool = False
    repository: Path | None = None


def initialize(root: Path, template: Path | None = None) -> InitializeResult:
    """Repair missing template files while preserving existing knowledge."""
    created = repair_knowledge_root(root, template)
    return InitializeResult(
        root=root.expanduser().resolve(),
        created_paths=created,
    )


def resolve(root: Path, cwd: Path) -> ResolvedContext:
    """Initialize a root, register a repository, and return default context."""
    repository = repository_root(cwd)
    resolved_root, repository = validate_external_root(root, repository)
    recover_transactions(resolved_root)
    initialized = initialize(resolved_root)
    # origin 只查一次：同一个值既用于告警，也用于登记，不再各跑一次 git config。
    remote_warning, origin_url = origin_remote_warning(repository)
    record, _ = ensure_project_registration(
        initialized.root,
        repository,
        resolved_repo=True,
        origin_url=origin_url or "",
    )
    ensure_health_layout(initialized.root)
    with file_lock(
        initialized.root,
        project_lock_name(record),
        operation="resolve",
    ):
        ensure_health_layout(initialized.root, record)
    ensure_project_snapshot(initialized.root, record)
    rebuild_global_health(initialized.root)
    return _health_context(initialized.root, record, remote_warning, repository=repository)


def ensure_for_health(root: Path, cwd: Path) -> ResolvedContext:
    """Prepare the minimal maintenance state check/audit need, without the
    resolve-side global-health rebuild. A first-time project registration is
    marked so the caller can refresh that aggregate; otherwise the health
    command's own persistence path owns the rebuild.

    check/audit only consume ``root`` and ``record``. They scan the live tree,
    not the snapshot, so an existing snapshot is not rebuilt. A missing initial
    snapshot is still seeded to preserve the lock-free reader contract. Health
    commands rebuild the global aggregate themselves in
    ``finish_health_persistence``, so the resolve-side rebuild is redundant for
    existing projects.
    ``recover_transactions`` is retained: a
    scoped health commit does not call ``require_clean_transaction_scope``, so
    recovery here is what rolls a crashed capture's pending transaction forward
    before check scans the tree and reports on it. ``ensure_health_layout`` is
    retained because a health write needs its layout to exist.
    """
    repository = repository_root(cwd)
    resolved_root, repository = validate_external_root(root, repository)
    recover_transactions(resolved_root)
    initialized = initialize(resolved_root)
    remote_warning, origin_url = origin_remote_warning(repository)
    record, created = ensure_project_registration(
        initialized.root,
        repository,
        resolved_repo=True,
        origin_url=origin_url or "",
    )
    ensure_health_layout(initialized.root)
    with file_lock(
        initialized.root,
        project_lock_name(record),
        operation="ensure-for-health",
    ):
        ensure_health_layout(initialized.root, record)
    if not has_snapshot(initialized.root, record):
        ensure_project_snapshot(initialized.root, record)
    return _health_context(
        initialized.root,
        record,
        remote_warning,
        refresh_global_health=created,
        repository=repository,
    )


def _health_context(
    root: Path,
    record: ProjectRecord,
    remote_warning: str | None,
    *,
    refresh_global_health: bool = False,
    repository: Path | None = None,
) -> ResolvedContext:
    project = root / record.relative_path
    return ResolvedContext(
        root=root,
        record=record,
        knowledge_language=language_for_root(root),
        read_paths=(
            root / "AGENTS.md",
            root / "00-global" / "health" / "health-status.md",
            project / "index.md",
            project / "project-status.md",
            project / "health-status.md",
        ),
        remote_warning=remote_warning,
        identity_advisory=identity_advisory(record),
        refresh_global_health=refresh_global_health,
        repository=repository,
    )


def preflight(root: Path, cwd: Path) -> dict[str, object]:
    """Inspect a target without initializing, registering, or modifying knowledge."""
    target = repository_root(cwd)
    resolved_root, target = validate_external_root(root, target)
    record = registered_project(resolved_root, target, resolved_repo=True)
    read_paths = [
        resolved_root / "AGENTS.md",
        resolved_root / "00-global" / "health" / "health-status.md",
    ]
    if record is not None:
        project = resolved_root / record.relative_path
        read_paths.extend(
            (project / "index.md", project / "project-status.md", project / "health-status.md")
        )
    payload: dict[str, object] = {
        "root": str(resolved_root),
        "target": str(target),
        "target_exists": target.exists(),
        "registered": record is not None,
        "blocked": record is None,
        "project": _project_payload(record) if record is not None else None,
        "read_paths": [str(path) for path in read_paths if path.is_file()],
    }
    if record is None:
        payload["blocked_reason"] = "resolve_required"
        payload["required_action"] = {
            "name": "resolve",
            "argv": [
                sys.executable,
                str(Path(__file__).resolve()),
                "resolve",
                "--root",
                str(resolved_root),
                "--cwd",
                str(target),
            ],
            "then": "context-read-path",
        }
    if record is not None:
        # Membership is what makes `context --system-id` actionable: without it a
        # caller cannot tell whether the task spans a recorded system. Read-only,
        # and omitted entirely when the project belongs to no system.
        memberships = [
            {
                "system_id": system.system_id,
                "name": system.name,
                "member_project_ids": list(system.project_ids),
                "relations": [
                    {
                        "source_project_id": relation.source_project_id,
                        "target_project_id": relation.target_project_id,
                        "kind": relation.kind,
                    }
                    for relation in system.relations
                ],
            }
            for system in load_systems(resolved_root)
            if record.project_id in system.project_ids
        ]
        if memberships:
            payload["systems"] = memberships

    remote_warning, raw_remote = origin_remote_warning(target)
    if remote_warning is not None:
        payload["remote_warning"] = remote_warning
        payload["raw_remote"] = raw_remote
        payload["identity_source"] = "local-path"
    if record is not None:
        advisory = identity_advisory(record)
        if advisory is not None:
            payload["identity_advisory"] = advisory
    return payload


def capture(
    context: ResolvedContext,
    request: CaptureRequest,
    today: date,
    source_root: Path | None = None,
) -> CaptureResult:
    """Persist an explicitly classified durable knowledge entry.

    证据指纹按 ``source_root`` 计算，未给出时用 ``--cwd`` 所在的仓库根。
    """
    return capture_knowledge(
        context.root, context.record, request, today, source_root or context.repository
    )


def retrieve_context(
    resolved: ResolvedContext,
    query: str,
    *,
    include_history: bool = False,
    as_of: date | None = None,
    status: str = "current",
    kind: str | None = None,
    project_ids: tuple[str, ...] = (),
    system_ids: tuple[str, ...] = (),
    profile: str = "default",
    scope: str = "project",
    max_results: int | None = None,
    max_chars: int | None = None,
    knowledge_id: str | None = None,
    full_content: bool = False,
) -> dict[str, object]:
    include_history, max_results, max_chars = _retrieval_options(
        profile, include_history, max_results, max_chars
    )
    known = {record.project_id: record for record in load_projects(resolved.root)}
    selected: list[ProjectRecord] = [resolved.record]
    selected_ids = {resolved.record.project_id}
    for project_id in project_ids:
        record = known.get(project_id)
        if record is None:
            raise TracebookError("UNKNOWN_PROJECT", f"Unknown project {project_id}", "context")
        if record.project_id not in selected_ids:
            selected.append(record)
            selected_ids.add(record.project_id)
    for system_id in system_ids:
        system = get_system(resolved.root, system_id)
        for project_id in system.project_ids:
            record = known.get(project_id)
            if record is None:
                raise TracebookError(
                    "UNKNOWN_PROJECT",
                    f"System {system_id} references unknown project {project_id}",
                    "context",
                )
            if record.project_id not in selected_ids:
                selected.append(record)
                selected_ids.add(record.project_id)
    allowed_kinds = ("architecture", "module", "decision") if profile == "reference" else None
    knowledge_roots: dict[str, Path] = {}
    legacy_projects: list[str] = []
    for project in selected:
        knowledge_root, mode = project_knowledge_root(resolved.root, project, operation="context")
        knowledge_roots[project.project_id] = knowledge_root
        if mode == "legacy":
            legacy_projects.append(project.project_id)
    payload = _build_profile_context(
        resolved.root,
        resolved.root / resolved.record.relative_path,
        resolved.record.project_id,
        resolved.record.name,
        resolved.record.slug,
        query,
        profile=profile,
        projects=tuple(selected),
        include_history=include_history,
        as_of=as_of,
        status=status,
        kind=kind,
        allowed_kinds=allowed_kinds,
        scope=scope,
        max_results=max_results,
        max_chars=max_chars,
        project_knowledge_roots=knowledge_roots,
        knowledge_id=knowledge_id,
        full_content=full_content,
        query_warnings=("legacy snapshot fallback: " + ", ".join(sorted(legacy_projects)),)
        if legacy_projects else (),
    )
    payload["read_snapshots"] = {
        identity: None if identity in legacy_projects else directory.parent.name
        for identity, directory in knowledge_roots.items()
    }
    payload["profile"] = profile
    payload["history_requested"] = include_history
    payload["knowledge_id"] = knowledge_id
    return payload


def read_context(
    root: Path,
    project_ids: tuple[str, ...],
    query: str,
    *,
    include_history: bool = False,
    as_of: date | None = None,
    status: str = "current",
    kind: str | None = None,
    profile: str = "default",
    scope: str = "project",
    max_results: int | None = None,
    max_chars: int | None = None,
    knowledge_id: str | None = None,
    full_content: bool = False,
    evidence_paths: tuple[str, ...] = (),
    evidence_source_root: Path | None = None,
) -> dict[str, object]:
    """Read explicitly registered project knowledge without activating a target."""
    if not project_ids:
        raise ValueError("INVALID_REQUEST: at least one project_id is required")
    include_history, max_results, max_chars = _retrieval_options(
        profile, include_history, max_results, max_chars
    )
    selected_evidence_paths = tuple(
        value for value in evidence_paths if value.strip()
    )
    if not query.strip() and not selected_evidence_paths and not knowledge_id:
        raise ValueError("INVALID_REQUEST: query or evidence-path is required")
    if selected_evidence_paths and (scope != "project" or as_of is not None):
        raise ValueError("INVALID_REQUEST: evidence-path supports only project scope at the current snapshot")
    resolved_root = root.expanduser().resolve()
    known = {record.project_id: record for record in load_projects(resolved_root)}
    selected: list[ProjectRecord] = []
    for project_id in project_ids:
        record = known.get(project_id)
        if record is None:
            raise TracebookError("UNKNOWN_PROJECT", f"Unknown project {project_id}", "context-read")
        if record.project_id not in {item.project_id for item in selected}:
            selected.append(record)
    if selected_evidence_paths and len(selected) != 1:
        raise ValueError("INVALID_REQUEST: evidence-path requires exactly one project_id")
    primary = selected[0]
    allowed_kinds = ("architecture", "module", "decision") if profile == "reference" else None
    evidence_keys: list[str] = []
    evidence_warnings: list[str] = []
    for raw in selected_evidence_paths:
        if evidence_source_root is not None or not is_absolute_evidence_path(raw):
            key, warning = parse_query_evidence(raw, source_root=evidence_source_root)
        else:
            matched_keys = {
                key
                for location in primary.locations
                for key, _ in [
                    parse_query_evidence(raw, source_root=Path(location))
                ]
                if key is not None
            }
            if len(matched_keys) == 1:
                key, warning = next(iter(matched_keys)), None
            elif len(matched_keys) > 1:
                key, warning = None, (
                    f"absolute evidence-path is ambiguous across registered project locations: {raw}"
                )
            else:
                key, warning = None, (
                    f"absolute evidence-path is outside registered project locations: {raw}"
                )
        if key is not None:
            evidence_keys.append(key)
        if warning is not None:
            evidence_warnings.append(warning)
    if selected_evidence_paths and not evidence_keys and not query.strip() and not knowledge_id:
        # Every evidence-path failed to parse and no query remains; return the
        # warnings without a full-corpus scan rather than raising.
        payload = _build_profile_context(
            resolved_root, resolved_root / primary.relative_path,
            primary.project_id, primary.name, primary.slug, query,
            profile=profile,
            projects=tuple(selected), max_results=max_results, max_chars=max_chars,
            query_warnings=tuple(evidence_warnings), full_content=full_content,
            include_history=include_history,
        )
        payload.update(profile=profile, history_requested=include_history,
                       knowledge_id=knowledge_id, read_snapshots={})
        return payload
    payload: dict[str, object] | None = None
    legacy_projects: list[str] = []
    for attempt in range(3):
        knowledge_roots: dict[str, Path] = {}
        snapshot_roots: list[Path] = []
        legacy_projects = []
        for project in selected:
            knowledge_root, mode = project_knowledge_root(
                resolved_root, project, operation="context-read"
            )
            knowledge_roots[project.project_id] = knowledge_root
            if mode == "legacy":
                legacy_projects.append(project.project_id)
            else:
                snapshot_roots.append(knowledge_root)
        try:
            candidate_payload = _build_profile_context(
                resolved_root,
                resolved_root / primary.relative_path,
                primary.project_id,
                primary.name,
                primary.slug,
                query,
                profile=profile,
                projects=tuple(selected),
                include_history=include_history,
                as_of=as_of,
                status=status,
                kind=kind,
                allowed_kinds=allowed_kinds,
                scope=scope,
                max_results=max_results,
                max_chars=max_chars,
                project_knowledge_roots=knowledge_roots,
                evidence_keys=tuple(evidence_keys),
                knowledge_id=knowledge_id,
                full_content=full_content,
                query_warnings=tuple(evidence_warnings) + (
                    ("legacy snapshot fallback: " + ", ".join(sorted(legacy_projects)),)
                    if legacy_projects else ()
                ),
            )
        except OSError:
            if attempt < 2 and any(not root.is_dir() for root in snapshot_roots):
                continue
            raise
        if all(root.is_dir() for root in snapshot_roots):
            payload = candidate_payload
            break
    if payload is None:
        raise TracebookError(
            "SNAPSHOT_CHANGED_DURING_READ",
            "Project snapshot changed repeatedly while context was being read; retry the command",
            "context-read",
        )
    payload["read_snapshots"] = {
        identity: None if identity in legacy_projects else directory.parent.name
        for identity, directory in knowledge_roots.items()
    }
    payload["profile"] = profile
    payload["history_requested"] = include_history
    payload["knowledge_id"] = knowledge_id
    return payload


def read_context_for_path(
    root: Path,
    cwd: Path,
    query: str,
    **options: object,
) -> dict[str, object]:
    """Read an already activated target without locks or maintenance writes."""
    target = repository_root(cwd)
    resolved_root, target = validate_external_root(root, target)
    record = registered_project(resolved_root, target, resolved_repo=True, remote_check=False)
    if record is None:
        raise TracebookError(
            "PROJECT_ACTIVATION_REQUIRED",
            f"Target {target} is not registered; run resolve with write permission first",
            "context-read-path",
        )
    options.setdefault("evidence_source_root", target)
    return read_context(resolved_root, (record.project_id,), query, **options)


@dataclass(frozen=True)
class CheckResult:
    """一次健康检查的结果。

    `changed_paths` 是本次检查写入的健康页；`focus_paths` 是调用方传入的变更页面，
    以知识根相对路径（POSIX）表示，与 `ReviewCandidate.path` 同一口径，
    供返回时只保留与本次变更相关的复查候选。为空表示全项目检查。
    """

    report: CheckReport
    changed_paths: tuple[Path, ...]
    new_paths: tuple[Path, ...] = ()
    focus_paths: frozenset[str] = frozenset()


@dataclass(frozen=True)
class DeepAuditResult:
    report: DeepAuditReport
    check_report: CheckReport
    changed_paths: tuple[Path, ...]
    new_paths: tuple[Path, ...] = ()


def _scope_scan_root(context: ResolvedContext, scope: str) -> Path:
    if scope == "project":
        return context.root / context.record.relative_path
    if scope == "domain":
        return context.root / "02-domain"
    if scope == "pattern":
        return context.root / "03-patterns"
    raise ValueError(f"Unsupported health scope: {scope}")


def _scope_trigger_values(
    context: ResolvedContext,
    scope: str,
    today: date,
) -> dict[str, str]:
    state = load_scope_state(context.root, context.record, scope, today)
    return {
        "Last Regular Check": (
            state.last_regular.isoformat() if state.last_regular else "Not run"
        ),
        "Last Deep Check": state.last_deep.isoformat() if state.last_deep else "Not run",
        "Changes Since Last Regular Check": str(state.changes_since_regular),
        "New Pages Since Last Regular Check": str(state.new_pages_since_regular),
        "Pending Confirmations": str(state.pending_confirmations),
        "Missing Sources": str(state.missing_sources),
    }


def _run_scoped_check(
    context: ResolvedContext,
    scope: str,
    changed_paths: list[Path],
    today: date,
    source_root: Path | None,
    review_after_days: int | None = None,
    trigger: tuple[str, list[str]] | None = None,
) -> CheckReport:
    scan_root = _scope_scan_root(context, scope).resolve()
    if trigger is None:
        trigger = _trigger(
            _scope_trigger_values(context, scope, today),
            changed_paths,
            today,
        )
    changed = [path.resolve() for path in changed_paths]
    source = source_root.resolve() if source_root is not None else None
    pages = _load_page_contents(scan_root)
    report = _check_pages(
        context.root.resolve(),
        scan_root,
        changed,
        today,
        source,
        pages,
        trigger,
        review_after_days,
    )
    if scope == "project":
        # Needs the project registry and the system registry, which the pure
        # page-scanning check does not know about; appended here so run_check
        # keeps its signature and its independence from those registries.
        report.review_candidates = sorted(
            report.review_candidates
            + system_relation_candidates(
                context.root, context.record, pages
            ),
            key=lambda candidate: (candidate.path, candidate.reason),
        )
    return report

def check(
    context: ResolvedContext,
    changed_paths: list[Path],
    today: date,
    source_root: Path | None = None,
    new_paths: list[Path] | None = None,
    scope: str = "project",
    review_after_days: int | None = None,
) -> CheckResult:
    """Run and persist actual health checks without touching business code."""
    selected_new_paths = new_paths or []
    with file_lock(
        context.root,
        scope_lock_name(context.record, scope),
        operation="check",
    ):
        report = _run_scoped_check(
            context,
            scope,
            changed_paths,
            today,
            source_root,
            review_after_days,
        )
        committed = persist_check_under_lock(
            context.root,
            context.record,
            scope,
            report,
            changed_paths,
            selected_new_paths,
            today,
        )
    persisted = finish_health_persistence(
        context.root,
        committed,
        force_rebuild=context.refresh_global_health,
    )
    resolved_root = context.root.resolve()
    focus_paths = frozenset(
        path.resolve().relative_to(resolved_root).as_posix()
        for path in changed_paths
        if path.resolve().is_relative_to(resolved_root)
    )
    return CheckResult(
        report=report,
        changed_paths=persisted,
        focus_paths=focus_paths,
    )


def audit(
    context: ResolvedContext,
    today: date,
    source_root: Path | None = None,
    scope: str = "project",
) -> DeepAuditResult:
    """Persist an explicit Deep Audit without changing business repositories.

    同一把锁内先跑一次完整的 Deep 级别 check（不针对变更页面），再跑 audit：
    健康页写入两者合集，audit 不再覆盖 check 已发现的问题。
    """
    with file_lock(
        context.root,
        scope_lock_name(context.record, scope),
        operation="audit",
    ):
        check_report = _run_scoped_check(
            context,
            scope,
            [],
            today,
            source_root,
            trigger=("Deep", ["Explicit Deep audit"]),
        )
        report = run_deep_audit(
            context.root,
            _scope_scan_root(context, scope),
            source_root,
        )
        committed = persist_audit_under_lock(
            context.root,
            context.record,
            scope,
            check_report,
            report,
            today,
        )
    persisted = finish_health_persistence(
        context.root,
        committed,
        force_rebuild=context.refresh_global_health,
    )
    return DeepAuditResult(
        report=report, check_report=check_report, changed_paths=persisted
    )
def _parse_date(value: str | None) -> date:
    return date.fromisoformat(value) if value else date.today()


def _context_payload(context: ResolvedContext) -> dict[str, object]:
    payload: dict[str, object] = {
        "root": str(context.root),
        "knowledge_language": context.knowledge_language,
        "project": {
            "project_id": context.record.project_id,
            "name": context.record.name,
            "relative_path": context.record.relative_path,
            "locations": list(context.record.locations),
            "remotes": list(context.record.remotes),
            "identity": context.record.project_id,
            "slug": context.record.slug,
        },
        "read_paths": [str(path) for path in context.read_paths],
    }
    if context.remote_warning is not None:
        payload["remote_warning"] = context.remote_warning
        payload["identity_source"] = "local-path"
    if context.identity_advisory is not None:
        payload["identity_advisory"] = context.identity_advisory
    return payload


def _project_payload(record: ProjectRecord) -> dict[str, object]:
    return {
        "project_id": record.project_id,
        "name": record.name,
        "relative_path": record.relative_path,
        "locations": list(record.locations),
        "remotes": list(record.remotes),
        "identity": record.project_id,
        "slug": record.slug,
    }


def _system_payload(record: object) -> dict[str, object]:
    return {
        "system_id": getattr(record, "system_id"),
        "name": getattr(record, "name"),
        "relative_path": getattr(record, "relative_path"),
        "project_ids": list(getattr(record, "project_ids")),
        "relations": [
            {
                "source_project_id": relation.source_project_id,
                "target_project_id": relation.target_project_id,
                "kind": relation.kind,
            }
            for relation in getattr(record, "relations")
        ],
    }


def _write_payload(payload: dict[str, object]) -> None:
    """Emit the response as one line of compact UTF-8 JSON, regardless of codepage.

    `print` would encode with `sys.stdout.encoding`, which is the locale
    codepage on Windows (e.g. `gbk`); a CJK title would then reach the caller as
    non-UTF-8 bytes. RFC 8259 requires UTF-8 for JSON exchanged between systems,
    so the bytes are written explicitly with a `\n` ending. The output is
    compact because its reader is an Agent whose context pays for every byte;
    indentation added about a third to each response without adding content.
    """
    encoded = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    stream = getattr(sys.stdout, "buffer", None)
    if stream is None:  # a text-only stream (e.g. a test's StringIO)
        sys.stdout.write(encoded.decode("utf-8") + "\n")
        return
    sys.stdout.flush()
    stream.write(encoded + b"\n")
    stream.flush()


def _check_payload(result: CheckResult) -> dict[str, object]:
    """The structured response shared by `check` and `capture --check`.

    只返回结构化 `findings`，不再附带同内容的 Markdown `report`：两者逐项相同，
    重复输出会让模型上下文里的健康结果翻倍。Markdown 视图已持久化在健康页中。

    `review_candidates` 是全项目扫描结果，证据变化类候选会随源码改动持续累积，
    大项目每次写入都全量返回会达到数万字符。因此带 `--changed` 时只返回本次变更页面
    自己的候选（evidence 路径错误、跨项目 evidence 等写入校验信号），其余只在
    `review_candidate_counts` 中按 reason 计数；不带 `--changed` 的全项目检查仍返回全量。
    健康日志按 report 持久化，与健康页同一口径：强信号逐条，提示类只记计数。
    """
    findings = result.report.to_dict()
    candidates = result.report.review_candidates
    if result.focus_paths:
        findings["review_candidates"] = [
            item.to_dict() for item in candidates if item.path in result.focus_paths
        ]
    return {
        "check_type": result.report.check_type,
        "changed_paths": [str(path) for path in result.changed_paths],
        "findings": findings,
        "review_candidate_counts": _candidate_counts(candidates),
    }


def _candidate_counts(candidates: list[ReviewCandidate]) -> dict[str, int]:
    return dict(sorted(Counter(item.reason for item in candidates).items()))


def _audit_payload(result: DeepAuditResult) -> dict[str, object]:
    """audit 的响应：audit 自身结果，加上同时跑的完整 check。

    `check.findings.review_candidates` 只列强信号，提示类按 reason 计入
    `check.review_candidate_counts`，与健康页口径一致；全项目提示类明细仍由
    不带 `--changed` 的 check 返回（大项目实测 200KB 以上，不随 audit 重复输出）。
    """
    check_findings = result.check_report.to_dict()
    candidates = result.check_report.review_candidates
    check_findings["review_candidates"] = [
        item.to_dict() for item in candidates if item.severity == "strong"
    ]
    return {
        "changed_paths": [str(path) for path in result.changed_paths],
        "report": result.report.to_markdown(),
        "findings": result.report.to_dict(),
        "check": {
            "check_type": result.check_report.check_type,
            "findings": check_findings,
            "review_candidate_counts": _candidate_counts(candidates),
        },
    }


def _capture_check(context: ResolvedContext, result: CaptureResult, args: argparse.Namespace) -> dict[str, object]:
    """Run the post-write health check for one committed capture, in-process.

    It calls the same `check` with exactly the capture's changed paths, new
    paths and health scope, so the persisted health state equals a separate
    `check` invocation. The write is already committed: a check failure is
    reported in `state`, never as a capture failure, and the caller must not
    replay capture to repair it. A skipped capture made no write and is not
    checked, matching the closeout rule that a skip proves no new health run.
    """
    if result.skipped or not result.changed_paths:
        return {"state": "not_run", "reason": "no_new_write"}
    try:
        source_root = Path(args.source_root) if args.source_root else context.repository
        checked = check(
            context,
            list(result.changed_paths),
            _parse_date(args.today),
            source_root,
            list(result.new_paths),
            result.health_scope or "project",
        )
    except TracebookError as error:
        return {"state": "failed", "error": error_payload(error)["error"]}
    except (ValueError, OSError) as error:
        return {"state": "failed", "error": str(error)}
    return {"state": "completed", **_check_payload(checked)}


def _write_error(error: Exception) -> int:
    """Emit a structured business error as JSON and return exit code 2.

    Prefixes bare validation errors with ``INVALID_REQUEST:``. Use for commands
    that raise plain ValueErrors; use `_write_command_error` where the raised
    message already carries its own error code.

    A message that already starts with the prefix is passed through unchanged:
    the capture path mixes both kinds — `capture.py` raises pre-coded messages
    while ``CaptureRequest(**payload)`` raises a bare TypeError — so callers
    cannot pick per-command, and a doubled code would break message parsing.
    """
    if isinstance(error, TracebookError):
        _write_payload(error_payload(error))
    else:
        message = str(error)
        prefix = "INVALID_REQUEST: "
        _write_payload({"error": message if message.startswith(prefix) else prefix + message})
    return 2


def _write_command_error(error: Exception) -> int:
    """Emit an error whose message is already fully formed (no added prefix)."""
    _write_payload(error_payload(error) if isinstance(error, TracebookError) else {"error": str(error)})
    return 2


def _capture_request(payload: dict[str, object]) -> CaptureRequest:
    required = {"operation", "knowledge_id"}
    missing = sorted(required - payload.keys())
    if missing:
        raise ValueError(
            f"INVALID_REQUEST: schema-v2 capture requires {', '.join(missing)}"
        )
    operation = payload["operation"]
    if not isinstance(operation, str) or not operation.strip():
        raise ValueError(
            "INVALID_REQUEST: schema-v2 capture requires a non-empty operation"
        )
    known = {field.name for field in fields(CaptureRequest)}
    unknown = sorted(set(payload) - known)
    if unknown:
        message = f"INVALID_REQUEST: unknown fields: {', '.join(unknown)}"
        if "event_id" in unknown:
            message += (
                "; event_id is generated by the runner (content-idempotence "
                "marker) and must not be sent in a capture request"
            )
        raise ValueError(message)
    return CaptureRequest(**payload)


def _confined_request_conflict(
    request: str, knowledge_root: Path, business_repo: Path
) -> tuple[str, Path, Path] | None:
    """Locate a request file that sits inside a governed area.

    A capture request file must not sit inside the knowledge root or the business
    repository: that is a placement the protocol does not govern and leaks scratch
    JSON into a governed tree. stdin (`--request -`) is unaffected. Returns
    ``(label, resolved_request_path, governed_root)`` for the offending area, or
    None when the path is safe or cannot be resolved (a plain read error is then
    reported by the normal unreadable-request path).
    """
    try:
        resolved = Path(request).resolve()
    except OSError:
        return None
    for label, root in (
        ("knowledge root", knowledge_root),
        ("business repository", business_repo),
    ):
        try:
            root_resolved = root.resolve()
            resolved.relative_to(root_resolved)
        except (ValueError, OSError):
            continue
        return label, resolved, root_resolved
    return None


def _user_summary(
    context: ResolvedContext,
    request: CaptureRequest,
    result: CaptureResult,
) -> str | None:
    """Return a safe, user-facing confirmation only for an actual write."""
    if result.skipped or not result.changed_paths:
        return None

    verbs = {
        "create": "created",
        "revise": "revised",
        "change-status": "changed status for",
    }
    location = (
        f"project `{context.record.name}`"
        if request.scope == "project"
        else f"{request.scope} scope"
    )
    return (
        f"Tracebook: {verbs[request.operation]} `{request.knowledge_id}` "
        f"({location}, kind `{request.kind}`)."
    )


def _transaction_payload(diagnostic: TransactionDiagnostic) -> dict[str, object]:
    return {
        "transaction_id": diagnostic.transaction_id,
        "operation": diagnostic.operation,
        "scope": diagnostic.scope,
        "state": diagnostic.state,
        "disposition": diagnostic.disposition,
        "issues": [
            {
                "code": issue.code,
                "message": issue.message,
                "target": str(issue.target) if issue.target is not None else None,
            }
            for issue in diagnostic.issues
        ],
    }


def main(argv: list[str] | None = None) -> int:
    """Expose the runner without requiring an installed Python package."""
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)

    initialize_parser = commands.add_parser("initialize")
    initialize_parser.add_argument("--root")

    transactions_parser = commands.add_parser("transactions")
    transactions_parser.add_argument("--root")

    recovery_parser = commands.add_parser("recover-transactions")
    recovery_parser.add_argument("--root")

    preflight_parser = commands.add_parser("preflight")
    preflight_parser.add_argument("--root")
    preflight_parser.add_argument("--cwd", required=True)

    project_search_parser = commands.add_parser("project-search")
    project_search_parser.add_argument("--root")
    project_search_parser.add_argument("--query", required=True)

    system_create_parser = commands.add_parser("system-create")
    system_create_parser.add_argument("--root")
    system_create_parser.add_argument("--name", required=True)

    system_bind_parser = commands.add_parser("system-bind-project")
    system_bind_parser.add_argument("--root")
    system_bind_parser.add_argument("--system-id", required=True)
    system_bind_parser.add_argument("--project-id", required=True)

    system_relation_parser = commands.add_parser("system-relate")
    system_relation_parser.add_argument("--root")
    system_relation_parser.add_argument("--system-id", required=True)
    system_relation_parser.add_argument("--source-project-id", required=True)
    system_relation_parser.add_argument("--target-project-id", required=True)
    system_relation_parser.add_argument("--kind", required=True)

    context_read_parser = commands.add_parser("context-read")
    context_read_parser.add_argument("--root")
    context_read_parser.add_argument("--project-id", action="append", required=True)
    context_read_parser.add_argument("--query", default="")
    context_read_parser.add_argument("--knowledge-id")
    context_read_parser.add_argument("--full-content", action="store_true")
    context_read_parser.add_argument("--evidence-path", action="append", default=[])
    context_read_parser.add_argument("--include-history", action="store_true")
    context_read_parser.add_argument("--as-of")
    context_read_parser.add_argument("--status", default="current")
    context_read_parser.add_argument("--kind")
    context_read_parser.add_argument("--profile", choices=("default", "adaptive", "reference", "audit"), default="default")
    context_read_parser.add_argument("--scope", choices=("project", "domain", "pattern", "all"), default="project")
    context_read_parser.add_argument("--max-results", type=int, default=None)
    context_read_parser.add_argument("--max-chars", type=int, default=None)

    context_read_path_parser = commands.add_parser("context-read-path")
    context_read_path_parser.add_argument("--root")
    context_read_path_parser.add_argument("--cwd", required=True)
    context_read_path_parser.add_argument("--query", default="")
    context_read_path_parser.add_argument("--knowledge-id")
    context_read_path_parser.add_argument("--full-content", action="store_true")
    context_read_path_parser.add_argument("--evidence-path", action="append", default=[])
    context_read_path_parser.add_argument("--include-history", action="store_true")
    context_read_path_parser.add_argument("--as-of")
    context_read_path_parser.add_argument("--status", default="current")
    context_read_path_parser.add_argument("--kind")
    context_read_path_parser.add_argument("--profile", choices=("default", "adaptive", "reference", "audit"), default="default")
    context_read_path_parser.add_argument("--scope", choices=("project", "domain", "pattern", "all"), default="project")
    context_read_path_parser.add_argument("--max-results", type=int, default=None)
    context_read_path_parser.add_argument("--max-chars", type=int, default=None)

    for name in ("resolve", "capture", "check", "audit", "context", "migrate-evidence-fingerprints"):
        command = commands.add_parser(name)
        command.add_argument("--root")
        command.add_argument("--cwd", required=True)

    project_update_parser = commands.add_parser("project-update")
    project_update_parser.add_argument("--root")
    project_update_parser.add_argument("--project-id", required=True)
    project_update_parser.add_argument("--name")
    project_update_parser.add_argument(
        "--location",
        action="append",
        dest="locations",
        help="Replace the complete project location list; repeat for multiple clones.",
    )

    project_bind_remote_parser = commands.add_parser("project-bind-remote")
    project_bind_remote_parser.add_argument("--root")
    project_bind_remote_parser.add_argument("--project-id", required=True)
    project_bind_remote_parser.add_argument("--remote", required=True)

    capture_parser = commands.choices["capture"]
    capture_parser.add_argument(
        "--request",
        required=True,
        help="Path to the JSON capture request, or '-' to read it from stdin.",
    )
    capture_parser.add_argument("--today")
    capture_parser.add_argument(
        "--allow-suspicious-encoding",
        action="store_true",
        help="Allow intentional runs of ASCII question marks or replacement markers.",
    )
    capture_parser.add_argument(
        "--check",
        action="store_true",
        help="After a committed, non-skipped write, run the health check for its "
        "changed paths and scope in the same call and include it as `check`.",
    )
    capture_parser.add_argument(
        "--source-root",
        help="Evidence source root for fingerprints and --check; defaults to the --cwd repository root.",
    )

    context_parser = commands.choices["context"]
    context_parser.add_argument("--query", default="")
    context_parser.add_argument("--knowledge-id")
    context_parser.add_argument("--full-content", action="store_true")
    context_parser.add_argument("--include-history", action="store_true")
    context_parser.add_argument("--as-of")
    context_parser.add_argument("--status", default="current")
    context_parser.add_argument("--kind")
    context_parser.add_argument("--project-id", action="append", default=[])
    context_parser.add_argument("--system-id", action="append", default=[])
    context_parser.add_argument("--profile", choices=("default", "adaptive", "reference", "audit"), default="default")
    context_parser.add_argument("--scope", choices=("project", "domain", "pattern", "all"), default="project")
    context_parser.add_argument("--max-results", type=int, default=None)
    context_parser.add_argument("--max-chars", type=int, default=None)

    check_parser = commands.choices["check"]
    check_parser.add_argument("--changed", action="append", default=[])
    check_parser.add_argument("--new-path", action="append", default=[])
    check_parser.add_argument("--source-root")
    check_parser.add_argument("--today")
    check_parser.add_argument("--review-after-days", type=int, default=None)
    check_parser.add_argument(
        "--scope", choices=("project", "domain", "pattern"), default="project"
    )

    migrate_parser = commands.choices["migrate-evidence-fingerprints"]
    migrate_parser.add_argument(
        "--apply",
        action="store_true",
        help="Write the fingerprints and corrected line ranges; without it the command only reports.",
    )
    migrate_parser.add_argument("--today")

    audit_parser = commands.choices["audit"]
    audit_parser.add_argument("--source-root")
    audit_parser.add_argument("--today")
    audit_parser.add_argument(
        "--scope", choices=("project", "domain", "pattern"), default="project"
    )


    args = parser.parse_args(argv)
    root, root_source, root_warning = _select_root(args.root)
    resolved_selected_root = root.expanduser().resolve()
    root_existed = resolved_selected_root.exists()
    root_initialized = (
        resolved_selected_root / ".tracebook-state" / "schema.json"
    ).is_file()
    if args.command == "initialize":
        try:
            result = initialize(root)
        except TracebookError as error:
            _write_payload(error_payload(error))
            return 2
        _write_payload(
            {"root": str(result.root), "created_paths": [str(path) for path in result.created_paths]}
        )
        return 0

    if args.command == "transactions":
        inspected_root = root.expanduser().resolve()
        _write_payload(
            {
                "root": str(inspected_root),
                "transactions": [
                    _transaction_payload(diagnostic)
                    for diagnostic in inspect_transactions(inspected_root)
                ],
            }
        )
        return 0

    if args.command == "recover-transactions":
        recovered = recover_transactions(root.expanduser())
        _write_payload({"recovered_paths": [str(path) for path in recovered]})
        return 0

    if args.command == "preflight":
        try:
            payload = preflight(root, Path(args.cwd))
            payload.update(
                _root_metadata(
                    root,
                    root_source,
                    root_existed,
                    root_initialized,
                    root_warning,
                    after_maintenance=False,
                )
            )
            _write_payload(payload)
            return 0
        except TracebookError as error:
            _write_payload(error_payload(error))
            return 2

    if args.command == "project-search":
        try:
            _write_payload({"projects": [_project_payload(record) for record in find_projects(root, args.query)]})
            return 0
        except (TracebookError, ValueError) as error:
            return _write_command_error(error)

    if args.command == "system-create":
        try:
            _write_payload({"system": _system_payload(create_system(root, args.name))})
            return 0
        except (TracebookError, ValueError) as error:
            return _write_command_error(error)

    if args.command == "system-bind-project":
        try:
            _write_payload({"system": _system_payload(bind_system_project(root, args.system_id, args.project_id))})
            return 0
        except (TracebookError, ValueError) as error:
            return _write_command_error(error)

    if args.command == "system-relate":
        try:
            _write_payload({"system": _system_payload(add_relation(root, args.system_id, args.source_project_id, args.target_project_id, args.kind))})
            return 0
        except (TracebookError, ValueError) as error:
            return _write_command_error(error)

    if args.command == "context-read":
        try:
            _write_payload(read_context(
                root,
                tuple(args.project_id),
                args.query,
                include_history=args.include_history,
                knowledge_id=args.knowledge_id,
                full_content=args.full_content,
                as_of=_parse_date(args.as_of) if args.as_of else None,
                status=args.status,
                kind=args.kind,
                profile=args.profile,
                scope=args.scope,
                max_results=args.max_results,
                max_chars=args.max_chars,
                evidence_paths=tuple(args.evidence_path),
            ))
            return 0
        except (TracebookError, ValueError) as error:
            return _write_command_error(error)

    if args.command == "context-read-path":
        try:
            _write_payload(read_context_for_path(
                root,
                Path(args.cwd),
                args.query,
                include_history=args.include_history,
                knowledge_id=args.knowledge_id,
                full_content=args.full_content,
                as_of=_parse_date(args.as_of) if args.as_of else None,
                status=args.status,
                kind=args.kind,
                profile=args.profile,
                scope=args.scope,
                max_results=args.max_results,
                max_chars=args.max_chars,
                evidence_paths=tuple(args.evidence_path),
            ))
            return 0
        except (TracebookError, ValueError) as error:
            return _write_command_error(error)

    if args.command == "project-update":
        try:
            record = update_project(
                root,
                args.project_id,
                name=args.name,
                locations=tuple(args.locations) if args.locations is not None else None,
            )
        except (TracebookError, ValueError) as error:
            if isinstance(error, TracebookError):
                _write_payload(error_payload(error))
            else:
                _write_payload({"error": str(error)})
            return 2
        _write_payload({"project": _project_payload(record)})
        return 0

    if args.command == "project-bind-remote":
        try:
            record = bind_remote(root, args.project_id, args.remote)
        except (TracebookError, ValueError) as error:
            if isinstance(error, TracebookError):
                _write_payload(error_payload(error))
            else:
                _write_payload({"error": str(error)})
            return 2
        _write_payload({"project": _project_payload(record)})
        return 0

    decoded_capture: DecodedRequest | None = None
    capture_request: CaptureRequest | None = None
    if args.command == "capture":
        if args.request != "-":
            conflict = _confined_request_conflict(args.request, root, Path(args.cwd))
            if conflict is not None:
                label, resolved_request, governed_root = conflict
                _write_payload({
                    "error": (
                        f"INVALID_REQUEST: request file is inside the {label}, which is a "
                        "governed area that must not hold scratch files"
                    ),
                    "problem": {
                        "request_path": str(resolved_request),
                        "governed_area": label,
                        "governed_root": str(governed_root),
                    },
                    "required_action": (
                        "Do not write a request file into the knowledge root or the "
                        "business repository. Pipe an ASCII-safe envelope on stdin "
                        "with '--request -', or place a temporary file outside both "
                        "governed areas and delete it after capture."
                    ),
                })
                return 2
        try:
            raw_request = (
                sys.stdin.buffer.read()
                if args.request == "-"
                else Path(args.request).read_bytes()
            )
            decoded_capture = decode_request(
                raw_request,
                allow_suspicious=args.allow_suspicious_encoding,
            )
            capture_request = _capture_request(decoded_capture.payload)
        except OSError as error:
            _write_payload({"error": f"INVALID_REQUEST: request is unreadable: {error}"})
            return 2
        except (ValueError, TypeError) as error:
            return _write_command_error(error)

    try:
        prepare_context = (
            ensure_for_health
            if args.command in {"check", "audit", "migrate-evidence-fingerprints"}
            else resolve
        )
        context = prepare_context(root, Path(args.cwd))
    except TracebookError as error:
        _write_payload(error_payload(error))
        return 2
    if args.command == "resolve":
        payload = _context_payload(context)
        payload.update(
            _root_metadata(
                root,
                root_source,
                root_existed,
                root_initialized,
                root_warning,
                after_maintenance=True,
            )
        )
        _write_payload(payload)
        return 0

    if args.command == "context":
        try:
            _write_payload(retrieve_context(
                context, args.query, include_history=args.include_history,
                as_of=_parse_date(args.as_of) if args.as_of else None,
                status=args.status, kind=args.kind,
                project_ids=tuple(args.project_id), system_ids=tuple(args.system_id),
                profile=args.profile, scope=args.scope,
                max_results=args.max_results, max_chars=args.max_chars,
                knowledge_id=args.knowledge_id,
                full_content=args.full_content,
            ))
            return 0
        except (TracebookError, ValueError) as error:
            return _write_command_error(error)

    if args.command == "migrate-evidence-fingerprints":
        try:
            assert context.repository is not None
            migration = migrate_project(
                context.root,
                context.record,
                context.repository,
                _parse_date(args.today),
                apply=args.apply,
            )
        except (TracebookError, ValueError) as error:
            return _write_error(error)
        _write_payload(migration.to_dict(applied=args.apply))
        return 0

    if args.command == "audit":
        try:
            result = audit(
                context,
                _parse_date(args.today),
                Path(args.source_root) if args.source_root else None,
                args.scope,
            )
        except (TracebookError, ValueError) as error:
            return _write_error(error)
        _write_payload(_audit_payload(result))
        return 0
    if args.command == "capture":
        try:
            assert capture_request is not None and decoded_capture is not None
            request = capture_request
            result = capture(
                context,
                request,
                _parse_date(args.today),
                Path(args.source_root) if args.source_root else None,
            )
        except (ValueError, TypeError) as error:
            return _write_error(error)
        response = {
            "changed_paths": [str(path) for path in result.changed_paths],
            "new_paths": [str(path) for path in result.new_paths],
            "skipped": result.skipped,
            "health_scope": result.health_scope,
            "event_id": result.event_id,
            "warnings": list(result.warnings),
            "request_transport": decoded_capture.transport,
            "request_sha256": decoded_capture.sha256,
            "encoding_override": bool(args.allow_suspicious_encoding),
        }
        user_summary = _user_summary(context, request, result)
        if user_summary is not None:
            response["user_summary"] = user_summary
        if args.check:
            response["check"] = _capture_check(context, result, args)
        _write_payload(response)
        return 0

    try:
        result = check(
            context,
            [Path(path) for path in args.changed],
            _parse_date(args.today),
            Path(args.source_root) if args.source_root else None,
            [Path(path) for path in args.new_path],
            args.scope,
            args.review_after_days,
        )
    except (TracebookError, ValueError) as error:
        return _write_error(error)
    _write_payload(_check_payload(result))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
