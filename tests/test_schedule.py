"""Scheduling semantics: strictly-after, dom/dow OR rule, leap years,
month lengths, year boundary, bounded no-match search."""

import time
import unittest
from datetime import datetime, timezone

from cronfire import NoMatchError, next_fire


def iso(results):
    return [r.isoformat() for r in results]


class TestBasicScheduling(unittest.TestCase):
    def test_every_minute_strictly_after(self):
        after = datetime(2026, 6, 15, 10, 0, 0)
        self.assertEqual(iso(next_fire("* * * * *", after, "UTC", 3)), [
            "2026-06-15T10:01:00+00:00",
            "2026-06-15T10:02:00+00:00",
            "2026-06-15T10:03:00+00:00",
        ])

    def test_after_with_seconds_and_microseconds(self):
        after = datetime(2026, 6, 15, 10, 0, 30, 500000)
        self.assertEqual(iso(next_fire("* * * * *", after, "UTC", 1)),
                         ["2026-06-15T10:01:00+00:00"])

    def test_exact_fire_instant_is_excluded(self):
        after = datetime(2026, 6, 15, 9, 30, tzinfo=timezone.utc)
        self.assertEqual(iso(next_fire("30 9 * * *", after, "UTC", 1)),
                         ["2026-06-16T09:30:00+00:00"])

    def test_seconds_always_zero(self):
        results = next_fire("*/7 */5 * * *", datetime(2026, 1, 1), "UTC", 50)
        self.assertTrue(all(r.second == 0 and r.microsecond == 0
                            for r in results))

    def test_aware_after_in_another_zone(self):
        # 12:00 UTC == 07:00 in New York (EST); next 09:00 NY is same day.
        after = datetime(2026, 1, 15, 12, 0, tzinfo=timezone.utc)
        self.assertEqual(
            iso(next_fire("0 9 * * *", after, "America/New_York", 1)),
            ["2026-01-15T09:00:00-05:00"])

    def test_weekday_schedule_skips_weekend(self):
        # 2026-01-02 is a Friday; after Friday 09:00 the next weekday
        # 09:00 is Monday 2026-01-05.
        after = datetime(2026, 1, 2, 9, 0)
        self.assertEqual(iso(next_fire("0 9 * * MON-FRI", after, "UTC", 1)),
                         ["2026-01-05T09:00:00+00:00"])

    def test_sunday_via_7(self):
        after = datetime(2026, 1, 3, 12, 0)  # Saturday
        self.assertEqual(iso(next_fire("0 0 * * 7", after, "UTC", 1)),
                         ["2026-01-04T00:00:00+00:00"])

    def test_year_boundary(self):
        after = datetime(2026, 12, 31, 23, 59)
        self.assertEqual(iso(next_fire("59 23 31 12 *", after, "UTC", 1)),
                         ["2027-12-31T23:59:00+00:00"])
        after = datetime(2026, 12, 31, 23, 0)
        self.assertEqual(iso(next_fire("0 0 1 1 *", after, "UTC", 1)),
                         ["2027-01-01T00:00:00+00:00"])


