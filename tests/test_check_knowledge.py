from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from plugins.tracebook.skills.tracebook.scripts.check_knowledge import CheckReport, run_check


class KnowledgeCheckTest(unittest.TestCase):
    def _health_status(self, root: Path, **overrides: str) -> None:
        values = {
            "Last Light Check": "Not run",
            "Last Regular Check": "Not run",
            "Last Deep Check": "Not run",
            "Changes Since Last Regular Check": "0",
            "New Pages Since Last Regular Check": "0",
            "Pending Confirmations": "0",
            "Missing Sources": "0",
        }
        values.update(overrides)
        status = root / "00-global" / "health" / "health-status.md"
        status.parent.mkdir(parents=True, exist_ok=True)
        status.write_text(
            "# Knowledge Health Status\n\n"
            + "\n".join(f"- {key}: {value}" for key, value in values.items())
            + "\n",
            encoding="utf-8",
        )

    def test_new_unindexed_document_with_no_source_is_reported(self) -> None:
        with TemporaryDirectory() as temp:
            root = Path(temp)
            project = root / "01-projects" / "sample"
            project.mkdir(parents=True)
            self._health_status(root)
            (project / "index.md").write_text("# Sample\n", encoding="utf-8")
            page = project / "architecture.md"
            page.write_text(
                "# Architecture\nThe service has three replicas.\n",
                encoding="utf-8",
            )

            report = run_check(root, project, [page], date(2026, 7, 13))

            self.assertEqual(report.check_type, "Light")
            self.assertIn("01-projects/sample/architecture.md", report.orphan_pages)
            self.assertIn("01-projects/sample/architecture.md", report.missing_sources)

    def test_evidence_block_satisfies_current_source_requirement(self) -> None:
        with TemporaryDirectory() as temp:
            root = Path(temp)
            project = root / "01-projects" / "sample"
            project.mkdir(parents=True)
            self._health_status(root)
            page = project / "architecture.md"
            page.write_text(
                "# Architecture\nA verified topology.\n\nEvidence:\n- `src/main.py:L1-L4`\n",
                encoding="utf-8",
            )

            report = run_check(root, project, [page], date(2026, 7, 13))

            self.assertNotIn("01-projects/sample/architecture.md", report.missing_sources)

    def test_generated_project_logs_are_exempt_from_source_and_orphan_checks(self) -> None:
        with TemporaryDirectory() as temp:
            root = Path(temp)
            project = root / "01-projects" / "sample"
            log = project / "logs" / "2026-07.md"
            log.parent.mkdir(parents=True)
            log.write_text("# 2026-07 knowledge\n\n- created `entry`\n", encoding="utf-8")

            report = run_check(root, project, [log], date(2026, 7, 13))

            self.assertNotIn("01-projects/sample/logs/2026-07.md", report.missing_sources)
            self.assertNotIn("01-projects/sample/logs/2026-07.md", report.orphan_pages)
    def test_plain_source_word_does_not_satisfy_evidence_requirement(self) -> None:
        with TemporaryDirectory() as temp:
            root = Path(temp)
            project = root / "01-projects" / "sample"
            project.mkdir(parents=True)
            self._health_status(root)
            page = project / "architecture.md"
            page.write_text(
                "# Architecture\nThe source: cache is authoritative.\n",
                encoding="utf-8",
            )

            report = run_check(root, project, [page], date(2026, 7, 14))

            self.assertIn("01-projects/sample/architecture.md", report.missing_sources)

    def test_pending_status_is_not_inferred_from_an_unrelated_substring(self) -> None:
        with TemporaryDirectory() as temp:
            root = Path(temp)
            project = root / "01-projects" / "sample"
            project.mkdir(parents=True)
            self._health_status(root)
            prose = project / "prose.md"
            pending = project / "pending.md"
            prose.write_text(
                "# Prose\nThe result is depending on the deployment order.\n",
                encoding="utf-8",
            )
            pending.write_text(
                "# Pending\nAwaiting owner confirmation.\n\nStatus: Pending\n",
                encoding="utf-8",
            )

            report = run_check(root, project, [prose, pending], date(2026, 7, 14))

            self.assertIn("01-projects/sample/prose.md", report.missing_sources)
            self.assertNotIn("01-projects/sample/pending.md", report.missing_sources)
            self.assertNotIn(
                "01-projects/sample/prose.md:L2", report.pending_confirmations
            )
            self.assertIn(
                "01-projects/sample/pending.md:L4", report.pending_confirmations
            )

    def test_check_reads_each_project_page_once(self) -> None:
        with TemporaryDirectory() as temp:
            root = Path(temp)
            project = root / "01-projects" / "sample"
            project.mkdir(parents=True)
            self._health_status(root)
            page = project / "architecture.md"
            page.write_text(
                "# Architecture\nA verified topology.\n\nEvidence:\n- `src/main.py:L1-L4`\n",
                encoding="utf-8",
            )
            original_read_text = Path.read_text
            reads = 0

            def counted_read_text(path: Path, *args: object, **kwargs: object) -> str:
                nonlocal reads
                if path.resolve() == page.resolve():
                    reads += 1
                return original_read_text(path, *args, **kwargs)

            with patch("pathlib.Path.read_text", new=counted_read_text):
                run_check(root, project, [page], date(2026, 7, 14))

            self.assertEqual(reads, 1)

    def test_manual_authority_page_cannot_probe_evidence_outside_source_root(self) -> None:
        with TemporaryDirectory() as temp:
            root = Path(temp).resolve()
            project = root / "01-projects" / "sample"
            page = project / "knowledge" / "decision" / "unsafe-evidence.md"
            page.parent.mkdir(parents=True)
            self._health_status(root)
            page.write_text(
                "---\n"
                "schema_version: 2\n"
                "type: decision\n"
                "scope: project\n"
                "project: prj-test\n"
                "knowledge_id: unsafe-evidence\n"
                "title: Unsafe evidence\n"
                "status: current\n"
                "version: 1\n"
                "created: 2026-07-01\n"
                "updated: 2026-07-01\n"
                "replacement_knowledge_id: null\n"
                "---\n\n"
                "# Unsafe evidence\n\n"
                "## Current\n\nConclusion.\n\n"
                "Evidence:\n- `../../outside.txt:L1`\n\n"
                "<!-- tracebook:event:0123456789abcdef -->\n\n"
                "## History\n",
                encoding="utf-8",
            )
            source_root = root / "business"
            source_root.mkdir()

            report = run_check(
                root,
                project,
                [page],
                date(2026, 7, 14),
                source_root,
            )

            self.assertTrue(
                any("invalid Current file evidence" in issue for issue in report.entity_issues)
            )
            self.assertFalse(
                any("outside.txt" in candidate.detail for candidate in report.review_candidates)
            )

    def test_unparseable_line_suffix_is_invalid_evidence_not_a_missing_source(self) -> None:
        # 手工或旧版写入的 `path:247-255` 读不出行号；若当作路径拼到源码根上，
        # Windows 按备用数据流解析，文件存在也会报 source_missing。
        with TemporaryDirectory() as temp:
            root = Path(temp).resolve()
            project = root / "01-projects" / "sample"
            page = project / "knowledge" / "decision" / "loose-suffix.md"
            page.parent.mkdir(parents=True)
            self._health_status(root)
            page.write_text(
                "---\n"
                "schema_version: 2\n"
                "type: decision\n"
                "scope: project\n"
                "project: prj-test\n"
                "knowledge_id: loose-suffix\n"
                "title: Loose suffix\n"
                "status: current\n"
                "version: 1\n"
                "created: 2026-07-01\n"
                "updated: 2026-07-01\n"
                "replacement_knowledge_id: null\n"
                "---\n\n"
                "# Loose suffix\n\n"
                "## Current\n\nConclusion.\n\n"
                "Evidence:\n- `status.ts:247-255`\n- `src/order.ts:17`\n\n"
                "<!-- tracebook:event:0123456789abcdef -->\n\n"
                "## History\n",
                encoding="utf-8",
            )
            source_root = root / "business"
            (source_root / "src").mkdir(parents=True)
            (source_root / "status.ts").write_text("x\n", encoding="utf-8")
            (source_root / "src" / "order.ts").write_text("x\n", encoding="utf-8")

            report = run_check(root, project, [page], date(2026, 7, 14), source_root)

            self.assertIn(
                "01-projects/sample/knowledge/decision/loose-suffix.md: "
                "invalid Current file evidence: src/order.ts:17, status.ts:247-255",
                report.entity_issues,
            )
            self.assertEqual([], [c for c in report.review_candidates if c.reason == "source_missing"])

    def test_manual_authority_page_with_invalid_lifecycle_status_is_reported(self) -> None:
        with TemporaryDirectory() as temp:
            root = Path(temp).resolve()
            project = root / "01-projects" / "sample"
            page = project / "knowledge" / "decision" / "invalid-status.md"
            page.parent.mkdir(parents=True)
            self._health_status(root)
            page.write_text(
                "---\n"
                "schema_version: 2\n"
                "type: decision\n"
                "scope: project\n"
                "project: prj-test\n"
                "knowledge_id: invalid-status\n"
                "title: Invalid status\n"
                "status: active\n"
                "version: 1\n"
                "created: 2026-07-01\n"
                "updated: 2026-07-01\n"
                "replacement_knowledge_id: null\n"
                "---\n\n"
                "# Invalid status\n\n"
                "## Current\n\nConclusion.\n\n"
                "Evidence:\n- `src/example.py:L1`\n\n"
                "<!-- tracebook:event:0123456789abcdef -->\n\n"
                "## History\n",
                encoding="utf-8",
            )

            report = run_check(root, project, [page], date(2026, 7, 14))

            self.assertIn(
                "01-projects/sample/knowledge/decision/invalid-status.md: "
                "unsupported lifecycle status `active`",
                report.entity_issues,
            )

    def test_symlinked_evidence_outside_source_root_is_a_strong_candidate(self) -> None:
        with TemporaryDirectory() as temp:
            root = Path(temp).resolve()
            project = root / "01-projects" / "sample"
            page = project / "knowledge" / "decision" / "linked-evidence.md"
            page.parent.mkdir(parents=True)
            self._health_status(root)
            source_root = root / "business"
            outside = root / "outside"
            source_root.mkdir()
            outside.mkdir()
            (outside / "evidence.txt").write_text("evidence", encoding="utf-8")
            try:
                (source_root / "linked").symlink_to(outside, target_is_directory=True)
            except OSError as error:
                self.skipTest(f"directory symlinks unavailable: {error}")
            page.write_text(
                "---\n"
                "schema_version: 2\n"
                "type: decision\n"
                "scope: project\n"
                "project: prj-test\n"
                "knowledge_id: linked-evidence\n"
                "title: Linked evidence\n"
                "status: current\n"
                "version: 1\n"
                "created: 2026-07-01\n"
                "updated: 2026-07-01\n"
                "replacement_knowledge_id: null\n"
                "---\n\n"
                "# Linked evidence\n\n"
                "## Current\n\nConclusion.\n\n"
                "Evidence:\n- `linked/evidence.txt:L1`\n\n"
                "<!-- tracebook:event:0123456789abcdef -->\n\n"
                "## History\n",
                encoding="utf-8",
            )

            report = run_check(
                root,
                project,
                [page],
                date(2026, 7, 14),
                source_root,
            )

            candidate = next(
                item
                for item in report.review_candidates
                if item.reason == "source_outside_root"
            )
            self.assertEqual("strong", candidate.severity)

    def test_cited_line_beyond_end_of_file_is_a_strong_candidate(self) -> None:
        # 文件被改短或重写后，行号引用会指向不存在的行；只看文件存在与 mtime 发现不了。
        with TemporaryDirectory() as temp:
            root = Path(temp).resolve()
            project = root / "01-projects" / "sample"
            self._health_status(root)
            source_root = root / "business"
            (source_root / "src").mkdir(parents=True)
            (source_root / "src/three.py").write_text("a\nb\nc\n", encoding="utf-8")
            (source_root / "src/no_newline.py").write_text("a\nb", encoding="utf-8")
            cases = {
                "within-range": ["src/three.py:L1-L3", "src/no_newline.py:L2"],
                "end-beyond": ["src/three.py:L2-L9"],
                "single-beyond": ["src/no_newline.py:L3"],
                "missing-file": ["src/gone.py:L1"],
                "no-line": ["src/three.py", "test: unit"],
            }
            pages = []
            for knowledge_id, evidence in cases.items():
                page = project / "knowledge" / "decision" / f"{knowledge_id}.md"
                page.parent.mkdir(parents=True, exist_ok=True)
                page.write_text(
                    "---\nschema_version: 2\ntype: decision\nscope: project\nproject: prj-test\n"
                    f"knowledge_id: {knowledge_id}\ntitle: {knowledge_id}\nstatus: current\n"
                    "version: 1\ncreated: 2099-01-01\nupdated: 2099-01-01\n"
                    "replacement_knowledge_id: null\n---\n\n"
                    f"# {knowledge_id}\n\n## Current\n\nConclusion.\n\nEvidence:\n"
                    + "".join(f"- `{item}`\n" for item in evidence)
                    + "\n<!-- tracebook:event:0123456789abcdef -->\n\n## History\n",
                    encoding="utf-8",
                )
                pages.append(page)

            report = run_check(root, project, pages, date(2099, 1, 1), source_root)

            out_of_range = {
                item.knowledge_id: item
                for item in report.review_candidates
                if item.reason == "evidence_line_out_of_range"
            }
            self.assertEqual({"end-beyond", "single-beyond"}, set(out_of_range))
            self.assertTrue(all(item.severity == "strong" for item in out_of_range.values()))
            self.assertIn("src/three.py:L9 (file has 3 lines)", out_of_range["end-beyond"].detail)
            self.assertIn("src/no_newline.py:L3 (file has 2 lines)", out_of_range["single-beyond"].detail)
            self.assertEqual(
                ["source_missing"],
                [item.reason for item in report.review_candidates if item.knowledge_id == "missing-file"],
            )

    def test_regular_check_reads_log_page_once(self) -> None:
        with TemporaryDirectory() as temp:
            root = Path(temp)
            project = root / "01-projects" / "sample"
            log = project / "logs" / "2026-07.md"
            log.parent.mkdir(parents=True)
            self._health_status(root, **{"Changes Since Last Regular Check": "10"})
            log.write_text("# July\n", encoding="utf-8")
            original_read_text = Path.read_text
            reads = 0

            def counted_read_text(path: Path, *args: object, **kwargs: object) -> str:
                nonlocal reads
                if path.resolve() == log.resolve():
                    reads += 1
                return original_read_text(path, *args, **kwargs)

            with patch("pathlib.Path.read_text", new=counted_read_text):
                report = run_check(root, project, [log], date(2026, 7, 14))

            self.assertEqual("Regular", report.check_type)
            self.assertEqual(1, reads)
    def test_reports_missing_wikilinks_and_embeds(self) -> None:
        with TemporaryDirectory() as temp:
            root = Path(temp)
            project = root / "01-projects" / "sample"
            page = project / "index.md"
            note = project / "notes" / "existing-note.md"
            guide = project / "notes" / "guide.md"
            asset = project / "assets" / "diagram.png"
            note.parent.mkdir(parents=True)
            asset.parent.mkdir(parents=True)
            self._health_status(root)
            note.write_text("# Existing\n", encoding="utf-8")
            guide.write_text("# Guide\n", encoding="utf-8")
            asset.write_text("image", encoding="utf-8")
            page.write_text(
                "\n".join(
                    [
                        "[[existing-note]]",
                        "[[notes/guide|Guide]]",
                        "[[notes/guide#Install]]",
                        "![[assets/diagram.png]]",
                        "[[missing]]",
                        "![[assets/missing.png]]",
                    ]
                ),
                encoding="utf-8",
            )

            report = run_check(root, project, [page], date(2026, 7, 14))

            self.assertIn("01-projects/sample/index.md -> [[missing]]", report.broken_links)
            self.assertIn(
                "01-projects/sample/index.md -> ![[assets/missing.png]]",
                report.broken_links,
            )
            self.assertFalse(
                any("existing-note" in item or "notes/guide" in item for item in report.broken_links)
            )

    def test_wikilink_syntax_in_code_and_generated_health_pages_is_not_a_link(self) -> None:
        # 代码里的 `[[order_id]]` 是字面文本；健康页抄录的问题清单若再被扫描，误报会永远无法清除。
        with TemporaryDirectory() as temp:
            root = Path(temp)
            project = root / "01-projects" / "sample"
            page = project / "knowledge" / "decision" / "keys.md"
            page.parent.mkdir(parents=True)
            self._health_status(root)
            page.write_text(
                "\n".join(
                    [
                        "Order key is `[[order_id]]` and `[[sku, warehouse]]`.",
                        "```json",
                        '{"index_key": [[region_code]]}',
                        "```",
                        "An unclosed ` backtick keeps [[real-missing]] a link.",
                    ]
                ),
                encoding="utf-8",
            )
            (project / "health-status.md").write_text(
                "- [High] 01-projects/sample/x.md -> [[echoed]]\n", encoding="utf-8"
            )
            log = project / "health-logs" / "2026-11.md"
            log.parent.mkdir()
            log.write_text("- 01-projects/sample/x.md -> [[echoed]]\n", encoding="utf-8")

            report = run_check(root, project, [page], date(2026, 7, 14))

            self.assertEqual(
                ["01-projects/sample/knowledge/decision/keys.md -> [[real-missing]]"],
                report.broken_links,
            )

    def test_health_logs_are_not_scanned_by_check(self) -> None:
        # 健康日志逐次追加 check 报告，不是知识页：其中抄录的链接、乱码标记和页面路径
        # 不应再被报告，也不能让一个没有任何知识页引用的页面躲过孤立页检查。
        with TemporaryDirectory() as temp:
            root = Path(temp)
            project = root / "01-projects" / "sample"
            page = project / "knowledge" / "decision" / "lonely.md"
            page.parent.mkdir(parents=True)
            self._health_status(root)
            page.write_text("# Lonely\n\nNo page links here.\n", encoding="utf-8")
            log = project / "health-logs" / "2026-11.md"
            log.parent.mkdir()
            log.write_text(
                "- knowledge/decision/lonely.md\n"
                "- see [missing](missing.md)\n"
                "- lossy text ????\n",
                encoding="utf-8",
            )

            report = run_check(root, project, [page], date(2026, 7, 14))

            self.assertEqual([], report.broken_links)
            self.assertEqual([], report.content_integrity_issues)
            self.assertEqual(
                ["01-projects/sample/knowledge/decision/lonely.md"], report.orphan_pages
            )

    def test_wikilinks_in_entity_history_are_not_scanned(self) -> None:
        # History 不可修订，其中的断链无法清除；只扫 Current。非实体页面仍整页扫描。
        with TemporaryDirectory() as temp:
            root = Path(temp)
            project = root / "01-projects" / "sample"
            page = project / "knowledge" / "decision" / "keys.md"
            page.parent.mkdir(parents=True)
            self._health_status(root)
            page.write_text(
                "---\n"
                "schema_version: 2\n"
                "type: decision\n"
                "scope: project\n"
                "project: prj-test\n"
                "knowledge_id: keys\n"
                "title: Keys\n"
                "status: current\n"
                "version: 2\n"
                "created: 2026-07-01\n"
                "updated: 2026-07-02\n"
                "replacement_knowledge_id: null\n"
                "---\n\n"
                "# Keys\n\n"
                "## Current\n\nSee [[current-missing]].\n\n"
                "Evidence:\n- `src/keys.py:L1`\n\n"
                "<!-- tracebook:event:0123456789abcdef -->\n\n"
                "## History\n\n"
                "### Version 1 — 2026-07-01\n\nKey is [[order_id]].\n",
                encoding="utf-8",
            )
            notes = project / "notes.md"
            notes.write_text("## History\n\n[[notes-missing]]\n", encoding="utf-8")

            report = run_check(root, project, [page, notes], date(2026, 7, 14))

            self.assertEqual(
                [
                    "01-projects/sample/knowledge/decision/keys.md -> [[current-missing]]",
                    "01-projects/sample/notes.md -> [[notes-missing]]",
                ],
                report.broken_links,
            )

    def test_reports_ambiguous_bare_wikilinks_without_marking_them_broken(self) -> None:
        with TemporaryDirectory() as temp:
            root = Path(temp)
            project = root / "01-projects" / "sample"
            page = project / "index.md"
            first = project / "notes" / "duplicate.md"
            second = project / "decisions" / "duplicate.md"
            first.parent.mkdir(parents=True)
            second.parent.mkdir(parents=True)
            self._health_status(root)
            first.write_text("# First\n", encoding="utf-8")
            second.write_text("# Second\n", encoding="utf-8")
            page.write_text("[[duplicate]]\n", encoding="utf-8")

            report = run_check(root, project, [page], date(2026, 7, 14))

            self.assertIn(
                "01-projects/sample/index.md -> [[duplicate]] matches 2 pages",
                report.ambiguous_wikilinks,
            )
            self.assertFalse(any("[[duplicate]]" in item for item in report.broken_links))
    def test_reports_missing_relative_links_and_source_map_paths(self) -> None:
        with TemporaryDirectory() as temp:
            root = Path(temp)
            project = root / "01-projects" / "sample"
            source_root = root / "business"
            project.mkdir(parents=True)
            source_root.mkdir()
            self._health_status(root)
            index = project / "index.md"
            index.write_text(
                "[Missing guide](missing-guide.md)\n",
                encoding="utf-8",
            )
            source_map = project / "source-map.md"
            source_map.write_text("`src/missing.py:L1-L3`\n", encoding="utf-8")

            report = run_check(
                root,
                project,
                [index, source_map],
                date(2026, 7, 13),
                source_root=source_root,
            )

            self.assertIn(
                "01-projects/sample/index.md -> missing-guide.md",
                report.broken_links,
            )
            self.assertIn(
                "01-projects/sample/source-map.md -> src/missing.py",
                report.outdated_paths,
            )

    def test_reports_missing_and_stale_generated_index_entries(self) -> None:
        with TemporaryDirectory() as temp:
            root = Path(temp).resolve()
            project = root / "01-projects" / "sample"
            knowledge = project / "knowledge" / "decision"
            knowledge.mkdir(parents=True)
            self._health_status(root)
            index = project / "index.md"
            index.write_text(
                "# Sample\n\n"
                "- [Old title](knowledge/decision/indexed.md)\n",
                encoding="utf-8",
            )

            def authority(knowledge_id: str, title: str) -> str:
                return (
                    "---\n"
                    "schema_version: 2\n"
                    "type: decision\n"
                    "scope: project\n"
                    "project: prj-test\n"
                    f"knowledge_id: {knowledge_id}\n"
                    f"title: {title}\n"
                    "status: current\n"
                    "version: 1\n"
                    "created: 2026-07-01\n"
                    "updated: 2026-07-01\n"
                    "replacement_knowledge_id: null\n"
                    "---\n\n"
                    f"# {title}\n\n"
                    "## Current\n\nConclusion.\n\n"
                    "Evidence:\n- `src/example.py:L1`\n\n"
                    "<!-- tracebook:event:0123456789abcdef -->\n\n"
                    "## History\n"
                )

            indexed = knowledge / "indexed.md"
            missing = knowledge / "missing.md"
            indexed.write_text(authority("indexed", "Current title"), encoding="utf-8")
            missing.write_text(authority("missing", "Missing"), encoding="utf-8")

            report = run_check(
                root,
                project,
                [index, indexed, missing],
                date(2026, 7, 14),
            )

            self.assertTrue(
                any("Old title" in issue and "Current title" in issue for issue in report.entity_issues)
            )
            self.assertTrue(
                any("authority knowledge/decision/missing.md is missing" in issue for issue in report.entity_issues)
            )

    def test_regular_and_deep_triggers_take_priority_over_light(self) -> None:
        with TemporaryDirectory() as temp:
            root = Path(temp)
            project = root / "01-projects" / "sample"
            project.mkdir(parents=True)
            page = project / "business-rules.md"
            page.write_text("# Rules\n", encoding="utf-8")

            self._health_status(root, **{"Changes Since Last Regular Check": "10"})
            regular = run_check(root, project, [page], date(2026, 7, 13))
            self.assertEqual(regular.check_type, "Regular")
            self.assertIn(
                "Changes Since Last Regular Check >= 10",
                regular.trigger_reasons,
            )

            self._health_status(root)
            page.write_text("# Rules\n" + "rule\n" * 300, encoding="utf-8")
            deep = run_check(root, project, [page], date(2026, 7, 13))
            self.assertEqual(deep.check_type, "Deep")
            self.assertIn("business-rules.md exceeds 300 lines", deep.trigger_reasons)

    def test_to_markdown_renders_duplicate_pages_and_log_growth(self) -> None:
        report = CheckReport(
            check_type="Regular",
            trigger_reasons=[],
            broken_links=[],
            ambiguous_wikilinks=[],
            orphan_pages=[],
            missing_sources=[],
            outdated_paths=[],
            pending_confirmations=[],
            duplicate_pages=["a.md == b.md"],
            log_growth=["logs/2026-07.md exceeds budget"],
            entity_issues=[],
        )
        rendered = report.to_markdown()
        self.assertIn("### Duplicate Pages", rendered)
        self.assertIn("- a.md == b.md", rendered)
        self.assertIn("### Log Growth", rendered)
        self.assertIn("- logs/2026-07.md exceeds budget", rendered)

        payload = report.to_dict()
        self.assertEqual("Regular", payload["check_type"])
        self.assertEqual(["a.md == b.md"], payload["duplicate_pages"])
        self.assertEqual([], payload["review_candidates"])


if __name__ == "__main__":
    unittest.main()
