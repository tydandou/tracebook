"""证据内容指纹：判断知识引用的代码是否真的变了，而不是看文件修改时间。

修改时间（mtime）在 git checkout、pull、clone 时会被刷新而内容不变；实测 1145 条
按 mtime 提示的证据中，约六成是内容没变或改动不在引用行内。这里在写入时记录引用
内容的指纹，检查时按内容比对：

- 带行号的证据 ``path:Lx-Ly`` 记录引用行的指纹；原位置一致即为有效，内容在文件
  别处唯一或就近找到时报告新行号，找不到才说明引用内容变了。
- 不带行号的文件证据记录整个文件的指纹，只能判断文件是否变化。

指纹按字节计算，不依赖源码编码；比较前去掉行尾空白与 ``\\r``，换行风格变化不算改动。
指纹存放在实体 frontmatter 的 ``evidence_fingerprints`` 一行 JSON 中，键是 Current
证据条目的原文（去掉首尾空白）。
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
import hashlib
import json
from pathlib import Path
import unicodedata

from .knowledge_parse import LINE_RANGE, stored_evidence_path


FIELD = "evidence_fingerprints"
_DIGEST_LENGTH = 16
_FIRST_LINE_LENGTH = 8


def normalized_lines(data: bytes) -> list[bytes]:
    """按编辑器口径拆行：末尾换行不产生空行，行尾空白与 ``\\r`` 不参与比较。

    行数与健康检查的行号越界判断一致：末尾无换行的最后一行也算一行。
    """
    if not data:
        return []
    lines = data.split(b"\n")
    if data.endswith(b"\n"):
        lines.pop()
    return [line.rstrip(b" \t\r") for line in lines]


def _digest(lines: Sequence[bytes], length: int) -> str:
    return hashlib.sha256(b"\n".join(lines)).hexdigest()[:length]


def range_fingerprint(lines: Sequence[bytes], start: int, end: int) -> str | None:
    """引用行段的指纹：``<内容 16 位>.<首行 8 位>``；行段超出文件时返回 None。

    首行指纹用于重新定位时先按首行筛选候选位置，避免对整个文件逐窗口计算哈希。
    """
    if start < 1 or end < start or end > len(lines):
        return None
    cited = lines[start - 1:end]
    return f"{_digest(cited, _DIGEST_LENGTH)}.{_digest(cited[:1], _FIRST_LINE_LENGTH)}"


def file_fingerprint(lines: Sequence[bytes]) -> str:
    """不带行号的文件证据：整个文件的指纹。"""
    return _digest(lines, _DIGEST_LENGTH)


def matching_starts(lines: Sequence[bytes], count: int, expected: str) -> list[int]:
    """文件中与指纹一致、长度为 ``count`` 的所有行段的起始行号（从 1 开始）。

    只对首行指纹相同的位置计算整段指纹，代价与文件行数成正比。
    """
    _, separator, first = expected.partition(".")
    if not separator:
        return []
    starts: list[int] = []
    for index in range(len(lines) - count + 1):
        if _digest(lines[index:index + 1], _FIRST_LINE_LENGTH) != first:
            continue
        if range_fingerprint(lines, index + 1, index + count) == expected:
            starts.append(index + 1)
    return starts


def locate(lines: Sequence[bytes], start: int, end: int, expected: str) -> tuple[int, int] | None:
    """在文件中找与指纹一致的行段，返回离原位置最近的一处；找不到返回 None。

    原位置一致时直接返回原行段。有多处一致时取最近的一处，只作为提示给出的新行号。
    """
    if range_fingerprint(lines, start, end) == expected:
        return start, end
    count = end - start + 1
    starts = matching_starts(lines, count, expected)
    if not starts:
        return None
    best = min(starts, key=lambda position: (abs(position - start), position))
    return best, best + count - 1


def parse_file_evidence(item: str) -> tuple[str, tuple[int, int] | None] | None:
    """解析一条本地文件证据：(规范化相对路径, (起始行, 结束行) 或 None)。

    路径规则与 ``stored_evidence_path`` 一致；非本地文件证据返回 None。
    """
    path = stored_evidence_path(item)
    if path is None:
        return None
    match = LINE_RANGE.search(unicodedata.normalize("NFKC", item.strip()))
    if match is None:
        return path, None
    start = int(match.group(1))
    return path, (start, int(match.group(2) or match.group(1)))


def relocated_item(item: str, source_path: str, found: tuple[int, int]) -> str:
    """引用内容换了位置后的证据条目；原条目是单行 ``:Lx`` 且仍是单行时保持单行写法。"""
    start, end = found
    if start == end and "-L" not in item:
        return f"{source_path}:L{start}"
    return f"{source_path}:L{start}-L{end}"


def fingerprint_for(item: str, lines: Sequence[bytes]) -> str | None:
    """按证据条目的形式（带或不带行号）计算指纹。"""
    parsed = parse_file_evidence(item)
    if parsed is None:
        return None
    _, line_range = parsed
    if line_range is None:
        return file_fingerprint(lines)
    return range_fingerprint(lines, *line_range)


def capture_fingerprints(source_root: Path | None, evidence: Iterable[str]) -> dict[str, str]:
    """写入时为 Current 证据计算指纹；文件不在源码根内、不存在或行段越界时不记录。

    不记录的条目由健康检查照常报告 source_missing、source_outside_root 或
    evidence_line_out_of_range，这里不重复拦截。
    """
    if source_root is None:
        return {}
    resolved_root = source_root.resolve()
    result: dict[str, str] = {}
    for raw in evidence:
        item = str(raw).strip()
        parsed = parse_file_evidence(item)
        if parsed is None:
            continue
        target = (resolved_root / parsed[0]).resolve()
        if not target.is_relative_to(resolved_root) or not target.is_file():
            continue
        value = fingerprint_for(item, normalized_lines(target.read_bytes()))
        if value is not None:
            result[item] = value
    return result


def parse_fingerprints(fields: Mapping[str, str]) -> dict[str, str]:
    """读取 frontmatter 中的指纹；缺失或格式不对时视为没有指纹。"""
    raw = fields.get(FIELD)
    if not raw:
        return {}
    try:
        value = json.loads(raw)
    except json.JSONDecodeError:
        return {}
    if not isinstance(value, dict):
        return {}
    return {key: item for key, item in value.items() if isinstance(key, str) and isinstance(item, str)}


def render_fingerprints(fingerprints: Mapping[str, str]) -> str:
    """frontmatter 中的一行 JSON；键排序，保证同样内容渲染结果一致。"""
    return json.dumps(dict(fingerprints), ensure_ascii=False, sort_keys=True, separators=(",", ":"))
