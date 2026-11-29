"""Read-only health checks for an external Tracebook knowledge root."""

from __future__ import annotations

from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
import re

from .evidence_fingerprint import (
    file_fingerprint,
    locate,
    normalized_lines,
    parse_file_evidence,
    parse_fingerprints,
    relocated_item,
)
from .knowledge_parse import (
    current_evidence_items,
    invalid_current_file_evidence,
)
from .knowledge_schema import LIFECYCLE_STATUSES
from .request_transport import suspicious_text_findings


MARKDOWN_LINK = re.compile(r"!?\[[^\]]*\]\(([^)]+)\)")
WIKILINK = re.compile(r"(!)?\[\[([^\]\n]+)\]\]")
SOURCE_PATH = re.compile(r"`([^`\n:]+):L\d+(?:-L\d+)?`")
STATUS_LINE = re.compile(r"^- ([^:]+):\s*(.+)$", re.MULTILINE)


@dataclass(frozen=True)
class ReviewCandidate:
    path: str
    knowledge_id: str
    title: str
    reason: str
    severity: str
    detail: str

    def render(self) -> str:
        return f"[{self.severity}] {self.path} ({self.knowledge_id}): {self.reason} - {self.detail}"

    def to_dict(self) -> dict[str, str]:
        return {
            "path": self.path,
            "knowledge_id": self.knowledge_id,
            "title": self.title,
            "reason": self.reason,
            "severity": self.severity,
            "detail": self.detail,
        }


@dataclass
class CheckReport:
    check_type: str
    trigger_reasons: list[str]
    broken_links: list[str]
    ambiguous_wikilinks: list[str]
    orphan_pages: list[str]
    missing_sources: list[str]
    outdated_paths: list[str]
    pending_confirmations: list[str]
    duplicate_pages: list[str]
    log_growth: list[str]
    entity_issues: list[str]
    content_integrity_issues: list[str] = field(default_factory=list)
    review_candidates: list[ReviewCandidate] = field(default_factory=list)
    pending_entities: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, object]:
        return {
            "check_type": self.check_type,
            "trigger_reasons": list(self.trigger_reasons),
            "broken_links": list(self.broken_links),
            "ambiguous_wikilinks": list(self.ambiguous_wikilinks),
            "orphan_pages": list(self.orphan_pages),
            "missing_sources": list(self.missing_sources),
            "outdated_paths": list(self.outdated_paths),
            "pending_confirmations": list(self.pending_confirmations),
            "duplicate_pages": list(self.duplicate_pages),
            "log_growth": list(self.log_growth),
            "entity_issues": list(self.entity_issues),
            "content_integrity_issues": list(self.content_integrity_issues),
            "review_candidates": [item.to_dict() for item in self.review_candidates],
            "pending_entities": list(self.pending_entities),
        }

    def to_markdown(self) -> str:
        """持久化到健康日志的 Markdown 视图。

        复查候选与健康页同一口径：强信号逐条列出，提示类只写一行按 reason 的计数。
        提示类逐条明细每次检查都大致相同，逐条追加会让日志每条约 40 KB、按检查次数
        线性增长；完整列表由带 ``--source-root``、不带 ``--changed`` 的 check 返回。
        """
        review_lines = [
            *(candidate.render() for candidate in self.review_candidates if candidate.severity == "strong"),
            *advisory_summary(self.review_candidates),
        ]
        sections = [
            ("Check Type", [self.check_type]),
            ("Trigger Reason", self.trigger_reasons),
            ("Broken Links", self.broken_links),
            ("Ambiguous Wikilinks", self.ambiguous_wikilinks),
            ("Orphan Pages", self.orphan_pages),
            ("Missing Sources", self.missing_sources),
            ("Outdated Source Map Paths", self.outdated_paths),
            ("Pending Confirmations", self.pending_confirmations),
            ("Duplicate Pages", self.duplicate_pages),
            ("Log Growth", self.log_growth),
            ("Schema-v2 Entity Integrity", self.entity_issues),
            ("Text Encoding Integrity", self.content_integrity_issues),
            ("Review Candidates", review_lines),
            ("Pending Entities", list(pending_entities_summary(self.pending_entities))),
        ]
        lines = ["## Knowledge Health Check", ""]
        for heading, values in sections:
            lines.extend([f"### {heading}", ""])
            lines.extend(f"- {value}" for value in values) if values else lines.append("- None")
            lines.append("")
        return "\n".join(lines)


