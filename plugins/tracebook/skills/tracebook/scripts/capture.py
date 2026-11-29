"""Validate and route governed Tracebook capture requests to the schema-v2 path."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from pathlib import Path, PurePosixPath

from .knowledge_parse import stored_evidence_path
from .project_registry import ProjectRecord


@dataclass(frozen=True)
class CaptureRequest:
    scope: str
    kind: str
    title: str
    body: str
    evidence: tuple[str, ...] = ()
    status: str = "Current"
    write_intent: str = "durable"
    content_kind: str = "knowledge"
    user_prohibits_write: bool = False
    operation: str | None = None
    knowledge_id: str | None = None
    expected_version: int | None = None
    replacement_knowledge_id: str | None = None


@dataclass(frozen=True)
class CaptureResult:
    changed_paths: tuple[Path, ...]
    new_paths: tuple[Path, ...] = ()
    skipped: bool = False
    health_scope: str | None = None
    event_id: str | None = None
    warnings: tuple[str, ...] = ()


def _invalid_request(field: str, reason: str) -> ValueError:
    return ValueError(f"INVALID_REQUEST: {field} {reason}")


def _valid_evidence(item: object) -> bool:
    if not isinstance(item, str):
        return False
    value = item.strip()
    if not value:
        return False
    if value.startswith(("http://", "https://")):
        return True
    for prefix in ("test:", "command:", "human:"):
        if value.startswith(prefix):
            return bool(value[len(prefix) :].strip())

    # 文件证据与健康检查共用 stored_evidence_path：只接受相对的 `path` 或 `path:Lx[-Ly]`。
    # 写入端若比读取端宽松，写进去的证据（如 `path:247-255`）检查读不出行号、还会被误报
    # source_missing；非行号定位请写成 command:/human: 证据。
    source = stored_evidence_path(value)
    if source is None:
        return False
    return "/" in source or "." in PurePosixPath(source).name


def _enforce_write_intent_and_evidence(request: CaptureRequest) -> None:
    """Intent + evidence gate for the schema-v2 write path."""
    if request.write_intent != "durable":
        raise _invalid_request("write intent", "is unsupported")
    if request.content_kind != "knowledge":
        raise _invalid_request("content kind", "is unsupported")
    if isinstance(request.evidence, str) or not isinstance(
        request.evidence, (tuple, list)
    ):
        raise _invalid_request("evidence", "must be a sequence")
    if isinstance(request.status, str) and request.status.strip().casefold() == "current":
        if not request.evidence:
            raise _invalid_request("evidence", "is required for Current knowledge")
    for item in request.evidence:
        if not _valid_evidence(item):
            raise _invalid_request(
                "evidence",
                f"is unclassified: {item!r}; use a relative path, path:Lx or path:Lx-Ly, "
                "or a test:, command:, human: or http(s) entry",
            )


def capture_knowledge(
    root: Path,
    record: ProjectRecord,
    request: CaptureRequest,
    today: date,
    source_root: Path | None = None,
) -> CaptureResult:
    """Enforce the write gate, then persist through the schema-v2 entity path.

    ``source_root`` 是证据所在的业务仓库根，用于记录证据内容指纹。
    """
    health_scope = request.scope
    if request.user_prohibits_write:
        return CaptureResult(
            changed_paths=(),
            new_paths=(),
            skipped=True,
            health_scope=health_scope,
            event_id=None,
        )

    _enforce_write_intent_and_evidence(request)
    from .knowledge_entity import capture_entity

    result = capture_entity(root.expanduser().resolve(), record, request, today, source_root)
    return CaptureResult(
        changed_paths=result.changed_paths,
        new_paths=result.new_paths,
        skipped=result.skipped,
        health_scope=request.scope,
        event_id=result.event_id,
        warnings=result.warnings,
    )
