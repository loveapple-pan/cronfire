"""Oracle cross-check and randomized property tests.

Oracle: an intentionally naive, independent implementation. It steps
through UTC one minute at a time, converts each instant to local wall
time, and checks the fields directly. In UTC-scan terms a nonexistent
wall time simply never appears (gap=skip) and an ambiguous wall time
appears twice (overlap=both), so the oracle is compared against
next_fire with exactly those policies. The production code instead
generates candidate wall times day by day and classifies them; the two
methods share only the parser (whose output sets are pinned exactly in
test_parsing.py), so agreement is meaningful evidence.
"""

import random
import unittest
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from cronfire import next_fire, next_fire_detailed, parse


def oracle(expr_text, after_naive_local, tz_name, count, max_days=400):
    expr = parse(expr_text)
    tz = ZoneInfo(tz_name)
    after_utc = after_naive_local.replace(tzinfo=tz).astimezone(timezone.utc)
    t = after_utc.replace(second=0, microsecond=0) + timedelta(minutes=1)
    deadline = t + timedelta(days=max_days)
    found = []
    while t <= deadline and len(found) < count:
        local = t.astimezone(tz)
        if (local.minute in expr.minutes and local.hour in expr.hours
                and local.month in expr.months
                and _oracle_day_matches(expr, local)):
            found.append(local)
        t += timedelta(minutes=1)
    return found


def _oracle_day_matches(expr, local):
    dom_match = local.day in expr.days_of_month
    dow_match = (local.weekday() + 1) % 7 in expr.days_of_week
    if len(expr.days_of_month) < 31 and len(expr.days_of_week) < 7:
        return dom_match or dow_match
    return dom_match and dow_match


ORACLE_CASES = [
    # (expression, tz, after, count) -- starts chosen so the oracle's
    # minute scan stays short while still crossing DST transitions.
    ("*/17 * * * *", "America/New_York", datetime(2026, 3, 8, 0, 0), 8),
    ("30 1 * * *", "America/New_York", datetime(2026, 10, 31), 4),
    ("30 2 * * *", "America/New_York", datetime(2026, 3, 6), 4),
    ("0 0 13 * FRI", "Europe/London", datetime(2026, 1, 1), 4),
    ("15 3 1,15 * *", "Australia/Sydney", datetime(2026, 3, 20), 3),
    ("45 23 * * SAT,SUN", "Asia/Shanghai", datetime(2026, 6, 5), 4),
    ("0 12 29 2 *", "UTC", datetime(2028, 1, 15), 1),
    ("7 4 * * MON-FRI", "Europe/Dublin", datetime(2026, 3, 27), 4),
    ("0 0 31 * *", "Pacific/Auckland", datetime(2026, 1, 30), 2),
    ("*/45 9-17 * * *", "Australia/Lord_Howe", datetime(2026, 10, 3, 8), 10),
    ("0 1 * * *", "Europe/London", datetime(2026, 10, 24), 4),
    ("0 3 * * *", "Pacific/Chatham", datetime(2026, 4, 4), 4),
]


class TestOracleCrossCheck(unittest.TestCase):
    def test_matches_brute_force_utc_scan(self):
        for expr, tz, after, count in ORACLE_CASES:
            with self.subTest(expr=expr, tz=tz, after=after):
                expected = oracle(expr, after, tz, count)
                self.assertEqual(len(expected), count,
                                 "oracle scan window too short for case")
                actual = next_fire(expr, after, tz, count,
                                   gap_policy="skip",
                                   overlap_policy="both")
                self.assertEqual(
                    [r.astimezone(timezone.utc) for r in actual],
                    [r.astimezone(timezone.utc) for r in expected])


class TestRandomizedProperties(unittest.TestCase):
    def test_invariants_hold_for_random_schedules(self):
        rng = random.Random(20261219)  # fixed seed: failures reproduce
        minute_fields = ["*", "*/5", "*/17", "0", "13", "7,23,41", "10-20/3"]
        hour_fields = ["*", "*/6", "0", "2", "9-17", "1,2,3"]
        dom_fields = ["*", "*", "1", "15", "28", "*/3"]
        dow_fields = ["*", "*", "MON-FRI", "SAT,SUN", "3"]
        zones = ["UTC", "America/New_York", "Europe/London",
                 "Australia/Sydney", "Australia/Lord_Howe",
                 "Asia/Shanghai", "Pacific/Chatham", "America/Santiago"]

        for case in range(150):
            expr_text = "{} {} {} * {}".format(
                rng.choice(minute_fields), rng.choice(hour_fields),
                rng.choice(dom_fields), rng.choice(dow_fields))
            tz = rng.choice(zones)
            after = datetime(rng.randint(2025, 2027), rng.randint(1, 12),
                             rng.randint(1, 28), rng.randint(0, 23),
                             rng.randint(0, 59))
            gap = rng.choice(["skip", "shift-forward"])
            overlap = rng.choice(["first", "second", "both"])
            expr = parse(expr_text)
            with self.subTest(case=case, expr=expr_text, tz=tz,
                              after=after, gap=gap, overlap=overlap):
                results = next_fire_detailed(
                    expr, after, tz, 5, gap_policy=gap,
                    overlap_policy=overlap)
                self.assertEqual(len(results), 5)
                instants_utc = [r.utc for r in results]
                # Strictly increasing: sorted, no duplicate instants
                # (overlap=both may repeat a wall time, never an instant).
                self.assertEqual(instants_utc, sorted(instants_utc))
                self.assertEqual(len(set(instants_utc)), 5)
                after_utc = after.replace(
                    tzinfo=ZoneInfo(tz)).astimezone(timezone.utc)
                for r in results:
                    self.assertGreater(r.utc, after_utc)
                    self.assertEqual(r.instant.second, 0)
                    self.assertEqual(r.instant.microsecond, 0)
                    # The intended wall time always matches the schedule.
                    self.assertTrue(expr.matches_wall(r.wall_time),
                                    f"{r.wall_time} !~ {expr_text}")
                    if r.status == "gap-shifted":
                        self.assertNotEqual(
                            r.instant.replace(tzinfo=None), r.wall_time)
                    else:
                        self.assertEqual(
                            r.instant.replace(tzinfo=None), r.wall_time)


if __name__ == "__main__":
    unittest.main()