@dataclass
class DeepAuditReport:
    fact_candidates: list[str]
    missing_source_paths: list[str]
    root_cause_candidates: list[str]
    status_log_drift: list[str]

    def to_dict(self) -> dict[str, list[str]]:
        return {
            "fact_candidates": list(self.fact_candidates),
            "missing_source_paths": list(self.missing_source_paths),
            "root_cause_candidates": list(self.root_cause_candidates),
            "status_log_drift": list(self.status_log_drift),
        }

    def to_markdown(self) -> str:
        sections = [
            ("Fact Candidates", self.fact_candidates),
            ("Missing Source Paths", self.missing_source_paths),
            ("Root-Cause Candidates", self.root_cause_candidates),
            ("Status Log Drift", self.status_log_drift),
        ]
        lines = ["## Deep Knowledge Audit", ""]
        for heading, values in sections:
            lines.extend([f"### {heading}", ""])
            lines.extend(f"- {value}" for value in values) if values else lines.append("- None")
            lines.append("")
        lines.extend(["### Need Human Review", "", "- Review every candidate against its evidence; this report does not assert business truth.", ""])
        return "\n".join(lines)


def advisory_summary(candidates: Sequence[ReviewCandidate]) -> tuple[str, ...]:
    """把提示类复查候选汇总成一行计数，供健康页与健康日志共用。

    提示类候选（如 evidence_line_shifted、system_relation_candidate）只能提示复查，
    逐条写入会让健康页和日志被长期累积的条目占满。这里只保留按 reason 的计数。
    提示文字优先引导按页查看（`check --changed <知识页>` 只返回该页的候选）；全项目
    逐条明细由带 `--source-root`、不带 `--changed` 的 check 返回，大项目可达数百 KB，
    因此注明其规模。健康页把这一行记为 Advisory，不参与风险等级判定。
    """
    counts = Counter(candidate.reason for candidate in candidates if candidate.severity != "strong")
    if not counts:
        return ()
    summary = ", ".join(f"{reason} {count}" for reason, count in sorted(counts.items()))
    return (
        f"advisory review candidates: {summary}; "
        "run check --source-root with --changed <knowledge page> for one page's list; "
        "without --changed it lists every candidate and can be large",
    )


def pending_entities_summary(entities: Sequence[str]) -> tuple[str, ...]:
    """把 ``status: pending`` 实体汇总成一行计数，供健康页与健康日志共用。

    pending 是生命周期规则要求的正式状态（未获批的方案、已确认存在但未解决的风险），
    不是知识缺陷：健康页记为 Advisory，不参与风险等级，也不计入 Pending Confirmations。
    """
    if not entities:
        return ()
    return (
        f"pending entities: {len(entities)}; "
        "list them with context-read-path --status pending",
    )


def _relative(root: Path, path: Path) -> str:
    return path.relative_to(root).as_posix()


def _status_values(root: Path) -> dict[str, str]:
    path = root / "00-global" / "health" / "health-status.md"
    if not path.exists():
        return {}
    return dict(STATUS_LINE.findall(path.read_text(encoding="utf-8")))


def _number(values: dict[str, str], key: str) -> int:
    try:
        return int(values.get(key, "0"))
    except ValueError:
        return 0


def _last_date(values: dict[str, str], key: str) -> date | None:
    try:
        return date.fromisoformat(values[key])
    except (KeyError, ValueError):
        return None


def _trigger(
    values: dict[str, str], changed_paths: list[Path], now: date
) -> tuple[str, list[str]]:
    names = {path.name for path in changed_paths}
    deep_reasons: list[str] = []
    last_deep = _last_date(values, "Last Deep Check")
    if last_deep and (now - last_deep).days > 30:
        deep_reasons.append("More than 30 days since the last Deep check")
    for path in changed_paths:
        if path.name in {"business-rules.md", "source-map.md", "api.md", "database.md"} and path.exists():
            if len(path.read_text(encoding="utf-8").splitlines()) > 300:
                deep_reasons.append(f"{path.name} exceeds 300 lines")
    if deep_reasons:
        return "Deep", deep_reasons

    regular_reasons: list[str] = []
    last_regular = _last_date(values, "Last Regular Check")
    if last_regular and (now - last_regular).days > 7:
        regular_reasons.append("More than 7 days since the last Regular check")
    thresholds = (
        ("Changes Since Last Regular Check", 10),
        ("New Pages Since Last Regular Check", 5),
        ("Pending Confirmations", 10),
        ("Missing Sources", 10),
    )
    for key, threshold in thresholds:
        if _number(values, key) >= threshold:
            regular_reasons.append(f"{key} >= {threshold}")
    if regular_reasons:
        return "Regular", regular_reasons

    if changed_paths:
        return "Light", ["Knowledge files changed"]
    return "Local", ["No Light, Regular, or Deep trigger"]


# 跑完 Regular 全部检查的级别：Deep 只是额外要求一次 audit，检查项本身不少于 Regular。
REGULAR_COVERAGE = frozenset({"Regular", "Deep"})


