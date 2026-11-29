"""一次性迁移：为已有知识补写证据指纹，并修正只是挪了位置的行号。

指纹只能在写入时记录；已有知识没有指纹，健康检查无法判断引用的代码是否还一致。
迁移按知识更新日期（``updated``）还原当时的代码，计算引用内容的指纹：

1. 证据文件的修改日期不晚于 ``updated``：之后没被动过，当前内容就是当时的内容。
2. 文件在 git 中：以 ``updated`` 当天结束前的最后一个提交里的版本为基线。
   - 引用内容在当前文件原位置原样存在：内容未变。只在别处唯一一处原样存在：把行号
     改成新位置。别处有多处一致：不猜位置，写入指纹，检查以提示类给出最近的一处。
   - 找不到：再看 ``updated`` 之后第一个改动该文件的提交；没有这样的提交但工作区有
     未提交改动时，看当前工作区内容。知识写入时代码可能还没提交，若当前内容与这个
     较晚的版本一致，就分不清知识依据的是旧代码还是后来的代码，记为无法判断；否则
     当前内容与两个可能的基线都不同，确定已变化，写入基线指纹，之后的检查报告
     ``evidence_content_changed``。
   - ``updated`` 当天还没有这个文件的提交时，以之后第一个提交的版本为最早可得基线。
3. 以上都不满足（未跟踪文件、没有 git）以及第 2 步无法判断的：不写指纹，健康检查
   报告 ``evidence_baseline_missing``，需要人工确认一次。

只补指纹的实体只在 frontmatter 增加指纹行，Current 不变，不升版本。行号被改正的实体
与 revise 一样生成新版本：旧 Current 原样进入 History，``updated`` 记为迁移当天，
项目日志逐条记录。结论正文不变。改动经由与 capture 相同的事务和快照提交。默认只
试运行，``apply=True`` 才写入。已有指纹的实体跳过，可以重复执行。
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date
import hashlib
import json
from pathlib import Path
import re
import subprocess

from .check_knowledge import _entity_fields, _last_date
from .evidence_fingerprint import (
    FIELD,
    file_fingerprint,
    locate,
    matching_starts,
    normalized_lines,
    parse_file_evidence,
    range_fingerprint,
    relocated_item,
    render_fingerprints,
)
from .knowledge_entity import EVENT, EntityError, _existing_history
from .knowledge_parse import CURRENT_SECTION, current_evidence_items
from .locking import file_lock
from .project_registry import ProjectRecord, project_lock_name
from .snapshots import prepare_project_snapshot_updates, prune_project_snapshots
from .transaction import commit_updates


FRONTMATTER_END = re.compile(r"\A---\n.*?\n(?=---\n)", re.DOTALL)
VERSION_LINE = re.compile(r"(?m)^version: .*$")
UPDATED_LINE = re.compile(r"(?m)^updated: .*$")
OPERATION = "migrate-evidence-fingerprints"


@dataclass
class MigrationReport:
    """迁移结果。计数按证据条目统计；列表供人工核对。"""

    entities_changed: int = 0
    entities_skipped_with_fingerprints: int = 0
    counts: dict[str, int] = field(default_factory=dict)
    relocated: list[str] = field(default_factory=list)
    revised: list[str] = field(default_factory=list)
    changed_since_capture: list[str] = field(default_factory=list)
    baseline_missing: list[str] = field(default_factory=list)
    changed_paths: list[Path] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    def count(self, key: str) -> None:
        self.counts[key] = self.counts.get(key, 0) + 1

    def to_dict(self, applied: bool) -> dict[str, object]:
        return {
            "applied": applied,
            "entities_changed": self.entities_changed,
            "entities_skipped_with_fingerprints": self.entities_skipped_with_fingerprints,
            "evidence_counts": dict(sorted(self.counts.items())),
            "relocated": self.relocated,
            "revised": self.revised,
            "changed_since_capture": self.changed_since_capture,
            "baseline_missing": self.baseline_missing,
            "changed_paths": [str(path) for path in self.changed_paths],
            "warnings": self.warnings,
        }


class _Git:
    """按需调用 git 并缓存结果；嵌套仓库按文件所在的最近 ``.git`` 归属。"""

    def __init__(self, repository: Path) -> None:
        self.repository = repository
        self._owners: dict[Path, Path | None] = {}
        self._tracked: dict[Path, set[str]] = {}
        self._base: dict[tuple[Path, date], str | None] = {}
        self._show: dict[tuple[Path, str, str], bytes | None] = {}
        self._next: dict[tuple[Path, date, str], str | None] = {}
        self._batches: dict[Path, subprocess.Popen[bytes]] = {}

    def __enter__(self) -> "_Git":
        return self

    def __exit__(self, *_: object) -> None:
        for process in self._batches.values():
            if process.stdin is not None:
                process.stdin.close()
            process.wait()
            if process.stdout is not None:
                process.stdout.close()
        self._batches.clear()

    def _run(self, owner: Path, *args: str) -> subprocess.CompletedProcess[bytes]:
        return subprocess.run(["git", "-C", str(owner), *args], capture_output=True, check=False)

    def _cat_file(self, owner: Path, spec: str) -> bytes | None:
        """经由常驻的 ``git cat-file --batch`` 读取 ``<commit>:<path>``，避免每个文件启动一次 git。"""
        process = self._batches.get(owner)
        if process is None:
            process = subprocess.Popen(
                ["git", "-C", str(owner), "cat-file", "--batch"],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
            )
            self._batches[owner] = process
        assert process.stdin is not None and process.stdout is not None
        process.stdin.write(spec.encode("utf-8") + b"\n")
        process.stdin.flush()
        header = process.stdout.readline().split()
        if len(header) != 3 or header[1] != b"blob":
            return None
        content = process.stdout.read(int(header[2]))
        process.stdout.read(1)  # 每个对象之后的换行
        return content

    def owner(self, target: Path) -> Path | None:
        directory = target.parent
        if directory not in self._owners:
            found = None
            for candidate in (directory, *directory.parents):
                if (candidate / ".git").exists():
                    found = candidate
                    break
                if candidate == self.repository:
                    break
            self._owners[directory] = found
        return self._owners[directory]

    def tracked(self, owner: Path, relative: str) -> bool:
        if owner not in self._tracked:
            result = self._run(owner, "ls-files", "-z")
            names = result.stdout.decode("utf-8", errors="surrogateescape").split("\0")
            self._tracked[owner] = {name for name in names if name}
        return relative in self._tracked[owner]

    def _content(self, owner: Path, commit: str | None, relative: str) -> bytes | None:
        if commit is None:
            return None
        key = (owner, commit, relative)
        if key not in self._show:
            self._show[key] = self._cat_file(owner, f"{commit}:{relative}")
        return self._show[key]

    def head(self, owner: Path, relative: str) -> bytes | None:
        """``HEAD`` 中的版本，用于判断工作区是否有未提交的改动。"""
        return self._content(owner, "HEAD", relative)

    def base(self, owner: Path, relative: str, updated: date) -> bytes | None:
        """``updated`` 当天结束前最后一个提交中的版本；当时不存在返回 None。"""
        key = (owner, updated)
        if key not in self._base:
            boundary = f"{updated.isoformat()} 23:59:59"
            result = self._run(owner, "rev-list", "-1", f"--before={boundary}", "HEAD")
            self._base[key] = result.stdout.decode().strip() or None
        return self._content(owner, self._base[key], relative)

    def following(self, owner: Path, relative: str, updated: date) -> bytes | None:
        """``updated`` 之后第一个改动该文件的提交中的版本；只在基线对不上时才查询。"""
        key = (owner, updated, relative)
        if key not in self._next:
            boundary = f"{updated.isoformat()} 23:59:59"
            result = self._run(owner, "rev-list", "--reverse", f"--after={boundary}", "HEAD", "--", relative)
            commits = result.stdout.decode().split()
            self._next[key] = commits[0] if commits else None
        return self._content(owner, self._next[key], relative)


Baseline = tuple[list[bytes], Callable[[], list[bytes] | None]]
"""(基线内容, 按需取 ``updated`` 之后第一个改动该文件的提交内容的函数)。"""


def _none() -> None:
    return None


def _baseline(target: Path, updated: date, git: _Git) -> Baseline | None:
    """还原证据在知识写入时的内容；无法还原时返回 None。"""
    if date.fromtimestamp(target.stat().st_mtime) <= updated:
        return normalized_lines(target.read_bytes()), _none
    owner = git.owner(target)
    if owner is None:
        return None
    relative = target.relative_to(owner).as_posix()
    if not git.tracked(owner, relative):
        return None

    def following() -> list[bytes] | None:
        content = git.following(owner, relative, updated)
        if content is not None:
            return normalized_lines(content)
        # updated 之后没有提交过这个文件，但工作区有未提交的改动：知识可能就是按这份
        # 未提交的代码写的，与“之后第一个提交”同理，当前内容也是一个可能的基线。
        head = git.head(owner, relative)
        current = normalized_lines(target.read_bytes())
        if head is not None and normalized_lines(head) != current:
            return current
        return None

    base = git.base(owner, relative, updated)
    if base is None:
        # updated 当天还没有这个文件的提交：之后第一个提交是最早可得的版本。
        earliest = following()
        return (earliest, _none) if earliest is not None else None
    return normalized_lines(base), following


def _migrate_item(
    item: str,
    current: list[bytes],
    line_range: tuple[int, int] | None,
    source_path: str,
    baseline: Baseline,
) -> tuple[str, str, str]:
    """返回 (类别, 新证据条目, 指纹)；指纹为空表示无法判断，不写入。"""
    base, following = baseline
    if line_range is None:
        value = file_fingerprint(base)
        if value == file_fingerprint(current):
            return "file_unchanged", item, value
        later_file = following()
        if later_file is not None and file_fingerprint(later_file) == file_fingerprint(current):
            return "file_ambiguous", item, ""
        return "file_changed", item, value
    start, end = line_range
    value = range_fingerprint(base, start, end)
    if value is None:
        return "range_beyond_baseline", item, ""
    if range_fingerprint(current, start, end) == value:
        return "range_unchanged", item, value
    starts = matching_starts(current, end - start + 1, value)
    if len(starts) == 1:
        found = (starts[0], starts[0] + end - start)
        return "range_relocated", relocated_item(item, source_path, found), value
    if starts:
        # 内容仍在，但有多处一致：不自动改写行号，写入指纹后由检查以提示类给出最近的位置。
        return "range_relocation_ambiguous", item, value
    later_lines = following()
    if later_lines is not None:
        later = range_fingerprint(later_lines, start, end)
        if later is not None and locate(current, start, end, later) is not None:
            return "range_ambiguous", item, ""
    return "range_changed", item, value


def _with_fingerprints(content: str, fingerprints: dict[str, str]) -> str:
    head = FRONTMATTER_END.match(content)
    if head is None:
        raise EntityError("INVALID_REQUEST: entity is missing schema-v2 frontmatter")
    line = f"{FIELD}: {render_fingerprints(fingerprints)}\n"
    return content[:head.end()] + line + content[head.end():]


def _rewrite(
    content: str,
    fields: dict[str, str],
    relative: str,
    replacements: dict[str, str],
    fingerprints: dict[str, str],
    today: date,
) -> str:
    """写入指纹行；有行号被改正时按 revise 的版本规则生成新版本。

    新版本的 Current 只替换证据条目和事件标记，旧 Current 原样进入 History。
    """
    if not replacements:
        return _with_fingerprints(content, fingerprints)
    section = CURRENT_SECTION.search(content)
    if section is None:
        raise EntityError("INVALID_REQUEST: entity is missing a Current section")
    history = _existing_history(content, fields)
    body = section.group(1)
    for old, new in replacements.items():
        body = body.replace(f"- `{old}`", f"- `{new}`", 1)
    payload = {"path": relative, "operation": OPERATION, "evidence": current_evidence_items(f"## Current\n\n{body}"),
               "fingerprints": fingerprints}
    event_id = hashlib.sha256(
        json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()[:16]
    body = EVENT.sub(f"<!-- tracebook:event:{event_id} -->", body.rstrip("\n"), count=1)
    head = content[:section.start(1)]
    head = VERSION_LINE.sub(f"version: {int(fields['version']) + 1}", head, count=1)
    head = UPDATED_LINE.sub(f"updated: {today.isoformat()}", head, count=1)
    return _with_fingerprints(head + body + "\n\n## History\n\n" + history.strip() + "\n", fingerprints)


def migrate_project(
    root: Path,
    record: ProjectRecord,
    repository: Path,
    today: date,
    *,
    apply: bool,
) -> MigrationReport:
    """为一个项目的 Current 实体补写证据指纹；``apply`` 为 False 时只计算不写入。"""
    report = MigrationReport()
    root = root.resolve()
    repository = repository.resolve()
    knowledge = root / record.relative_path / "knowledge"
    with _Git(repository) as git, file_lock(root, project_lock_name(record), operation=OPERATION):
        updates: dict[Path, str] = {}
        for page in sorted(knowledge.rglob("*.md"), key=lambda path: path.as_posix()):
            content = page.read_text(encoding="utf-8")
            fields = _entity_fields(content)
            if fields is None or fields.get("status") != "current":
                continue
            if FIELD in fields:
                report.entities_skipped_with_fingerprints += 1
                continue
            updated = _last_date(fields, "updated")
            knowledge_id = fields.get("knowledge_id", page.stem)
            fingerprints: dict[str, str] = {}
            replacements: dict[str, str] = {}
            for item in current_evidence_items(content):
                parsed = parse_file_evidence(item)
                if parsed is None:
                    continue
                source_path, line_range = parsed
                target = (repository / source_path).resolve()
                if not target.is_relative_to(repository) or not target.is_file():
                    report.count("source_unavailable")
                    continue
                current = normalized_lines(target.read_bytes())
                baseline = _baseline(target, updated, git) if updated is not None else None
                if baseline is None:
                    report.count("baseline_missing")
                    report.baseline_missing.append(f"{knowledge_id}: {item}")
                    continue
                category, new_item, value = _migrate_item(
                    item, current, line_range, source_path, baseline
                )
                report.count(category)
                if not value:
                    if category != "range_beyond_baseline":
                        report.baseline_missing.append(f"{knowledge_id}: {item}")
                    continue
                fingerprints[new_item] = value
                if new_item != item:
                    replacements[item] = new_item
                    report.relocated.append(f"{knowledge_id}: {item} -> {new_item}")
                if category in {"range_changed", "file_changed"}:
                    report.changed_since_capture.append(f"{knowledge_id}: {item}")
            if not fingerprints:
                continue
            try:
                updates[page] = _rewrite(
                    content, fields, page.relative_to(root).as_posix(), replacements, fingerprints, today
                )
            except EntityError as error:
                report.warnings.append(f"{knowledge_id}: skipped, {error}")
                continue
            report.entities_changed += 1
            if replacements:
                report.revised.append(f"{knowledge_id} v{int(fields['version']) + 1}")
        if not apply or not updates:
            return report
        log = root / record.relative_path / "logs" / f"{today:%Y-%m}.md"
        existing = log.read_text(encoding="utf-8") if log.exists() else "# Project Log\n"
        revised = "".join(f"- revise `{entry.split(' ')[0]}` {entry.split(' ')[1]} (evidence line ranges)\n"
                          for entry in report.revised)
        updates[log] = existing.rstrip() + (
            f"\n\n## {today.isoformat()} knowledge\n\n- {OPERATION}: "
            f"{report.entities_changed} entities, {len(report.relocated)} line ranges corrected\n" + revised
        )
        log.parent.mkdir(parents=True, exist_ok=True)
        snapshot_updates, pointer = prepare_project_snapshot_updates(root, record, updates, operation=OPERATION)
        commit_updates(
            root,
            project_lock_name(record),
            OPERATION,
            {**updates, **snapshot_updates},
            final_targets=(pointer,),
        )
        report.warnings.extend(prune_project_snapshots(root, record))
        report.changed_paths = sorted(updates)
    return report
