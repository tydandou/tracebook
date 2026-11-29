"""`capture --check`: one call writes and runs the same health check a separate call would."""
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from plugins.tracebook.skills.tracebook.examples import verify_capture as example
from plugins.tracebook.skills.tracebook.scripts import tracebook_runner
from plugins.tracebook.skills.tracebook.scripts.errors import TracebookError


class CaptureInlineCheckTest(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory(prefix="tb-inline-")
        self.addCleanup(temporary.cleanup)
        self.base = Path(temporary.name).resolve()

    def project(self, name):
        repo, root = self.base / name / "repo", self.base / name / "kb"
        (repo / "src").mkdir(parents=True)
        for letter in "abc":
            (repo / "src" / f"{letter}.py").write_text(f"{letter.upper()} = 1\n", encoding="utf-8")
        self.run_cli("resolve", "--root", str(root), "--cwd", str(repo))
        return repo, root

    def run_cli(self, *argv):
        payloads = []
        with patch.object(tracebook_runner, "_write_payload", side_effect=payloads.append):
            code = tracebook_runner.main(list(argv))
        return code, payloads[-1]

    def capture(self, repo, root, knowledge_id, *extra):
        # Outside both governed trees, as the Runner requires for a request file.
        request = self.base / f"{knowledge_id}-{len(list(self.base.glob('*.json')))}.json"
        request.write_text(json.dumps({
            "operation": "create", "knowledge_id": knowledge_id, "scope": "project", "kind": "decision",
            "title": f"Rule {knowledge_id}", "body": f"{knowledge_id} holds.",
            "evidence": [f"src/{knowledge_id[-1]}.py:L1"],
        }), encoding="utf-8")
        return self.run_cli("capture", "--root", str(root), "--cwd", str(repo), "--request", str(request),
                            "--today", "2026-10-26", *extra)

    @staticmethod
    def health_lines(root):
        page = next((root / "01-projects").glob("*/health-status.md")).read_text(encoding="utf-8")
        return [re.sub(r"[0-9a-f]{8,}", "<id>", line) for line in page.splitlines() if line.startswith("- ")]

    @staticmethod
    def portable(findings, root):
        return re.sub(r"--[0-9a-f]{8}", "--<id>", json.dumps(findings, sort_keys=True).replace(str(root), "<root>"))

    def test_inline_check_equals_capture_followed_by_separate_check(self):
        repo_a, root_a = self.project("separate")
        repo_b, root_b = self.project("inline")
        for knowledge_id in ("rule-a", "rule-b", "rule-c"):
            _, receipt = self.capture(repo_a, root_a, knowledge_id)
            argv = ["check", "--root", str(root_a), "--cwd", str(repo_a), "--source-root", str(repo_a),
                    "--today", "2026-10-26", "--scope", receipt["health_scope"]]
            for path in receipt["changed_paths"]:
                argv += ["--changed", path]
            for path in receipt["new_paths"]:
                argv += ["--new-path", path]
            _, separate = self.run_cli(*argv)
            code, inline = self.capture(repo_b, root_b, knowledge_id, "--check")
            self.assertEqual(0, code)
            self.assertEqual("completed", inline["check"]["state"])
            self.assertEqual(separate["check_type"], inline["check"]["check_type"])
            self.assertEqual(self.portable(separate["findings"], root_a),
                             self.portable(inline["check"]["findings"], root_b))
        self.assertEqual(self.health_lines(root_a), self.health_lines(root_b))

    def test_changed_check_returns_only_candidates_of_the_changed_pages(self):
        # 全项目候选会随项目规模累积；带 --changed 时只返回本次变更页面的候选，
        # 其余按 reason 计数，完整列表由全项目 check 返回；强信号仍逐条写入健康页。
        repo, root = self.project("focus")
        _, first = self.capture(repo, root, "rule-a")
        page_a = next(path for path in first["new_paths"] if path.endswith("rule-a.md"))
        (repo / "src" / "a.py").unlink()

        def missing(payload):
            return [item["knowledge_id"] for item in payload["findings"]["review_candidates"]
                    if item["reason"] == "source_missing"]

        code, receipt = self.capture(repo, root, "rule-c", "--check")
        self.assertEqual(0, code)
        # rule-c 的证据刚写入、指纹一致，没有候选；rule-a 的缺失只计数，不出现在本次返回中。
        self.assertEqual([], receipt["check"]["findings"]["review_candidates"])
        self.assertEqual({"source_missing": 1}, receipt["check"]["review_candidate_counts"])
        self.assertTrue(any("rule-a" in line and "source_missing" in line for line in self.health_lines(root)))

        base = ["check", "--root", str(root), "--cwd", str(repo), "--source-root", str(repo),
                "--today", "2026-10-26"]
        _, focused = self.run_cli(*base, "--changed", page_a)
        self.assertEqual({"rule-a"}, {item["knowledge_id"] for item in focused["findings"]["review_candidates"]})
        self.assertEqual(["rule-a"], missing(focused))
        _, full = self.run_cli(*base)
        self.assertEqual(["rule-a"], missing(full))
        self.assertEqual({"rule-a"}, {item["knowledge_id"] for item in full["findings"]["review_candidates"]})

    def test_health_page_lists_strong_candidates_and_counts_advisory_ones(self):
        # 提示类候选健康页只写按 reason 的计数；强信号仍逐条列出，逐条明细由全项目 check 返回。
        repo, root = self.project("summary")
        self.capture(repo, root, "rule-a")
        self.capture(repo, root, "rule-b")
        (repo / "src" / "a.py").unlink()
        # b.py 的引用行原样下移一行：内容还在，只是行号失效，属于提示类。
        (repo / "src" / "b.py").write_text("# header\nB = 1\n", encoding="utf-8")

        code, receipt = self.capture(repo, root, "rule-c", "--check")
        self.assertEqual(0, code)
        self.assertEqual(1, receipt["check"]["review_candidate_counts"]["evidence_line_shifted"])

        lines = self.health_lines(root)
        self.assertTrue(any("[strong]" in line and "rule-a" in line and "source_missing" in line for line in lines))
        self.assertFalse(any("[advisory]" in line for line in lines), lines)
        summary = [line for line in lines if "advisory review candidates" in line]
        self.assertEqual(
            ["- [Advisory] advisory review candidates: evidence_line_shifted 1; "
             "run check --source-root with --changed <knowledge page> for one page's list; "
             "without --changed it lists every candidate and can be large"],
            summary,
        )
        page = next((root / "01-projects").glob("*/health-status.md")).read_text(encoding="utf-8")
        self.assertIn("## Current Risk Level\n\nHigh", page)

        # 健康日志与健康页同一口径：强信号逐条，提示类只记一行计数，日志不再随检查次数膨胀。
        log = next((root / "01-projects").glob("*/health-logs/2026-10.md")).read_text(encoding="utf-8")
        latest = log.rsplit("## Knowledge Health Check", 1)[1]
        self.assertIn("[strong]", latest)
        self.assertIn("source_missing", latest)
        self.assertNotIn("[advisory]", log)
        self.assertIn("- " + summary[0].removeprefix("- [Advisory] "), latest)

        _, full = self.run_cli("check", "--root", str(root), "--cwd", str(repo), "--source-root", str(repo),
                               "--today", "2026-10-26")
        shifted = [item for item in full["findings"]["review_candidates"]
                   if item["reason"] == "evidence_line_shifted"]
        self.assertEqual(["rule-b"], [item["knowledge_id"] for item in shifted])
        self.assertIn("src/b.py:L1 -> src/b.py:L2", shifted[0]["detail"])

    def test_advisory_candidates_alone_keep_risk_low(self):
        # 提示类的定义是“不必处理”：只有提示时健康页显示 Advisory 计数，风险仍为 Low。
        repo, root = self.project("advisory-only")
        self.capture(repo, root, "rule-b")
        (repo / "src" / "b.py").write_text("# header\nB = 1\n", encoding="utf-8")
        code, receipt = self.capture(repo, root, "rule-c", "--check")
        self.assertEqual(0, code)
        self.assertEqual({"evidence_line_shifted": 1}, receipt["check"]["review_candidate_counts"])
        page = next((root / "01-projects").glob("*/health-status.md")).read_text(encoding="utf-8")
        self.assertIn("## Current Risk Level\n\nLow", page)
        self.assertIn("- [Advisory] advisory review candidates: evidence_line_shifted 1", page)

    def test_pending_entities_are_advisory_and_do_not_trigger_regular(self):
        # pending 是生命周期规则要求的正式记录（未获批方案、未解决风险），不是知识缺陷：
        # 只显示 Advisory 计数，不抬风险，也不计入 Pending Confirmations（≥10 会触发 Regular）。
        repo, root = self.project("pending")
        for number in range(11):
            request = self.base / f"pending-{number}.json"
            request.write_text(json.dumps({
                "operation": "create", "knowledge_id": f"proposal-{number}", "scope": "project",
                "kind": "decision", "title": f"Proposal {number}", "body": f"Proposal {number} awaits review.",
                "evidence": [], "status": "pending",
            }), encoding="utf-8")
            code, receipt = self.run_cli("capture", "--root", str(root), "--cwd", str(repo), "--request",
                                         str(request), "--today", "2026-10-26", "--check")
            self.assertEqual(0, code)
            # 新页面数等其他阈值仍可能触发 Regular；这里只断言 pending 不再是触发原因。
            self.assertFalse(any("Pending" in reason for reason in receipt["check"]["findings"]["trigger_reasons"]))
        findings = receipt["check"]["findings"]
        self.assertEqual([], findings["pending_confirmations"])
        self.assertEqual(11, len(findings["pending_entities"]))
        page = next((root / "01-projects").glob("*/health-status.md")).read_text(encoding="utf-8")
        self.assertIn("## Current Risk Level\n\nLow", page)
        self.assertIn("- Pending Confirmations: 0", page)
        self.assertIn("- [Advisory] pending entities: 11; list them with context-read-path --status pending", page)
        self.assertNotIn("[Medium]", page)

    def test_without_flag_the_capture_response_is_unchanged(self):
        repo, root = self.project("plain")
        code, receipt = self.capture(repo, root, "rule-a")
        self.assertEqual(0, code)
        self.assertNotIn("check", receipt)

    def test_skipped_capture_runs_no_check(self):
        repo, root = self.project("skipped")
        self.capture(repo, root, "rule-a", "--check")
        before = self.health_lines(root)
        code, again = self.capture(repo, root, "rule-a", "--check")
        self.assertEqual(0, code)
        self.assertTrue(again["skipped"])
        self.assertEqual({"state": "not_run", "reason": "no_new_write"}, again["check"])
        self.assertEqual(before, self.health_lines(root))

    def test_check_failure_after_write_keeps_capture_successful(self):
        repo, root = self.project("failing")
        failure = TracebookError("LOCK_TIMEOUT", "scope lock busy", "check")
        with patch.object(tracebook_runner, "check", side_effect=failure):
            code, receipt = self.capture(repo, root, "rule-a", "--check")
        self.assertEqual(0, code)
        self.assertFalse(receipt["skipped"])
        self.assertTrue(any(path.endswith("rule-a.md") for path in receipt["new_paths"]))
        self.assertEqual("failed", receipt["check"]["state"])
        self.assertEqual("LOCK_TIMEOUT", receipt["check"]["error"]["code"])

    def test_closeout_example_reuses_a_completed_inline_check(self):
        repo, root = self.project("closeout")
        _, receipt = self.capture(repo, root, "rule-a", "--check")
        with patch.object(example, "run_health") as health:
            result = example.verify(receipt, root=root, cwd=repo, today="2026-10-26")
        health.assert_not_called()
        self.assertEqual("completed", result["verification"])
        self.assertEqual("capture", result["check"]["source"])
        self.assertEqual(receipt["check"]["findings"], result["check"]["response"]["findings"])

    def test_closeout_example_reruns_check_after_a_failed_inline_check(self):
        repo, root = self.project("rerun")
        _, receipt = self.capture(repo, root, "rule-a")
        receipt["check"] = {"state": "failed", "error": "scope lock busy"}
        result = example.verify(receipt, root=root, cwd=repo, today="2026-10-26")
        self.assertEqual("completed", result["verification"])
        self.assertNotIn("source", result["check"])

    def test_closeout_example_rejects_a_malformed_inline_check(self):
        repo, root = self.project("malformed")
        _, receipt = self.capture(repo, root, "rule-a")
        for inline in ("done", {"state": "unknown"}, {"state": "completed", "check_type": "Light"}):
            with self.subTest(inline=inline), patch.object(example, "run_health") as health:
                result = example.verify(dict(receipt, check=inline), root=root, cwd=repo, today="2026-10-26")
                self.assertEqual("receipt_validation", result["phase"])
                health.assert_not_called()


if __name__ == "__main__":
    unittest.main()