def _markdown_files(project_dir: Path) -> list[Path]:
    return sorted(project_dir.rglob("*.md"))


PageContents = dict[Path, str]


# check 自己写的健康日志目录。日志逐次追加检查报告，不是知识页；扫描它只会重复检查
# 已报告过的内容，且成本随检查次数线性增长（实测一个项目 54 MB，占页面字节 92%）。
HEALTH_LOG_DIRECTORY = "health-logs"


def _load_page_contents(project_dir: Path) -> PageContents:
    """读取待检查的页面，跳过 ``health-logs/``；Deep Audit 的 _deep_pages 同样排除它。"""
    return {
        page: page.read_text(encoding="utf-8")
        for page in _markdown_files(project_dir)
        if HEALTH_LOG_DIRECTORY not in page.relative_to(project_dir).parts
    }


def _content_integrity_issues(root: Path, pages: PageContents) -> list[str]:
    issues: list[str] = []
    for page, content in pages.items():
        for line_number, line in enumerate(content.splitlines(), start=1):
            for finding in suspicious_text_findings(line):
                detail = finding.split(": ", 1)[-1]
                issues.append(f"{_relative(root, page)}:L{line_number}: {detail}")
    return sorted(set(issues))

def _broken_links(root: Path, pages: PageContents) -> list[str]:
    broken: list[str] = []
    for page, content in pages.items():
        for target in MARKDOWN_LINK.findall(content):
            target = target.strip().split("#", 1)[0]
            if not target or "://" in target or target.startswith("mailto:"):
                continue
            if not (page.parent / target).resolve().exists():
                broken.append(f"{_relative(root, page)} -> {target}")
    return sorted(set(broken))

def _wikilink_target(raw_target: str) -> str:
    return raw_target.split("|", 1)[0].split("#", 1)[0].strip()


def _is_inside_root(root: Path, path: Path) -> bool:
    try:
        path.relative_to(root)
    except ValueError:
        return False
    return True


def _wikilink_matches(
    root: Path,
    project_dir: Path,
    page: Path,
    target: str,
    pages: PageContents,
) -> list[Path]:
    target_path = Path(target)
    has_separator = "/" in target or "\\" in target
    is_markdown = target_path.suffix.lower() in {"", ".md"}
    if is_markdown and not has_separator:
        stem = target_path.stem.casefold()
        return [candidate for candidate in pages if candidate.stem.casefold() == stem]

    candidates = [target_path]
    if is_markdown and not target_path.suffix:
        candidates.append(target_path.with_suffix(".md"))

    matches: set[Path] = set()
    for directory in (page.parent, project_dir, root):
        for candidate in candidates:
            resolved = (directory / candidate).resolve()
            if _is_inside_root(root, resolved) and resolved.is_file():
                matches.add(resolved)
    return sorted(matches)


FENCED_CODE = re.compile(r"(?ms)^ {0,3}(`{3,}|~{3,})[^\n]*\n.*?(?:^ {0,3}\1[ \t]*$|\Z)")
INLINE_CODE = re.compile(r"(`+)(?!`)[^\n]+?(?<!`)\1(?!`)")


def _without_code(content: str) -> str:
    """去掉围栏代码块与行内代码：其中的 `[[...]]` 是字面文本（如接口返回的 `[[order_id]]`），
    Markdown 与 Obsidian 都不把它渲染成链接。行内代码只在单行内配对，未闭合的反引号
    不会吞掉其后真实的链接。"""
    return INLINE_CODE.sub("", FENCED_CODE.sub("", content))


def _without_entity_history(content: str) -> str:
    """schema-v2 实体去掉 ``## History`` 及其后内容：History 不可修订，其中的断链
    无法清除；证据复查同样只看 Current。非实体页面原样返回。"""
    if _entity_fields(content) is None:
        return content
    return content.split("\n## History\n", 1)[0]


def _is_generated_health_page(page: Path) -> bool:
    """健康页由 check 生成，会原样抄录问题清单；扫描它会把抄录的 `-> [[x]]` 再报成
    新的断链，问题因此永远无法清除。健康日志在读取页面时已整体跳过。"""
    return page.name == "health-status.md"


def _broken_wikilinks(
    root: Path, project_dir: Path, pages: PageContents
) -> tuple[list[str], list[str]]:
    broken: list[str] = []
    ambiguous: list[str] = []
    for page, content in pages.items():
        if _is_generated_health_page(page):
            continue
        scanned = _without_code(_without_entity_history(content))
        for embedded, raw_target in WIKILINK.findall(scanned):
            target = _wikilink_target(raw_target)
            if not target:
                continue
            matches = _wikilink_matches(root, project_dir, page, target, pages)
            link = f"{embedded}[[{raw_target}]]"
            if not matches:
                broken.append(f"{_relative(root, page)} -> {link}")
            elif len(matches) > 1 and "/" not in target and "\\" not in target:
                ambiguous.append(
                    f"{_relative(root, page)} -> {link} matches {len(matches)} pages"
                )
    return sorted(set(broken)), sorted(set(ambiguous))

