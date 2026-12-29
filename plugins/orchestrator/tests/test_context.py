import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "context.py"


class LogContextTests(unittest.TestCase):
    def summarize(self, log, exit_code, max_bytes=2500):
        with tempfile.TemporaryDirectory(prefix="orchestrator-context-") as directory:
            path = Path(directory) / "tests.log"
            path.write_bytes(log)
            result = subprocess.run(
                [sys.executable, "-B", str(SCRIPT), str(path), "--exit-code", str(exit_code),
                 "--revision", "test-candidate"], capture_output=True, timeout=5,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertLess(len(result.stdout), max_bytes)
            summary = json.loads(result.stdout)
            self.assertEqual(summary["path"], str(path))
            self.assertEqual(summary["revision"], "test-candidate")
            self.assertEqual(summary["exit_code"], exit_code)
            return summary

    def test_large_log_keeps_first_failure_context_and_final_test_counts(self):
        log = (b"numerous routine entries\n" * 100_000 + b"nearby context\n"
               + b"FAIL: test_original\ntrace line\n" + b"x" * 2_000_000 + b"\n"
               + b"ERROR: subsequent failure\nRan 12 tests in 0.4s\nFAILED (failures=1, errors=1, skipped=1)\n")
        result = self.summarize(log, 1)
        self.assertEqual(result["tests"], {"passed": 9, "failed": 2})
        self.assertEqual(result["failure"]["line"], 100_002)
        context = result["failure"]["context"]
        self.assertIn("nearby context", context)
        self.assertIn("FAIL: test_original", context)
        self.assertIn("trace line", context)
        self.assertNotIn("ERROR: subsequent failure", context)

    def test_recognizes_pytest_counts_but_does_not_guess_unknown_results(self):
        summary = self.summarize(b"==== 2 failed, 21 passed, 1 skipped in 4.12s ====\n", 1)
        self.assertEqual(summary["tests"], {"passed": 21, "failed": 2})
        summary = self.summarize(b"runner ended with code 7\nsummary varies by host\n", 7)
        self.assertNotIn("tests", summary)
        self.assertNotIn("failure", summary)

    def test_counts_all_completed_reports_including_quiet_pytest(self):
        log = (b"Ran 106 tests in 4.12s\n\nOK (skipped=1)\n"
               b"Ran 9 tests in 0.21s\n\nOK\n"
               b"Ran 2 tests in 0.05s\n\nOK\n"
               b"FAIL: first relevant failure\n"
               b"2 failed, 5 passed, 1 warning in 1.10s\n"
               b"Ran 20 tests in 0.21s\n")
        summary = self.summarize(log, 1)
        self.assertEqual(summary["tests"], {"passed": 121, "failed": 2})
        self.assertEqual(summary["failure"]["line"], 10)
