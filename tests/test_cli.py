"""CLI: exact stdout for the documented examples, exit codes for errors."""

import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def run_cli(*args):
    return subprocess.run(
        [sys.executable, "-m", "cronfire", *args],
        cwd=ROOT, capture_output=True, text=True, timeout=30,
    )


class TestCli(unittest.TestCase):
    def test_basic_output_one_iso_line_per_fire(self):
        proc = run_cli("30 2 * * *", "--after", "2026-03-07T00:00:00",
                       "--tz", "America/New_York", "--count", "3")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(proc.stdout.splitlines(), [
            "2026-03-07T02:30:00-05:00",
            "2026-03-08T03:30:00-04:00",
            "2026-03-09T02:30:00-04:00",
        ])

    def test_explain_shows_dst_treatment(self):
        proc = run_cli("30 2 * * *", "--after", "2026-03-07T00:00:00",
                       "--tz", "America/New_York", "--count", "2",
                       "--explain")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("[normal]", proc.stdout)
        self.assertIn("[gap-shifted]", proc.stdout)
        self.assertIn("wall 2026-03-08T02:30", proc.stdout)
        self.assertIn("utc 2026-03-08T07:30:00Z", proc.stdout)

    def test_overlap_both_via_cli(self):
        proc = run_cli("30 1 * * *", "--after", "2026-10-31T00:00:00",
                       "--tz", "America/New_York", "--count", "3",
                       "--overlap-policy", "both")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(proc.stdout.splitlines(), [
            "2026-10-31T01:30:00-04:00",
            "2026-11-01T01:30:00-04:00",
            "2026-11-01T01:30:00-05:00",
        ])

    def test_after_with_z_suffix_and_shortcut(self):
        proc = run_cli("@daily", "--after", "2026-01-01T00:00:00Z",
                       "--count", "2")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(proc.stdout.splitlines(), [
            "2026-01-02T00:00:00+00:00",
            "2026-01-03T00:00:00+00:00",
        ])

    def test_invalid_expression_exit_2(self):
        proc = run_cli("99 * * * *")
        self.assertEqual(proc.returncode, 2)
        self.assertIn("minute", proc.stderr)
        self.assertEqual(proc.stdout, "")

    def test_reboot_exit_2_with_explanation(self):
        proc = run_cli("@reboot")
        self.assertEqual(proc.returncode, 2)
        self.assertIn("not supported", proc.stderr)

    def test_no_match_exit_1(self):
        proc = run_cli("0 0 30 2 *", "--after", "2026-01-01T00:00:00")
        self.assertEqual(proc.returncode, 1)
        self.assertIn("no fire time", proc.stderr)

    def test_bad_tz_and_bad_after_exit_2(self):
        self.assertEqual(run_cli("* * * * *", "--tz", "Nowhere/Special")
                         .returncode, 2)
        proc = run_cli("* * * * *", "--after", "next tuesday")
        self.assertEqual(proc.returncode, 2)
        self.assertIn("ISO 8601", proc.stderr)

    def test_bad_count_and_policy_exit_2(self):
        self.assertEqual(run_cli("* * * * *", "--count", "0").returncode, 2)
        self.assertEqual(
            run_cli("* * * * *", "--gap-policy", "rewind").returncode, 2)


if __name__ == "__main__":
    unittest.main()