def _orphan_pages(
    root: Path,
    project_dir: Path,
    changed_paths: list[Path],
    pages: PageContents,
) -> list[str]:
    all_text = "\n".join(pages.values())
    exempt = {"index.md", "project-status.md", "source-map.md"}
    orphans: list[str] = []
    for page in changed_paths:
        if (
            page.name in exempt
            or "logs" in page.relative_to(project_dir).parts
            or not page.exists()
            or page.suffix != ".md"
        ):
            continue
        relative_to_project = page.relative_to(project_dir).as_posix()
        if relative_to_project not in all_text:
            orphans.append(_relative(root, page))
    return sorted(set(orphans))

def _missing_sources(
    root: Path, project_dir: Path, changed_paths: list[Path], pages: PageContents
) -> list[str]:
    missing: list[str] = []
    exempt = {"index.md", "project-status.md", "source-map.md"}
    for page in changed_paths:
        if (
            page.name in exempt
            or "logs" in page.relative_to(project_dir).parts
            or not page.exists()
            or page.suffix != ".md"
        ):
            continue
        content = pages.get(page)
        if content is None:
            content = page.read_text(encoding="utf-8")
        body = [line for line in content.splitlines() if line.strip() and not line.startswith("#")]
        has_source = _has_evidence(content)
        is_pending = PENDING_STATUS.search(content) is not None
        if body and not has_source and not is_pending:
            missing.append(_relative(root, page))
    return sorted(set(missing))

def _outdated_paths(
    root: Path, pages: PageContents, source_root: Path | None
) -> list[str]:
    if source_root is None:
        return []
    outdated: list[str] = []
    for source_map, content in pages.items():
        if not source_map.name.startswith("source-map"):
            continue
        for source_path in SOURCE_PATH.findall(content):
            if not (source_root / source_path).is_file():
                outdated.append(f"{_relative(root, source_map)} -> {source_path}")
    return sorted(set(outdated))

def _pending_confirmations(root: Path, pages: PageContents) -> list[str]:
    """非实体页面中单独成行的 Pending 标记：正文里尚未确认的事实。

    schema-v2 实体的生命周期由 frontmatter ``status`` 表达，由 ``_pending_entities`` 统计。
    """
    pending: list[str] = []
    for page, content in pages.items():
        if _entity_fields(content) is not None:
            continue
        for number, line in enumerate(content.splitlines(), 1):
            if PENDING_STATUS.fullmatch(line):
                pending.append(f"{_relative(root, page)}:L{number}")
    return pending

def _pending_entities(root: Path, pages: PageContents) -> list[str]:
    """``status: pending`` 的 schema-v2 实体页面。"""
    return sorted(
        _relative(root, page)
        for page, content in pages.items()
        if (_entity_fields(content) or {}).get("status") == "pending"
    )


def _duplicate_pages(root: Path, pages: PageContents) -> list[str]:
    fingerprints: dict[str, Path] = {}
    duplicates: list[str] = []
    for page, content in pages.items():
        relative = page.relative_to(root)
        if page.name in {"index.md", "project-status.md"} or "logs" in relative.parts:
            continue
        lines = [
            line.strip().casefold()
            for line in content.splitlines()
            if line.strip() and not line.startswith("#") and line.strip() != "---"
        ]
        fingerprint = "\n".join(lines)
        if not fingerprint:
            continue
        first = fingerprints.get(fingerprint)
        if first is None:
            fingerprints[fingerprint] = page
        else:
            duplicates.append(f"{_relative(root, first)} <-> {_relative(root, page)}")
    return sorted(duplicates)


ENTITY_FRONTMATTER = re.compile(r"\A---\n(.*?)\n---\n", re.DOTALL)
ENTITY_HISTORY_VERSION = re.compile(r"(?m)^### Version (\d+) — (\d{4}-\d{2}-\d{2})$")
ENTITY_EVENT = re.compile(r"<!-- tracebook:event:[0-9a-f]{16} -->")
ENTITY_SLUG = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*\Z")


def _entity_fields(content: str) -> dict[str, str] | None:
    match = ENTITY_FRONTMATTER.match(content)
    if match is None:
        return None
    values: dict[str, str] = {}
    for line in match.group(1).splitlines():
        key, separator, value = line.partition(":")
        if separator:
            values[key.strip()] = value.strip()
    return values if values.get("schema_version") == "2" else None


