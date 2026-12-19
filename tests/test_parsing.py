"""Parsing: valid grammar expands to exact sets; invalid grammar is
rejected with a specific message naming the field and the problem."""

import unittest

from cronfire import CronError, parse


class TestValidParsing(unittest.TestCase):
    def test_wildcards(self):
        e = parse("* * * * *")
        self.assertEqual(e.minutes, frozenset(range(60)))
        self.assertEqual(e.hours, frozenset(range(24)))
        self.assertEqual(e.days_of_month, frozenset(range(1, 32)))
        self.assertEqual(e.months, frozenset(range(1, 13)))
        self.assertEqual(e.days_of_week, frozenset(range(7)))

    def test_lists_ranges_steps(self):
        e = parse("*/15 9-17/2 1,15 JAN-MAR MON-FRI")
        self.assertEqual(e.minutes, frozenset({0, 15, 30, 45}))
        self.assertEqual(e.hours, frozenset({9, 11, 13, 15, 17}))
        self.assertEqual(e.days_of_month, frozenset({1, 15}))
        self.assertEqual(e.months, frozenset({1, 2, 3}))
        self.assertEqual(e.days_of_week, frozenset({1, 2, 3, 4, 5}))

    def test_step_forms(self):
        self.assertEqual(parse("5/20 * * * *").minutes, frozenset({5, 25, 45}))
        self.assertEqual(parse("1-10/3 * * * *").minutes, frozenset({1, 4, 7, 10}))
        self.assertEqual(parse("*/1 * * * *").minutes, frozenset(range(60)))
        # A step larger than the range is legal and yields just the start.
        self.assertEqual(parse("*/9999 * * * *").minutes, frozenset({0}))

    def test_names_case_insensitive(self):
        e = parse("0 9 * jan mon")
        self.assertEqual(e.months, frozenset({1}))
        self.assertEqual(e.days_of_week, frozenset({1}))
        e = parse("0 9 * Dec Sat")
        self.assertEqual(e.months, frozenset({12}))
        self.assertEqual(e.days_of_week, frozenset({6}))

    def test_name_ranges_and_steps(self):
        self.assertEqual(parse("0 0 * JAN-JUN/2 *").months, frozenset({1, 3, 5}))
        self.assertEqual(parse("0 0 * * MON-FRI/2").days_of_week,
                         frozenset({1, 3, 5}))

    def test_sunday_is_both_0_and_7(self):
        self.assertEqual(parse("0 0 * * 0").days_of_week, frozenset({0}))
        self.assertEqual(parse("0 0 * * 7").days_of_week, frozenset({0}))
        self.assertEqual(parse("0 0 * * 5-7").days_of_week, frozenset({5, 6, 0}))
        self.assertEqual(parse("0 0 * * 0-7").days_of_week, frozenset(range(7)))
        # "MON/2" means MON-7/2 before normalisation, so Sunday is included.
        self.assertEqual(parse("0 0 * * MON/2").days_of_week,
                         frozenset({1, 3, 5, 0}))

    def test_duplicates_and_unordered_lists_dedupe(self):
        self.assertEqual(parse("30,5,30,5 * * * *").minutes, frozenset({5, 30}))

    def test_leading_zeros_and_extra_whitespace(self):
        e = parse("  05\t09   *  * *  ")
        self.assertEqual(e.minutes, frozenset({5}))
        self.assertEqual(e.hours, frozenset({9}))

    def test_shortcuts(self):
        self.assertEqual(parse("@hourly").minutes, frozenset({0}))
        self.assertEqual(parse("@hourly").hours, frozenset(range(24)))
        for shortcut in ("@daily", "@midnight"):
            e = parse(shortcut)
            self.assertEqual((e.minutes, e.hours), (frozenset({0}), frozenset({0})))
        self.assertEqual(parse("@weekly").days_of_week, frozenset({0}))
        self.assertEqual(parse("@monthly").days_of_month, frozenset({1}))
        for shortcut in ("@yearly", "@annually"):
            e = parse(shortcut)
            self.assertEqual((e.days_of_month, e.months),
                             (frozenset({1}), frozenset({1})))
        self.assertEqual(parse("@DAILY").hours, frozenset({0}))


