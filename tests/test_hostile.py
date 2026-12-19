"""Hostile input: oversized, non-ASCII, wrong types, absurd arguments.
Everything must fail fast with a clear CronError, never hang or crash
with an unrelated exception type."""

import time
import unittest
from datetime import date, datetime

from cronfire import CronError, NoMatchError, next_fire, parse

AFTER = datetime(2026, 1, 1)


class TestHostileExpressions(unittest.TestCase):
    def test_oversized_expression_rejected_fast(self):
        huge = "* " * 50000 + "* * * *"
        start = time.monotonic()
        with self.assertRaises(CronError) as ctx:
            parse(huge)
        self.assertIn("limit is 512", str(ctx.exception))
        self.assertLess(time.monotonic() - start, 1.0)

    def test_digit_flood_rejected(self):
        with self.assertRaises(CronError):
            parse("9" * 500 + " * * * *")
        with self.assertRaises(CronError):
            parse("*/" + "9" * 500 + " * * * *")

    def test_non_ascii_and_control_characters(self):
        for expr in ("0 0 * * 日", "0 0 * * ☀", "０ 0 * * *",
                     "0 0 * * *\x00", "\x00", "0\x000 * * * *"):
            with self.subTest(expr=expr):
                with self.assertRaises(CronError):
                    parse(expr)

    def test_wrong_types(self):
        for bad in (None, 42, 3.5, ["* * * * *"], b"* * * * *", object()):
            with self.subTest(bad=type(bad).__name__):
                with self.assertRaises(CronError):
                    parse(bad)

    def test_no_eval_anywhere(self):
        for expr in ("__import__('os') * * * *", "$(reboot) * * * *",
                     "`id` * * * *", "0 0 * * *; rm -rf /"):
            with self.subTest(expr=expr):
                with self.assertRaises(CronError):
                    parse(expr)

    def test_long_but_legal_list_within_cap(self):
        expr = ",".join(["0"] * 200) + " * * * *"
        self.assertLessEqual(len(expr), 512)
        self.assertEqual(parse(expr).minutes, frozenset({0}))


class TestHostileArguments(unittest.TestCase):
    def test_bad_count(self):
        for bad in (0, -1, 1001, 10 ** 9, 1.5, "3", None, True):
            with self.subTest(count=bad):
                with self.assertRaises(CronError):
                    next_fire("* * * * *", AFTER, "UTC", bad)

    def test_bad_policies(self):
        with self.assertRaises(CronError):
            next_fire("* * * * *", AFTER, "UTC", 1, gap_policy="shift")
        with self.assertRaises(CronError):
            next_fire("* * * * *", AFTER, "UTC", 1, overlap_policy="BOTH")
        with self.assertRaises(CronError):
            next_fire("* * * * *", AFTER, "UTC", 1, gap_policy=None)

    def test_bad_timezone(self):
        for bad in ("Not/AZone", "", "../etc/passwd", "America/New_York ",
                    123, None, "x" * 200):
            with self.subTest(tz=bad):
                with self.assertRaises(CronError):
                    next_fire("* * * * *", AFTER, bad, 1)

    def test_bad_after(self):
        for bad in ("2026-01-01", date(2026, 1, 1), None, 0):
            with self.subTest(after=bad):
                with self.assertRaises(CronError):
                    next_fire("* * * * *", bad, "UTC", 1)

    def test_datetime_range_edges_do_not_crash(self):
        with self.assertRaises(NoMatchError):
            next_fire("0 0 * * *", datetime(9999, 12, 31, 23, 59),
                      "UTC", 1)
        with self.assertRaises(NoMatchError):
            next_fire("0 0 * * *", datetime(9999, 12, 31, 12, 0),
                      "Pacific/Kiritimati", 5)
        # The far past still works.
        results = next_fire("0 0 1 1 *", datetime(1, 1, 1), "UTC", 1)
        self.assertEqual(results[0].year, 2)


if __name__ == "__main__":
    unittest.main()