def _index_entry_issues(root: Path, pages: PageContents) -> list[str]:
    """Report missing, stale, or repeated authority links in generated indexes.

    A revise may change an entity's title, and an index keyed on the rendered
    `- [title](link)` line accumulated one entry per title. The result counts a
    single entity several times under names its authority page no longer carries.
    `_duplicate_pages` cannot see this: it skips `index.md` by design.

    Reported for existing knowledge roots, which are never rewritten
    automatically, so the duplicates a past release introduced stay visible until
    the next write to that entity converges them.
    """
    issues: list[str] = []
    for page, content in pages.items():
        if page.name != "index.md":
            continue
        knowledge_root = (page.parent / "knowledge").resolve()
        authorities = {
            candidate: fields
            for candidate, candidate_content in pages.items()
            if candidate.is_relative_to(knowledge_root)
            and (fields := _entity_fields(candidate_content)) is not None
        }
        if not authorities:
            continue
        counts: dict[Path, tuple[str, int]] = {}
        for line in content.splitlines():
            if not line.startswith("- ["):
                continue
            match = re.fullmatch(r"- \[(.*)\]\(([^)]+)\)\s*", line)
            if match is None:
                continue
            rendered_title = match.group(1)
            link = match.group(2).strip().split("#", 1)[0]
            if not link.endswith(".md") or "://" in link:
                continue
            target = (page.parent / link).resolve()
            fields = authorities.get(target)
            if fields is None:
                continue
            first_link, count = counts.get(target, (link, 0))
            counts[target] = (first_link, count + 1)
            authority_title = fields.get("title", "")
            if authority_title and rendered_title != authority_title:
                issues.append(
                    f"{_relative(root, page)}: index title `{rendered_title}` for "
                    f"{link} does not match authority title `{authority_title}`"
                )
        for _, (link, count) in sorted(
            counts.items(), key=lambda item: item[0].as_posix()
        ):
            if count > 1:
                issues.append(
                    f"{_relative(root, page)}: {count} entries link {link}; "
                    "one entity is listed several times, likely under stale titles"
                )
        for authority in sorted(set(authorities) - set(counts)):
            link = authority.relative_to(page.parent).as_posix()
            issues.append(
                f"{_relative(root, page)}: authority {link} is missing from the index"
            )
    return issues


def _schema_v2_entity_issues(root: Path, pages: PageContents) -> list[str]:
    issues: list[str] = []
    authorities: dict[tuple[str, str, str, str], Path] = {}
    entities: dict[tuple[str, str, str, str], tuple[Path, dict[str, str], str]] = {}
    for page, content in pages.items():
        fields = _entity_fields(content)
        if fields is None:
            continue
        relative = _relative(root, page)
        required = ("type", "scope", "project", "knowledge_id", "status", "version", "created", "updated")
        missing = [field for field in required if not fields.get(field)]
        knowledge_id = fields.get("knowledge_id", "")
        if missing or ENTITY_SLUG.fullmatch(knowledge_id) is None:
            issues.append(f"{relative}: invalid schema-v2 frontmatter")
            continue
        status = fields["status"]
        if status not in LIFECYCLE_STATUSES:
            issues.append(
                f"{relative}: unsupported lifecycle status `{status}`"
            )
        try:
            version = int(fields["version"])
        except ValueError:
            issues.append(f"{relative}: version is invalid")
            continue
        history = [int(value) for value, _ in ENTITY_HISTORY_VERSION.findall(content)]
        if version < 1 or sorted(history, reverse=True) != list(range(version - 1, 0, -1)):
            issues.append(f"{relative}: version history is not contiguous")
        if not ENTITY_EVENT.findall(content):
            issues.append(f"{relative}: entity has no event marker")
        if fields.get("status") == "current" and not _has_evidence(content):
            issues.append(f"{relative}: Current entity has no evidence")
        invalid_evidence = invalid_current_file_evidence(content)
        if invalid_evidence:
            issues.append(
                f"{relative}: invalid Current file evidence: "
                + ", ".join(sorted(invalid_evidence))
            )
        # Project paths include kind, while domain and pattern paths are flat by
        # knowledge_id. Health identity must match that storage contract or a
        # valid cross-kind domain replacement is reported missing.
        collection_kind = fields["type"] if fields["scope"] == "project" else ""
        key = (fields["scope"], fields["project"], collection_kind, knowledge_id)
        if key in authorities:
            issues.append(f"{_relative(root, authorities[key])} <-> {relative}: duplicate authority")
        else:
            authorities[key] = page
            entities[key] = (page, fields, content)
    for key, (page, fields, _) in entities.items():
        replacement = fields.get("replacement_knowledge_id", "null")
        if fields.get("status") == "superseded":
            replacement_key = (key[0], key[1], key[2], replacement)
            replacement_entity = entities.get(replacement_key)
            if replacement == key[3] or replacement_entity is None:
                issues.append(f"{_relative(root, page)}: replacement is missing or self-referential")
            elif replacement_entity[1].get("status") != "current":
                issues.append(f"{_relative(root, page)}: replacement is not Current")
        elif replacement != "null":
            issues.append(f"{_relative(root, page)}: non-Superseded entity has a replacement")
    return sorted(set(issues))