class TestInvalidParsing(unittest.TestCase):
    def assertRejected(self, expr, fragment):
        with self.assertRaises(CronError) as ctx:
            parse(expr)
        self.assertIn(fragment, str(ctx.exception),
                      f"{expr!r} error should mention {fragment!r}")

    def test_empty_and_wrong_field_count(self):
        self.assertRejected("", "empty")
        self.assertRejected("   ", "empty")
        self.assertRejected("* * * *", "expected 5 fields")
        self.assertRejected("* * * * * *", "seconds or year")
        self.assertRejected("0 0 1 1 * 2027", "expected 5 fields")

    def test_out_of_range_each_field(self):
        self.assertRejected("60 * * * *", "minute")
        self.assertRejected("60 * * * *", "out of range 0-59")
        self.assertRejected("* 24 * * *", "hour")
        self.assertRejected("* * 0 * *", "day-of-month")
        self.assertRejected("* * 32 * *", "day-of-month")
        self.assertRejected("* * * 0 *", "month")
        self.assertRejected("* * * 13 *", "month")
        self.assertRejected("* * * * 8", "day-of-week")
        self.assertRejected("0-60 * * * *", "out of range")
        self.assertRejected("* * * * 5-8", "out of range")

    def test_bad_steps(self):
        self.assertRejected("*/0 * * * *", "step must be at least 1")
        self.assertRejected("*/-1 * * * *", "step must be positive")
        self.assertRejected("*/x * * * *", "not a positive integer")
        self.assertRejected("5/ * * * *", "missing step")
        self.assertRejected("/5 * * * *", "missing value")
        self.assertRejected("5/2/3 * * * *", "more than one '/'")

    def test_reversed_ranges_do_not_wrap(self):
        self.assertRejected("5-2 * * * *", "reversed range")
        self.assertRejected("0 0 * * SAT-SUN", "reversed range")
        self.assertRejected("0 0 * * MON-SUN", "reversed range")
        self.assertRejected("0 0 * DEC-JAN *", "reversed range")

    def test_unknown_and_misplaced_names(self):
        self.assertRejected("0 0 * FOO *", "unknown name 'FOO'")
        self.assertRejected("0 0 * * FUNDAY", "unknown name")
        self.assertRejected("JAN * * * *", "names are not allowed")
        self.assertRejected("0 0 * JANUARY *", "unknown name")
        self.assertRejected("0 0 * 1-MAR *", "mixes a name and a number")
        self.assertRejected("0 0 * * MON-5", "mixes a name and a number")

    def test_empty_list_items(self):
        self.assertRejected("1,,2 * * * *", "empty list item")
        self.assertRejected(",1 * * * *", "empty list item")
        self.assertRejected("1, * * * *", "empty list item")

    def test_malformed_tokens(self):
        for expr in ("+5 * * * *", "5.5 * * * *", "0x10 * * * *",
                     "5a * * * *", "** * * * *", "-5 * * * *",
                     "5- * * * *", "*-5 * * * *", "5-* * * * *",
                     "5--3 * * * *", "1-2-3 * * * *"):
            with self.subTest(expr=expr):
                with self.assertRaises(CronError):
                    parse(expr)

    def test_quartz_extensions_rejected_explicitly(self):
        self.assertRejected("0 0 L * *", "Quartz")
        self.assertRejected("0 0 15W * *", "Quartz")
        self.assertRejected("0 0 ? * MON", "Quartz")
        self.assertRejected("0 0 * * 5#3", "Quartz")
        self.assertRejected("0 0 * * 5L", "Quartz")

    def test_shortcut_errors(self):
        self.assertRejected("@reboot", "@reboot is not supported")
        self.assertRejected("@every 5m", "unknown shortcut")
        self.assertRejected("@daily extra", "no additional fields")
        self.assertRejected("@", "unknown shortcut")

    def test_huge_numbers_rejected_before_int_conversion(self):
        self.assertRejected("99999 * * * *", "unreasonably large")
        self.assertRejected("*/99999 * * * *", "unreasonably large")
        # 4 digits is parsed, then range-checked:
        self.assertRejected("9999 * * * *", "out of range")


if __name__ == "__main__":
    unittest.main()
