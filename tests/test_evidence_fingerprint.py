"""证据内容指纹：按引用内容判断知识是否过期，以及存量知识的一次性迁移。"""
from datetime import datetime
import json
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from plugins.tracebook.skills.tracebook.scripts import tracebook_runner
from plugins.tracebook.skills.tracebook.scripts.evidence_fingerprint import (
    locate,
    normalized_lines,
    range_fingerprint,
)


TODAY = "2026-10-26"


class FingerprintPrimitivesTest(unittest.TestCase):
    def test_line_endings_and_trailing_spaces_do_not_change_the_fingerprint(self):
        unix = normalized_lines(b"a = 1\nb = 2\n")
        windows = normalized_lines(b"a = 1  \r\nb = 2\r\n")
        self.assertEqual(range_fingerprint(unix, 1, 2), range_fingerprint(windows, 1, 2))
        self.assertIsNone(range_fingerprint(unix, 2, 3))

    def test_locate_prefers_the_match_closest_to_the_old_position(self):
        lines = normalized_lines(b"x\ny\nx\ny\nz\nx\ny\n")
        expected = range_fingerprint(lines, 1, 2)
        self.assertEqual((1, 2), locate(lines, 1, 2, expected))
        self.assertEqual((6, 7), locate(lines, 7, 8, expected))
        self.assertIsNone(locate(lines, 1, 2, range_fingerprint(normalized_lines(b"q\n"), 1, 1)))