def _review_candidates(
    root: Path,
    pages: PageContents,
    now: date,
    source_root: Path | None,
    review_after_days: int | None,
) -> list[ReviewCandidate]:
    """按证据现状列出需要复查的 Current 知识。

    证据是否过期按内容指纹判断（见 ``evidence_fingerprint``），不看文件修改时间：

    - 强信号：证据文件缺失（source_missing）、路径越出源码根（source_outside_root）、
      行号超出文件末尾且内容找不到（evidence_line_out_of_range）、
      引用行的内容已经变化（evidence_content_changed）。
    - 提示类：引用内容还在但换了位置（evidence_line_shifted，附新行号）、
      不带行号的证据文件内容变化（source_content_changed）、
      证据没有写入时的指纹而无法判断（evidence_baseline_missing）。
    """
    if review_after_days is not None and review_after_days <= 0:
        raise ValueError("INVALID_REQUEST: review_after_days must be positive")
    candidates: list[ReviewCandidate] = []
    resolved_source_root = source_root.resolve() if source_root is not None else None
    # 同一源文件常被多条知识引用（实测最多 52 条），一次检查内每个文件只读一次。
    file_lines: dict[Path, list[bytes]] = {}
    for page, content in pages.items():
        fields = _entity_fields(content)
        if fields is None or fields.get("status") != "current":
            continue
        relative = _relative(root, page)
        knowledge_id = fields.get("knowledge_id", "")
        title = fields.get("title", knowledge_id)
        updated = _last_date(fields, "updated")
        if resolved_source_root is not None:
            findings = _evidence_findings(
                current_evidence_items(content),
                parse_fingerprints(fields),
                resolved_source_root,
                file_lines,
            )
            for reason, severity, prefix in _EVIDENCE_REASONS:
                if findings.get(reason):
                    candidates.append(ReviewCandidate(
                        relative, knowledge_id, title, reason, severity,
                        prefix + ", ".join(sorted(findings[reason])),
                    ))
        if review_after_days is not None and updated is not None:
            age = (now - updated).days
            if age > review_after_days:
                candidates.append(ReviewCandidate(
                    relative, knowledge_id, title, "review_age_exceeded", "advisory",
                    f"{age} days since last update (threshold {review_after_days})",
                ))
    return sorted(candidates, key=lambda item: (item.path, item.reason))


_EVIDENCE_REASONS = (
    ("evidence_line_out_of_range", "strong", "cited line beyond end of file: "),
    ("evidence_content_changed", "strong", "cited lines changed since capture: "),
    ("source_missing", "strong", "evidence file(s) not found: "),
    ("source_outside_root", "strong", "evidence path resolves outside source root: "),
    ("evidence_line_shifted", "advisory", "cited lines unchanged but moved: "),
    ("source_content_changed", "advisory", "evidence file changed since capture: "),
    ("evidence_baseline_missing", "advisory", "no capture-time fingerprint to compare: "),
)


def _evidence_findings(
    items: Sequence[str],
    fingerprints: dict[str, str],
    source_root: Path,
    file_lines: dict[Path, list[bytes]],
) -> dict[str, list[str]]:
    """逐条比对一个实体的 Current 文件证据，按 reason 归类。

    同一路径的多条证据各自判断；路径缺失或越界按文件只报一次。
    """
    findings: dict[str, list[str]] = {}
    reported_paths: set[tuple[str, str]] = set()

    def add(reason: str, value: str) -> None:
        if (reason, value) not in reported_paths:
            reported_paths.add((reason, value))
            findings.setdefault(reason, []).append(value)

    for item in items:
        parsed = parse_file_evidence(item)
        if parsed is None:
            continue
        source_path, line_range = parsed
        target = (source_root / source_path).resolve()
        if not target.is_relative_to(source_root):
            add("source_outside_root", source_path)
            continue
        if not target.is_file():
            add("source_missing", source_path)
            continue
        if target not in file_lines:
            file_lines[target] = normalized_lines(target.read_bytes())
        lines = file_lines[target]
        expected = fingerprints.get(item)
        if line_range is None:
            if expected is None:
                add("evidence_baseline_missing", item)
            elif file_fingerprint(lines) != expected:
                add("source_content_changed", item)
            continue
        start, end = line_range
        found = locate(lines, start, end, expected) if expected is not None else None
        if found == (start, end):
            continue
        if found is not None:
            add("evidence_line_shifted", f"{item} -> {relocated_item(item, source_path, found)}")
        elif end > len(lines):
            add("evidence_line_out_of_range", f"{source_path}:L{end} (file has {len(lines)} lines)")
        elif expected is None:
            add("evidence_baseline_missing", item)
        else:
            add("evidence_content_changed", item)
    return findings