class TestDomDowOrSemantics(unittest.TestCase):
    """Vixie rule: both day fields restricted -> either may match."""

    def test_thirteenth_or_friday(self):
        # January 2026: Fridays are 2, 9, 16, 23, 30; the 13th is Tuesday.
        after = datetime(2026, 1, 1)
        self.assertEqual(iso(next_fire("0 0 13 * FRI", after, "UTC", 4)), [
            "2026-01-02T00:00:00+00:00",
            "2026-01-09T00:00:00+00:00",
            "2026-01-13T00:00:00+00:00",
            "2026-01-16T00:00:00+00:00",
        ])

    def test_only_dom_restricted(self):
        after = datetime(2026, 1, 1)
        self.assertEqual(iso(next_fire("0 0 13 * *", after, "UTC", 2)), [
            "2026-01-13T00:00:00+00:00",
            "2026-02-13T00:00:00+00:00",
        ])

    def test_only_dow_restricted(self):
        after = datetime(2026, 1, 1)  # Thursday
        self.assertEqual(iso(next_fire("0 0 * * FRI", after, "UTC", 2)), [
            "2026-01-02T00:00:00+00:00",
            "2026-01-09T00:00:00+00:00",
        ])

    def test_full_coverage_field_is_unrestricted(self):
        # Documented choice: "1-31" covers every day, so it does not
        # trigger the OR rule; only Mondays fire.
        after = datetime(2026, 1, 1)
        self.assertEqual(iso(next_fire("0 0 1-31 * MON", after, "UTC", 2)), [
            "2026-01-05T00:00:00+00:00",
            "2026-01-12T00:00:00+00:00",
        ])
        self.assertEqual(iso(next_fire("0 0 */1 * MON", after, "UTC", 1)),
                         ["2026-01-05T00:00:00+00:00"])

    def test_stepped_dom_is_restricted_and_ors(self):
        # "*/2" dom = odd days, restricted, so odd-day OR Monday.
        after = datetime(2026, 1, 1)  # Thu; Jan 1 00:00 itself excluded
        self.assertEqual(iso(next_fire("0 0 */2 * MON", after, "UTC", 3)), [
            "2026-01-03T00:00:00+00:00",  # Saturday, odd day
            "2026-01-05T00:00:00+00:00",  # Monday, odd day
            "2026-01-07T00:00:00+00:00",  # Wednesday, odd day
        ])


class TestLeapAndMonthLengths(unittest.TestCase):
    def test_feb_29(self):
        after = datetime(2025, 1, 1)
        self.assertEqual(iso(next_fire("0 0 29 2 *", after, "UTC", 3)), [
            "2028-02-29T00:00:00+00:00",
            "2032-02-29T00:00:00+00:00",
            "2036-02-29T00:00:00+00:00",
        ])

    def test_century_non_leap_year(self):
        # 2100 is not a leap year: after Feb 2096 the next Feb 29 is 2104.
        after = datetime(2096, 3, 1)
        self.assertEqual(iso(next_fire("0 0 29 2 *", after, "UTC", 1)),
                         ["2104-02-29T00:00:00+00:00"])

    def test_31st_skips_short_months(self):
        after = datetime(2026, 1, 31, 0, 0)
        self.assertEqual(iso(next_fire("0 0 31 * *", after, "UTC", 3)), [
            "2026-03-31T00:00:00+00:00",
            "2026-05-31T00:00:00+00:00",
            "2026-07-31T00:00:00+00:00",
        ])

    def test_april_31_never_fires_but_may_31_does(self):
        after = datetime(2026, 4, 1)
        self.assertEqual(iso(next_fire("0 0 31 * *", after, "UTC", 1)),
                         ["2026-05-31T00:00:00+00:00"])


class TestNoMatchTerminates(unittest.TestCase):
    def test_february_30(self):
        start = time.monotonic()
        with self.assertRaises(NoMatchError) as ctx:
            next_fire("0 0 30 2 *", datetime(2026, 1, 1), "UTC", 1)
        self.assertIn("within 10 years", str(ctx.exception))
        self.assertLess(time.monotonic() - start, 2.0)

    def test_april_31_only(self):
        with self.assertRaises(NoMatchError):
            next_fire("0 0 31 4 *", datetime(2026, 1, 1), "UTC", 1)

    def test_impossible_dom_dow_combination_still_ors(self):
        # Feb 30 OR Monday: Mondays in February fire, so this matches.
        after = datetime(2026, 1, 15)
        results = next_fire("0 0 30 2 MON", after, "UTC", 2)
        self.assertEqual([r.day for r in results], [2, 9])  # Feb 2026 Mondays
        self.assertTrue(all(r.month == 2 for r in results))

    def test_partial_count_then_no_match(self):
        # One Feb 29 exists before the horizon logic would need the next;
        # asking for more than the representable range allows must raise,
        # not hang or return a short list silently.
        with self.assertRaises(NoMatchError):
            next_fire("0 0 29 2 *", datetime(9990, 1, 1), "UTC", 5)


if __name__ == "__main__":
    unittest.main()
