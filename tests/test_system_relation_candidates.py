from datetime import date
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from plugins.tracebook.skills.tracebook.scripts.tracebook_runner import (
    check, ensure_for_health,
)

RUNNER = (
    Path(__file__).resolve().parents[1]
    / "plugins" / "tracebook" / "skills" / "tracebook" / "scripts" / "tracebook_runner.py"
)


class SystemRelationCandidateTest(unittest.TestCase):
    """`check` must surface cross-repository evidence as a relation candidate."""

    def _run(self, *arguments: str, stdin: bytes | None = None, expect_ok: bool = True) -> dict:
        result = subprocess.run(
            [sys.executable, str(RUNNER), *arguments],
            capture_output=True, check=False, input=stdin,
        )
        payload = json.loads(result.stdout.decode("utf-8"))
        if expect_ok:
            self.assertEqual(0, result.returncode, payload)
        return payload

    def _repo(self, path: Path, name: str) -> Path:
        (path / "src").mkdir(parents=True)
        (path / ".git").mkdir()
        (path / "src" / f"{name}.go").write_text(f"package {name}\n", encoding="utf-8")
        return path

    def _capture(self, root: Path, repo: Path, knowledge_id: str, evidence: list[str]) -> dict:
        return self._run(
            "capture", "--root", str(root), "--cwd", str(repo),
            "--request", "-", "--today", "2026-08-10",
            stdin=json.dumps({
                "operation": "create", "knowledge_id": knowledge_id,
                "scope": "project", "kind": "decision",
                "title": knowledge_id, "body": "Conclusion under test.",
                "evidence": evidence,
            }, ensure_ascii=False).encode("utf-8"),
        )

    def _candidates(self, root: Path, repo: Path) -> list[str]:
        candidates = self._run(
            "check", "--root", str(root), "--cwd", str(repo),
            "--source-root", str(repo), "--today", "2026-08-10",
        )["findings"]["review_candidates"]
        return [
            f"[{item['severity']}] {item['path']} ({item['knowledge_id']}): {item['reason']} - {item['detail']}"
            for item in candidates
            if item["reason"] == "system_relation_candidate"
        ]

    def _fixture(self, base: Path) -> tuple[Path, Path, Path, dict]:
        """A nested layout: `sample_service` is registered inside the `docs` working tree.

        The capture gate rejects `..` and absolute evidence paths, so a stored
        file path can only reach another project when that project is registered
        at a subdirectory — the monorepo case. This is the reachable shape of the
        signal, not an artificial one.
        """
        root = base / "knowledge"
        docs = self._repo(base / "docs", "docs")
        sample_service = self._repo(docs / "services" / "sample_service", "sample_service")
        ids = {}
        for repo, name in ((docs, "docs"), (sample_service, "sample_service")):
            resolved = self._run("resolve", "--root", str(root), "--cwd", str(repo))
            ids[name] = resolved["project"]["project_id"]
        return root, docs, sample_service, ids

    def test_evidence_in_another_registered_project_is_reported(self) -> None:
        with TemporaryDirectory() as temp:
            base = Path(temp)
            root, docs, sample_service, _ = self._fixture(base)
            self._capture(root, docs, "spans-two-repos", ["services/sample_service/src/sample_service.go:L1"])

            lines = self._candidates(root, docs)
            self.assertEqual(1, len(lines), lines)
            self.assertIn("[advisory]", lines[0])
            self.assertIn("spans-two-repos", lines[0])
            self.assertIn("sample_service", lines[0])
            self.assertIn("no system relation recorded", lines[0])

    def test_project_check_reads_authority_once_and_keeps_relation_candidate(self) -> None:
        with TemporaryDirectory() as temp:
            base = Path(temp).resolve()
            root, docs, _, _ = self._fixture(base)
            receipt = self._capture(
                root, docs, "spans-two-repos",
                ["services/sample_service/src/sample_service.go:L1"],
            )
            page = Path(receipt["new_paths"][0])
            context = ensure_for_health(root, docs)
            original_read_text = Path.read_text
            reads = []

            def counted_read_text(path, *args, **kwargs):
                if path == page:
                    reads.append(path)
                return original_read_text(path, *args, **kwargs)

            with patch.object(Path, "read_text", new=counted_read_text):
                result = check(
                    context, [Path(p) for p in receipt["changed_paths"]],
                    date(2026, 8, 10), docs,
                    [Path(p) for p in receipt["new_paths"]],
                )

            self.assertEqual([page], reads)
            candidates = [c for c in result.report.review_candidates
                          if c.reason == "system_relation_candidate"]
            self.assertEqual(1, len(candidates))
            self.assertEqual("spans-two-repos", candidates[0].knowledge_id)
            self.assertEqual("advisory", candidates[0].severity)
            self.assertEqual("Light", result.report.check_type)

    def test_no_candidate_once_a_system_relation_exists(self) -> None:
        with TemporaryDirectory() as temp:
            base = Path(temp)
            root, docs, sample_service, ids = self._fixture(base)
            self._capture(root, docs, "spans-two-repos", ["services/sample_service/src/sample_service.go:L1"])
            self.assertTrue(self._candidates(root, docs), "fixture must flag first")

            system = self._run("system-create", "--root", str(root), "--name", "Delivery")
            system_id = system["system"]["system_id"]
            for project_id in ids.values():
                self._run(
                    "system-bind-project", "--root", str(root),
                    "--system-id", system_id, "--project-id", project_id,
                )
            self._run(
                "system-relate", "--root", str(root), "--system-id", system_id,
                "--source-project-id", ids["docs"],
                "--target-project-id", ids["sample_service"], "--kind", "designs",
            )

            self.assertEqual([], self._candidates(root, docs))

    def test_shared_topic_words_alone_never_flag(self) -> None:
        """Guards the deliberate narrowness: only cross-repo evidence counts."""
        with TemporaryDirectory() as temp:
            base = Path(temp)
            root, docs, sample_service, _ = self._fixture(base)
            # Same subject in both projects, but each cites only its own file.
            self._capture(root, docs, "order-refund-rule", ["src/docs.go:L1"])
            self._capture(root, sample_service, "order-refund-impl", ["src/sample_service.go:L1"])

            self.assertEqual([], self._candidates(root, docs))
            self.assertEqual([], self._candidates(root, sample_service))

    def test_nested_project_citing_its_own_source_never_flags_its_parent(self) -> None:
        """A path is owned by its deepest registered project, not every ancestor."""
        with TemporaryDirectory() as temp:
            base = Path(temp)
            root, docs, sample_service, _ = self._fixture(base)
            # sample_service lives inside the docs working tree, so its own files are also
            # under docs' registered location.
            self._capture(root, sample_service, "owns-its-source", ["src/sample_service.go:L1"])

            self.assertEqual([], self._candidates(root, sample_service))

    def test_evidence_naming_an_unregistered_directory_never_flags(self) -> None:
        with TemporaryDirectory() as temp:
            base = Path(temp)
            root, docs, _, _ = self._fixture(base)
            vendor = docs / "vendor"
            vendor.mkdir()
            (vendor / "lib.go").write_text("package vendor\n", encoding="utf-8")
            self._capture(root, docs, "cites-vendor", ["vendor/lib.go:L1"])

            self.assertEqual([], self._candidates(root, docs))


if __name__ == "__main__":
    unittest.main()