def _log_growth(root: Path, pages: PageContents) -> list[str]:
    growth: list[str] = []
    for log, content in pages.items():
        if "logs" not in log.relative_to(root).parts:
            continue
        lines = len(content.splitlines())
        if lines > 300:
            growth.append(f"{_relative(root, log)}: {lines} lines")
    return growth

FACT_MARKER = re.compile(r"\b\d+(?:\.\d+)?\b|\b[A-Z][A-Z0-9_]{2,}\b")


EVIDENCE_HEADING = re.compile(r"^\s*(?:evidence|sources?):\s*$", re.IGNORECASE)
EVIDENCE_ITEM = re.compile(r"^[-*+]\s+\S")
ATX_HEADING = re.compile(r"^ {0,3}#{1,6}(?:[ \t]+|$)")
LEVEL_TWO_HEADING = re.compile(r"^ {0,3}##(?:[ \t]+|$)")
PENDING_STATUS = re.compile(
    r"^[ \t]*(?:status:[ \t]*)?pending[ \t]*$",
    re.IGNORECASE | re.MULTILINE,
)


def _has_evidence(content: str) -> bool:
    lines = content.splitlines()
    for index, line in enumerate(lines):
        if not EVIDENCE_HEADING.fullmatch(line):
            continue
        for candidate in lines[index + 1:]:
            stripped = candidate.strip()
            if not stripped:
                continue
            if stripped.startswith("#"):
                break
            if EVIDENCE_ITEM.match(stripped):
                return True
    return False

DEEP_EXCLUDED_PAGES = {"index.md", "project-status.md", "health-status.md"}
DEEP_EXCLUDED_DIRECTORIES = {"archive", HEALTH_LOG_DIRECTORY, "logs"}


def _deep_pages(scope_dir: Path) -> list[Path]:
    pages: list[Path] = []
    for page in _markdown_files(scope_dir):
        relative = page.relative_to(scope_dir)
        if page.name in DEEP_EXCLUDED_PAGES:
            continue
        if DEEP_EXCLUDED_DIRECTORIES.intersection(relative.parts):
            continue
        pages.append(page)
    return pages


def _entry_sections(content: str) -> list[list[tuple[int, str]]]:
    sections: list[list[tuple[int, str]]] = []
    current: list[tuple[int, str]] = []
    in_frontmatter = content.startswith("---\n")
    for number, line in enumerate(content.splitlines(), 1):
        if in_frontmatter:
            if number > 1 and line.strip() == "---":
                in_frontmatter = False
            continue
        if LEVEL_TWO_HEADING.match(line) and current:
            sections.append(current)
            current = []
        current.append((number, line))
    if current:
        sections.append(current)
    return sections


def _audit_sections(content: str, fields: dict[str, str] | None) -> list[list[tuple[int, str]]]:
    """Deep Audit 的复查范围：每段是一个条目的 (原页行号, 行文本)。

    schema-v2 实体只审 status 为 current 的 ``## Current`` 段，并把整段当作一个条目。
    History 是已被替换的旧结论，deprecated / superseded / pending 实体也不是现行知识，
    复查它们只会产生无法处理的候选（实测占事实与根因候选的 75%）；Current 里用户自写的
    ``##`` 小标题也不应把结论与段尾的 Evidence 切成互不相干的条目。其他页面仍按 ``##`` 分条目。
    """
    if fields is None:
        return _entry_sections(content)
    if fields.get("status") != "current":
        return []
    lines = content.splitlines()
    if "## Current" not in lines:
        return []
    start = lines.index("## Current")
    end = next(
        (index for index in range(start + 1, len(lines)) if lines[index] == "## History"),
        len(lines),
    )
    return [[(index + 1, lines[index]) for index in range(start, end)]]


def _fact_candidates(relative: str, sections: list[list[tuple[int, str]]]) -> list[str]:
    candidates: list[str] = []
    for section in sections:
        section_content = "\n".join(line for _, line in section)
        if _has_evidence(section_content) or PENDING_STATUS.search(section_content):
            continue
        for number, line in section:
            if ATX_HEADING.match(line) or not line.strip() or line.lower().startswith(("status:", "source:", "evidence:")):
                continue
            if FACT_MARKER.search(line):
                candidates.append(f"{relative}:L{number}: factual claim requires evidence review")
    return candidates


def _missing_audit_sources(relative: str, content: str, source_root: Path) -> list[str]:
    missing: list[str] = []
    for source_path in SOURCE_PATH.findall(content):
        if not (source_root / source_path).is_file():
            missing.append(f"{relative} -> {source_path}")
    return missing


