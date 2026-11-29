from datetime import date
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from plugins.tracebook.skills.tracebook.scripts.check_knowledge import run_deep_audit
from plugins.tracebook.skills.tracebook.scripts.health_state import (
    health_log_path,
    health_path,
    load_health_state,
)
from plugins.tracebook.skills.tracebook.scripts.tracebook_runner import (
    _audit_payload,
    audit,
    check,
    resolve,
)


class DeepAuditTest(unittest.TestCase):
    def _context(self, base: Path):
        repo = base / "business"
        (repo / ".git").mkdir(parents=True)
        return resolve(base / "knowledge", repo), repo

    def test_deep_audit_reads_each_analyzed_page_once(self) -> None:
        with TemporaryDirectory() as temp:
            root = Path(temp).resolve()
            project = root / "01-projects" / "sample"
            project.mkdir(parents=True)
            page = project / "incident.md"
            page.write_text(
                "# Incident\nRoot cause: the API retried 3 times.\n\n"
                "## Evidence\n- `src/missing.py:L1`\n",
                encoding="utf-8",
            )
            original_read_text = Path.read_text
            reads = []

            def counted_read_text(path, *args, **kwargs):
                if path == page:
                    reads.append(path)
                return original_read_text(path, *args, **kwargs)

            with patch.object(Path, "read_text", new=counted_read_text):
                report = run_deep_audit(root, project, root)

            self.assertEqual([page], reads)
            self.assertEqual(
                ["01-projects/sample/incident.md:L2: factual claim requires evidence review"],
                report.fact_candidates,
            )
            self.assertEqual(
                ["01-projects/sample/incident.md -> src/missing.py"],
                report.missing_source_paths,
            )
            self.assertEqual(
                ["01-projects/sample/incident.md:L2: root-cause claim requires human review"],
                report.root_cause_candidates,
            )

    def test_deep_audit_outputs_candidates_without_asserting_business_truth(self) -> None:
        with TemporaryDirectory() as temp:
            context, repo = self._context(Path(temp))
            project = context.root / context.record.relative_path
            (repo / "src").mkdir()
            (repo / "src" / "order.py").write_text("STATE = 'REFUNDING'\n", encoding="utf-8")
            (project / "business-rules.md").write_text(
                "# Rules\nOrder state `REFUNDING` has a retry limit of 3.\n\n"
                "Evidence:\n- `src/order.py:L1-L1`\n",
                encoding="utf-8",
            )
            (project / "api.md").write_text(
                "# API\nThe API returns status `REFUNDING` after 3 retries.\n",
                encoding="utf-8",
            )
            (project / "database.md").write_text(
                "# Database\nRoot cause: order_id was written before transaction commit.\n\n"
                "Evidence:\n- `src/missing.py:L1-L2`\n",
                encoding="utf-8",
            )
            status = project / "project-status.md"
            status.write_text("# Project Status\n", encoding="utf-8")
            log = project / "logs" / "2026-07.md"
            log.parent.mkdir()
            log.write_text("## Bug\n- New incident\n", encoding="utf-8")
            os.utime(status, (1, 1))

            report = run_deep_audit(context.root, project, repo)

            self.assertIn(
                "01-projects/" + context.record.slug + "/api.md:L2: factual claim requires evidence review",
                report.fact_candidates,
            )
            self.assertIn(
                "01-projects/" + context.record.slug + "/database.md -> src/missing.py",
                report.missing_source_paths,
            )
            self.assertIn(
                "01-projects/" + context.record.slug + "/database.md:L2: root-cause claim requires human review",
                report.root_cause_candidates,
            )
            self.assertIn(
                "01-projects/" + context.record.slug + "/project-status.md is older than logs/2026-07.md",
                report.status_log_drift,
            )
            self.assertIn("candidate", report.to_markdown().lower())

    def test_deep_requirement_records_a_regular_check_and_only_audit_completes_deep(self) -> None:
        with TemporaryDirectory() as temp:
            context, repo = self._context(Path(temp))
            page = context.root / context.record.relative_path / "business-rules.md"
            page.write_text("# Rules\n" + "rule\n" * 300, encoding="utf-8")
            health = health_path(context.root, "project", context.record.slug)
            log = health_log_path(
                context.root, "project", context.record.slug, date(2026, 7, 13)
            )
            aggregate = context.root / "00-global" / "health" / "health-status.md"

            requirement = check(context, [page], date(2026, 7, 13), source_root=repo)

            # Deep 级别的 check 跑完了 Regular 的全部检查：健康页照常更新，
            # 但 Deep 仍待 audit，Last Deep Check 不变。
            between = health.read_text(encoding="utf-8")
            self.assertEqual(requirement.report.check_type, "Deep")
            self.assertIn(health, requirement.changed_paths)
            self.assertIn("Last Regular Check: 2026-07-13", between)
            self.assertIn("Last Deep Check: Not run", between)
            self.assertIn("## 2026-07-13 Regular Check", log.read_text(encoding="utf-8"))

            result = audit(context, date(2026, 7, 13), source_root=repo)

            after = health.read_text(encoding="utf-8")
            self.assertEqual(result.changed_paths, (health, log, aggregate))
            self.assertIn("Last Deep Check: 2026-07-13", after)
            self.assertEqual(result.check_report.check_type, "Deep")
            aggregate_content = aggregate.read_text(encoding="utf-8")
            self.assertIn(context.record.identity, aggregate_content)
            self.assertIn("2026-07-13", aggregate_content)
            self.assertFalse((repo / "AGENTS.md").exists())

    def _entity(self, project: Path, knowledge_id: str, status: str, current: str,
                history: str = "", version: int = 1) -> Path:
        page = project / "knowledge" / "decision" / f"{knowledge_id}.md"
        page.parent.mkdir(parents=True, exist_ok=True)
        page.write_text(
            "---\nschema_version: 2\ntype: decision\nscope: project\nproject: prj-test\n"
            f"knowledge_id: {knowledge_id}\ntitle: {knowledge_id}\nstatus: {status}\n"
            f"version: {version}\ncreated: 2000-01-01\nupdated: 2000-01-01\n"
            "replacement_knowledge_id: null\n---\n\n"
            f"# {knowledge_id}\n\n## Current\n\n{current}\n\n"
            "<!-- tracebook:event:0123456789abcdef -->\n\n## History\n" + history,
            encoding="utf-8",
        )
        return page

    def test_deep_audit_reviews_only_current_section_of_current_entities(self) -> None:
        # History 是已被替换的旧结论，deprecated 实体不是现行知识；复查它们只产生无法处理的候选。
        with TemporaryDirectory() as temp:
            context, repo = self._context(Path(temp))
            project = context.root / context.record.relative_path
            live = self._entity(
                project, "live", "current",
                "## 结论\nRoot cause: the API retried 3 times.\n\n"
                "Evidence:\n- `src/missing.py:L1`",
                history="### Version 1 — 2000-01-01\n\nRoot cause: the API retried 5 times.\n\n"
                "Evidence:\n- `src/old_removed.py:L1`\n",
                version=2,
            )
            self._entity(
                project, "retired", "deprecated",
                "Root cause: the queue held 9 jobs.\n\nEvidence:\n- `src/gone.py:L1`",
            )
            (project / "legacy.md").write_text(
                "# Legacy\n\nEvidence:\n- `src/legacy_missing.py:L1`\n", encoding="utf-8"
            )

            report = run_deep_audit(context.root, project, repo)

            relative = f"01-projects/{context.record.slug}/knowledge/decision/live.md"
            cause_line = live.read_text(encoding="utf-8").splitlines().index(
                "Root cause: the API retried 3 times."
            ) + 1
            # Current 里用户自写的 `##` 小标题不切断结论与段尾 Evidence 的关系。
            self.assertEqual([], report.fact_candidates)
            self.assertEqual(
                [f"{relative}:L{cause_line}: root-cause claim requires human review"],
                report.root_cause_candidates,
            )
            # schema-v2 实体的缺失证据由同时跑的 check 报 source_missing，这里不重复。
            self.assertEqual(
                [f"01-projects/{context.record.slug}/legacy.md -> src/legacy_missing.py"],
                report.missing_source_paths,
            )

    def test_audit_merges_full_check_into_health_page_and_payload(self) -> None:
        with TemporaryDirectory() as temp:
            context, repo = self._context(Path(temp))
            project = context.root / context.record.relative_path
            (repo / "src").mkdir()
            (repo / "src" / "app.py").write_text("x = 1\n", encoding="utf-8")
            self._entity(project, "stale", "current", "Uses app.\n\nEvidence:\n- `src/app.py:L1`")
            self._entity(project, "broken", "current", "Uses gone.\n\nEvidence:\n- `src/gone.py:L1`")
            self._entity(project, "retired", "deprecated", "Old.\n\nEvidence:\n- `src/older.py:L1`")
            for name in ("dup-a.md", "dup-b.md"):
                (project / name).write_text("# Note\n\nSame body.\n", encoding="utf-8")

            result = audit(context, date(2026, 7, 13), source_root=repo)

            check_report = result.check_report
            self.assertEqual("Deep", check_report.check_type)
            # Deep 级别的 check 涵盖 Regular 的全部检查。
            self.assertEqual(1, len(check_report.duplicate_pages))
            reasons = {(item.knowledge_id, item.reason) for item in check_report.review_candidates}
            self.assertIn(("broken", "source_missing"), reasons)
            # 手写实体没有写入时的证据指纹，只能提示无法判断。
            self.assertIn(("stale", "evidence_baseline_missing"), reasons)
            self.assertNotIn("retired", {knowledge_id for knowledge_id, _ in reasons})

            state = load_health_state(health_path(context.root, "project", context.record.slug))
            self.assertEqual("High", state.risk_level)
            self.assertEqual(date(2026, 7, 13), state.last_deep)
            self.assertEqual(date(2026, 7, 13), state.last_regular)
            issues = "\n".join(state.issues)
            self.assertIn("(broken): source_missing", issues)
            self.assertIn("[Advisory] advisory review candidates: evidence_baseline_missing 1", issues)
            self.assertIn("dup-a.md <-> ", issues)
            self.assertNotIn("src/older.py", issues)

            payload = _audit_payload(result)
            self.assertEqual("Deep", payload["check"]["check_type"])
            self.assertEqual(
                [("broken", "source_missing")],
                [(item["knowledge_id"], item["reason"])
                 for item in payload["check"]["findings"]["review_candidates"]],
            )
            self.assertEqual(
                {"source_missing": 1, "evidence_baseline_missing": 1},
                payload["check"]["review_candidate_counts"],
            )
            self.assertIn("findings", payload)
            self.assertIn("report", payload)

    def test_deep_audit_scans_active_pages_in_every_knowledge_scope(self) -> None:
        with TemporaryDirectory() as temp:
            context, repo = self._context(Path(temp))
            project = context.root / context.record.relative_path
            project_child = project / "business-rules" / "refunds.md"
            domain = context.root / "02-domain" / "settlement.md"
            pattern = context.root / "03-patterns" / "retry.md"
            for page in (project_child, domain, pattern):
                page.parent.mkdir(parents=True, exist_ok=True)
                page.write_text(
                    "# Knowledge\n\n## Rule\n\nThe RETRY limit is 3.\n",
                    encoding="utf-8",
                )

            project_report = run_deep_audit(context.root, project, repo)
            domain_report = run_deep_audit(context.root, domain.parent, repo)
            pattern_report = run_deep_audit(context.root, pattern.parent, repo)

            self.assertTrue(
                any("business-rules/refunds.md:L5" in item for item in project_report.fact_candidates)
            )
            self.assertTrue(
                any("02-domain/settlement.md:L5" in item for item in domain_report.fact_candidates)
            )
            self.assertTrue(
                any("03-patterns/retry.md:L5" in item for item in pattern_report.fact_candidates)
            )

    def test_deep_audit_excludes_navigation_status_logs_and_archives(self) -> None:
        with TemporaryDirectory() as temp:
            context, repo = self._context(Path(temp))
            project = context.root / context.record.relative_path
            pages = (
                project / "index.md",
                project / "project-status.md",
                project / "health-status.md",
                project / "health-logs" / "2026-08.md",
                project / "logs" / "2026-07.md",
                project / "archive" / "business-rules.md",
            )
            for page in pages:
                page.parent.mkdir(parents=True, exist_ok=True)
                page.write_text("# Metadata\nThe RETRY limit is 9.\n", encoding="utf-8")

            report = run_deep_audit(context.root, project, repo)

            self.assertEqual([], report.fact_candidates)

    def test_deep_audit_applies_evidence_and_pending_state_per_entry(self) -> None:
        with TemporaryDirectory() as temp:
            context, repo = self._context(Path(temp))
            project = context.root / context.record.relative_path
            page = project / "architecture.md"
            page.write_text(
                "\n".join(
                    [
                        "# Architecture",
                        "",
                        "## Verified topology",
                        "",
                        "The API runs with 3 replicas.",
                        "",
                        "Evidence:",
                        "- `src/app.py:L1-L2`",
                        "",
                        "## Pending topology",
                        "",
                        "The API may need 4 replicas.",
                        "",
                        "Status: Pending",
                        "",
                        "## Unverified topology",
                        "",
                        "The API runs with 5 workers.",
                        "",
                    ]
                ),
                encoding="utf-8",
            )

            report = run_deep_audit(context.root, project, repo)

            self.assertEqual(
                [
                    f"01-projects/{context.record.slug}/architecture.md:L18: "
                    "factual claim requires evidence review"
                ],
                report.fact_candidates,
            )

    def test_deep_audit_does_not_treat_pending_in_claim_text_as_status(self) -> None:
        with TemporaryDirectory() as temp:
            context, repo = self._context(Path(temp))
            project = context.root / context.record.relative_path
            page = project / "architecture.md"
            page.write_text(
                "# Architecture\n\n## Queue\n\nThe PENDING queue limit is 3.\n",
                encoding="utf-8",
            )

            report = run_deep_audit(context.root, project, repo)

            self.assertEqual(
                [
                    f"01-projects/{context.record.slug}/architecture.md:L5: "
                    "factual claim requires evidence review"
                ],
                report.fact_candidates,
            )

    def test_deep_audit_recognizes_markdown_indented_level_two_entries(self) -> None:
        with TemporaryDirectory() as temp:
            context, repo = self._context(Path(temp))
            project = context.root / context.record.relative_path
            page = project / "architecture.md"
            page.write_text(
                "\n".join(
                    [
                        "# Architecture",
                        "",
                        "   ## Unverified",
                        "The API runs with 3 workers.",
                        "",
                        "   ## Verified",
                        "The API runs with 4 replicas.",
                        "Evidence:",
                        "- `src/app.py:L1-L2`",
                        "",
                    ]
                ),
                encoding="utf-8",
            )

            report = run_deep_audit(context.root, project, repo)

            self.assertEqual(
                [
                    f"01-projects/{context.record.slug}/architecture.md:L4: "
                    "factual claim requires evidence review"
                ],
                report.fact_candidates,
            )


if __name__ == "__main__":
    unittest.main()