class CliCase(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory(prefix="tb-fp-")
        self.addCleanup(temporary.cleanup)
        self.base = Path(temporary.name).resolve()
        self.repo, self.root = self.base / "repo", self.base / "kb"
        (self.repo / "src").mkdir(parents=True)

    def run_cli(self, *argv):
        payloads = []
        with patch.object(tracebook_runner, "_write_payload", side_effect=payloads.append):
            code = tracebook_runner.main(list(argv))
        return code, payloads[-1]

    def write(self, name, text):
        path = self.repo / "src" / name
        path.write_bytes(text.encode("utf-8"))
        return path

    def capture(self, knowledge_id, evidence, *, operation="create", version=None, body=None):
        request = {
            "operation": operation, "knowledge_id": knowledge_id, "scope": "project", "kind": "decision",
            "title": knowledge_id, "body": body or f"{knowledge_id} holds.", "evidence": evidence,
        }
        if version is not None:
            request["expected_version"] = version
        path = self.base / f"request-{len(list(self.base.glob('request-*.json')))}.json"
        path.write_text(json.dumps(request), encoding="utf-8")
        return self.run_cli("capture", "--root", str(self.root), "--cwd", str(self.repo),
                            "--request", str(path), "--today", TODAY)

    def candidates(self):
        _, payload = self.run_cli("check", "--root", str(self.root), "--cwd", str(self.repo),
                                  "--source-root", str(self.repo), "--today", TODAY)
        return {(item["knowledge_id"], item["reason"]): item for item in payload["findings"]["review_candidates"]}

    def page(self, knowledge_id):
        return next(self.root.glob(f"01-projects/*/knowledge/decision/{knowledge_id}.md"))


class CaptureAndCheckTest(CliCase):
    def setUp(self):
        super().setUp()
        self.run_cli("resolve", "--root", str(self.root), "--cwd", str(self.repo))

    def test_capture_records_fingerprints_and_unchanged_code_reports_nothing(self):
        self.write("a.py", "A = 1\nB = 2\n")
        self.capture("rule", ["src/a.py:L2", "command: pytest"])
        fields = self.page("rule").read_text(encoding="utf-8")
        self.assertRegex(fields, r'evidence_fingerprints: \{"src/a.py:L2":"[0-9a-f]{16}\.[0-9a-f]{8}"\}')
        # 只刷新修改时间、只改换行风格，内容没变：不提示。
        later = datetime(2027, 1, 1).timestamp()
        os.utime(self.repo / "src" / "a.py", (later, later))
        self.write("a.py", "A = 1\r\nB = 2\r\n")
        self.assertEqual({}, self.candidates())

    def test_edited_cited_lines_are_a_strong_signal(self):
        self.write("a.py", "A = 1\nB = 2\n")
        self.capture("rule", ["src/a.py:L2"])
        self.write("a.py", "A = 1\nB = 3\n")
        item = self.candidates()[("rule", "evidence_content_changed")]
        self.assertEqual("strong", item["severity"])
        self.assertIn("src/a.py:L2", item["detail"])

    def test_edit_outside_the_cited_lines_reports_nothing(self):
        self.write("a.py", "A = 1\nB = 2\nC = 3\n")
        self.capture("rule", ["src/a.py:L1-L2"])
        self.write("a.py", "A = 1\nB = 2\nC = 4\n")
        self.assertEqual({}, self.candidates())

    def test_moved_lines_report_the_new_range_as_advisory(self):
        self.write("a.py", "A = 1\nB = 2\n")
        self.capture("rule", ["src/a.py:L1-L2"])
        self.write("a.py", "# one\n# two\nA = 1\nB = 2\n")
        item = self.candidates()[("rule", "evidence_line_shifted")]
        self.assertEqual("advisory", item["severity"])
        self.assertIn("src/a.py:L1-L2 -> src/a.py:L3-L4", item["detail"])

    def test_moved_beyond_old_end_is_shifted_not_out_of_range(self):
        self.write("a.py", "A = 1\n")
        self.capture("rule", ["src/a.py:L1"])
        self.write("a.py", "# header\nA = 1\n")
        found = self.candidates()
        self.assertIn(("rule", "evidence_line_shifted"), found)
        self.assertNotIn(("rule", "evidence_line_out_of_range"), found)

    def test_file_level_evidence_change_is_advisory(self):
        self.write("a.py", "A = 1\n")
        self.capture("rule", ["src/a.py"])
        self.write("a.py", "A = 2\n")
        self.assertEqual("advisory", self.candidates()[("rule", "source_content_changed")]["severity"])

    def test_page_without_fingerprints_reports_missing_baseline(self):
        self.write("a.py", "A = 1\n")
        self.capture("rule", ["src/a.py:L1"])
        page = self.page("rule")
        text = page.read_text(encoding="utf-8")
        page.write_text("\n".join(line for line in text.splitlines()
                                  if not line.startswith("evidence_fingerprints:")) + "\n", encoding="utf-8")
        self.assertEqual("advisory", self.candidates()[("rule", "evidence_baseline_missing")]["severity"])

    def test_resubmitting_the_same_conclusion_after_a_code_change_rebaselines(self):
        # 代码变了而结论仍成立时，重新提交同样的请求代表按新代码确认：产生新版本、更新指纹。
        self.write("a.py", "A = 1\n")
        self.capture("rule", ["src/a.py:L1"])
        _, again = self.capture("rule", ["src/a.py:L1"])
        self.assertTrue(again["skipped"])
        self.write("a.py", "A = 2\n")
        self.assertIn(("rule", "evidence_content_changed"), self.candidates())
        _, revised = self.capture("rule", ["src/a.py:L1"], operation="revise", version=1)
        self.assertFalse(revised["skipped"])
        self.assertEqual({}, self.candidates())


class MigrationTest(CliCase):
    """存量知识没有指纹：迁移按知识更新日期从 git 还原当时的代码计算指纹。"""

    def git(self, *args, when=None):
        env = dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@example.com",
                   GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@example.com")
        if when is not None:
            env["GIT_AUTHOR_DATE"] = env["GIT_COMMITTER_DATE"] = f"{when}T12:00:00"
        subprocess.run(["git", "-C", str(self.repo), "-c", "commit.gpgsign=false", *args],
                       check=True, capture_output=True, env=env)

    def entity(self, knowledge_id, evidence):
        project = next(self.root.glob("01-projects/*/project.json")).parent
        page = project / "knowledge" / "decision" / f"{knowledge_id}.md"
        page.parent.mkdir(parents=True, exist_ok=True)
        page.write_text(
            "---\nschema_version: 2\ntype: decision\nscope: project\nproject: x\n"
            f"knowledge_id: {knowledge_id}\ntitle: {knowledge_id}\nstatus: current\n"
            "version: 1\ncreated: 2026-07-02\nupdated: 2026-07-02\nreplacement_knowledge_id: null\n---\n\n"
            f"# {knowledge_id}\n\n## Current\n\n{knowledge_id} holds.\n\nEvidence:\n"
            + "".join(f"- `{item}`\n" for item in evidence)
            + "\n<!-- tracebook:event:0123456789abcdef -->\n\n## History\n",
            encoding="utf-8",
        )
        return page

    def setUp(self):
        super().setUp()
        self.git("init", "-q")
        self.write("moved.py", "A = 1\nB = 2\n")
        self.write("edited.py", "A = 1\nB = 2\n")
        self.write("late.py", "A = 1\nB = old\n")
        self.write("dup.py", "X = 0\n")
        self.write("dirty.py", "A = 1\nB = 2\n")
        self.git("add", ".")
        self.git("commit", "-qm", "base", when="2026-07-01")
        self.run_cli("resolve", "--root", str(self.root), "--cwd", str(self.repo))
        # 知识写于 07-02。之后：moved.py 上方插入两行；edited.py 的引用行改了两次；
        # late.py 只在 07-05 提交过一次，分不清知识依据的是旧代码还是这次提交。
        self.entity("moved", ["src/moved.py:L1-L2"])
        self.entity("edited", ["src/edited.py:L2", "src/edited.py"])
        self.entity("late", ["src/late.py:L2"])
        self.entity("untracked", ["src/notes.txt:L1"])
        self.entity("dup", ["src/dup.py:L1"])
        self.entity("dirty", ["src/dirty.py:L2"])
        self.write("moved.py", "# one\n# two\nA = 1\nB = 2\n")
        self.write("edited.py", "A = 1\nB = 3\n")
        self.write("late.py", "A = 1\nB = new\n")
        # 引用的一行在新文件中出现两次：内容还在，但迁移不猜位置。
        self.write("dup.py", "# a\nX = 0\nX = 0\n")
        self.git("add", ".")
        self.git("commit", "-qm", "later", when="2026-07-05")
        self.write("edited.py", "A = 1\nB = 4\n")
        self.git("commit", "-qam", "again", when="2026-07-08")
        self.write("notes.txt", "note\n")
        # dirty.py 之后从未提交，只有工作区改动：知识可能就是按这份未提交的代码写的。
        self.write("dirty.py", "A = 1\nB = 9\n")
        later = datetime(2026, 7, 10).timestamp()
        for path in (self.repo / "src").iterdir():
            os.utime(path, (later, later))

    def migrate(self, *extra):
        return self.run_cli("migrate-evidence-fingerprints", "--root", str(self.root), "--cwd", str(self.repo),
                            "--today", TODAY, *extra)

    def test_dry_run_reports_without_writing(self):
        before = self.page("moved").read_text(encoding="utf-8")
        code, report = self.migrate()
        self.assertEqual(0, code)
        self.assertFalse(report["applied"])
        self.assertEqual(
            {"baseline_missing": 1, "file_changed": 1, "range_ambiguous": 2,
             "range_changed": 1, "range_relocated": 1, "range_relocation_ambiguous": 1},
            report["evidence_counts"],
        )
        self.assertEqual(["moved: src/moved.py:L1-L2 -> src/moved.py:L3-L4"], report["relocated"])
        self.assertEqual(["dirty: src/dirty.py:L2", "late: src/late.py:L2", "untracked: src/notes.txt:L1"],
                         report["baseline_missing"])
        self.assertEqual(before, self.page("moved").read_text(encoding="utf-8"))

    def test_apply_fixes_moved_lines_and_check_reports_only_real_changes(self):
        code, report = self.migrate("--apply")
        self.assertEqual(0, code)
        self.assertEqual(3, report["entities_changed"])
        self.assertIn("- `src/dup.py:L1`", self.page("dup").read_text(encoding="utf-8"))
        moved = self.page("moved").read_text(encoding="utf-8")
        self.assertIn("- `src/moved.py:L3-L4`", moved)
        # 改了行号就是改了 Current：与 revise 一样升版本，旧 Current 原样进入 History。
        self.assertIn("version: 2\n", moved)
        self.assertIn(f"updated: {TODAY}\n", moved)
        current, history = moved.split("\n## History\n", 1)
        self.assertNotIn("src/moved.py:L1-L2", current)
        self.assertIn("### Version 1 — 2026-07-02", history)
        self.assertIn("- `src/moved.py:L1-L2`", history)
        self.assertEqual(["moved v2"], report["revised"])
        # 只补指纹的实体 Current 不变，不升版本。
        self.assertIn("version: 1\n", self.page("edited").read_text(encoding="utf-8"))
        log = next(self.root.glob("01-projects/*/logs/2026-10.md")).read_text(encoding="utf-8")
        self.assertIn("- revise `moved` v2 (evidence line ranges)", log)
        _, checked = self.run_cli("check", "--root", str(self.root), "--cwd", str(self.repo),
                                  "--source-root", str(self.repo), "--today", TODAY)
        # 夹具实体是手写的、不在索引里；除此之外版本与 History 结构必须合法。
        self.assertEqual([], [issue for issue in checked["findings"]["entity_issues"]
                              if "missing from the index" not in issue])
        self.assertEqual(
            {("edited", "evidence_content_changed"), ("edited", "source_content_changed"),
             ("late", "evidence_baseline_missing"), ("untracked", "evidence_baseline_missing"),
             ("dup", "evidence_line_shifted"), ("dirty", "evidence_baseline_missing")},
            set(self.candidates()),
        )
        # 无锁读取看到的快照与权威页一致。
        _, read = self.run_cli("context-read-path", "--root", str(self.root), "--cwd", str(self.repo),
                               "--knowledge-id", "moved", "--full-content")
        self.assertEqual(["src/moved.py:L3-L4"], read["current_context"][0]["evidence"])
        # 重复执行跳过已有指纹的实体，不再改动。
        _, again = self.migrate("--apply")
        self.assertEqual(0, again["entities_changed"])
        self.assertEqual(3, again["entities_skipped_with_fingerprints"])


if __name__ == "__main__":
    unittest.main()