def _root_cause_candidates(relative: str, sections: list[list[tuple[int, str]]]) -> list[str]:
    return [
        f"{relative}:L{number}: root-cause claim requires human review"
        for section in sections
        for number, line in section
        if "root cause" in line.lower() or "根因" in line
    ]


def _status_log_drift(root: Path, project_dir: Path) -> list[str]:
    status = project_dir / "project-status.md"
    logs = project_dir / "logs"
    if not status.exists() or not logs.exists():
        return []
    return [
        f"{_relative(root, status)} is older than {_relative(project_dir, log)}"
        for log in sorted(logs.glob("*.md"))
        if log.stat().st_mtime > status.stat().st_mtime
    ]


def run_deep_audit(root: Path, project_dir: Path, source_root: Path | None = None) -> DeepAuditReport:
    """Generate evidence-review candidates without asserting business truth.

    schema-v2 实体的缺失证据不在这里报：audit 会同时跑一次完整 check，其 ``source_missing``
    只看 current 实体的 Current 证据，与这里重复报会让同一问题在健康页出现两次。
    这里的 ``missing_source_paths`` 只覆盖没有 schema-v2 frontmatter 的页面。
    """
    root = root.resolve()
    project_dir = project_dir.resolve()
    source = source_root.resolve() if source_root is not None else None
    facts: list[str] = []
    missing: list[str] = []
    causes: list[str] = []
    for page in _deep_pages(project_dir):
        # Reuse this page across the analyses without retaining the whole tree.
        content = page.read_text(encoding="utf-8")
        relative = _relative(root, page)
        fields = _entity_fields(content)
        sections = _audit_sections(content, fields)
        facts.extend(_fact_candidates(relative, sections))
        if source is not None and fields is None:
            missing.extend(_missing_audit_sources(relative, content, source))
        causes.extend(_root_cause_candidates(relative, sections))
    return DeepAuditReport(
        fact_candidates=facts,
        missing_source_paths=(
            sorted(set(missing)) if source is not None
            else ["Source root was not provided for Deep Audit"]
        ),
        root_cause_candidates=causes,
        status_log_drift=_status_log_drift(root, project_dir),
    )
def run_check(
    root: Path,
    project_dir: Path,
    changed_paths: list[Path],
    now: date,
    source_root: Path | None = None,
    *,
    trigger: tuple[str, list[str]] | None = None,
    review_after_days: int | None = None,
) -> CheckReport:
    """Inspect external knowledge without writing to the knowledge root.

    When ``trigger`` is provided the caller has already resolved the check
    type from the authoritative (scoped) state; otherwise it is derived from
    the global aggregate page. Either way the type is computed once and gates
    the Regular-only checks in a single page-tree pass.
    """
    root = root.resolve()
    project_dir = project_dir.resolve()
    changed = [path.resolve() for path in changed_paths]
    source = source_root.resolve() if source_root is not None else None
    check_type, trigger_reasons = trigger if trigger is not None else _trigger(_status_values(root), changed, now)
    return _check_pages(
        root, project_dir, changed, now, source, _load_page_contents(project_dir),
        (check_type, trigger_reasons), review_after_days,
    )


def _check_pages(
    root: Path,
    project_dir: Path,
    changed: list[Path],
    now: date,
    source: Path | None,
    pages: PageContents,
    trigger: tuple[str, list[str]],
    review_after_days: int | None,
) -> CheckReport:
    """Check already-read pages using resolved paths and the selected trigger."""
    check_type, trigger_reasons = trigger
    broken_wikilinks, ambiguous_wikilinks = _broken_wikilinks(
        root, project_dir, pages
    )
    return CheckReport(
        check_type=check_type,
        trigger_reasons=trigger_reasons,
        broken_links=sorted(set(_broken_links(root, pages) + broken_wikilinks)),
        ambiguous_wikilinks=ambiguous_wikilinks,
        orphan_pages=_orphan_pages(root, project_dir, changed, pages),
        missing_sources=_missing_sources(root, project_dir, changed, pages),
        outdated_paths=_outdated_paths(root, pages, source),
        pending_confirmations=_pending_confirmations(root, pages),
        duplicate_pages=_duplicate_pages(root, pages) if check_type in REGULAR_COVERAGE else [],
        log_growth=_log_growth(root, pages) if check_type in REGULAR_COVERAGE else [],
        entity_issues=sorted(
            _schema_v2_entity_issues(root, pages) + _index_entry_issues(root, pages)
        ),
        content_integrity_issues=_content_integrity_issues(root, pages),
        review_candidates=_review_candidates(root, pages, now, source, review_after_days),
        pending_entities=_pending_entities(root, pages),
    )
