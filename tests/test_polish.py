import unittest
from datetime import datetime, timedelta, timezone, tzinfo

from cronfire import CronError, next_fire, next_fire_detailed
from cronfire.core import CronExpression


def expr(**kw):
    base = dict(source="x", minutes=frozenset({0}), hours=frozenset({0}),
                days_of_month=frozenset({1}), months=frozenset({1}),
                days_of_week=frozenset({0}))
    base.update(kw)
    return CronExpression(**base)


class HandBuiltExpression(unittest.TestCase):
    def test_out_of_range_minute_is_cron_error(self):
        with self.assertRaises(CronError):
            next_fire(expr(minutes=frozenset({99})), datetime(2026, 1, 1))

    def test_non_integer_values_are_cron_error(self):
        with self.assertRaises(CronError):
            next_fire(expr(hours=frozenset({"9"})), datetime(2026, 1, 1))

    def test_bool_values_are_cron_error(self):
        with self.assertRaises(CronError):
            next_fire(expr(minutes=frozenset({True})), datetime(2026, 1, 1))

    def test_empty_field_is_no_match_not_hang(self):
        from cronfire import NoMatchError
        with self.assertRaises(NoMatchError):
            next_fire(expr(months=frozenset()), datetime(2026, 1, 1))


class BrokenTzinfo(unittest.TestCase):
    def test_no_offset_tzinfo_is_cron_error(self):
        class Bad(tzinfo):
            def utcoffset(self, dt):
                return None
            def dst(self, dt):
                return None
            def tzname(self, dt):
                return "Bad"
        with self.assertRaises(CronError):
            next_fire("0 0 * * *", datetime(2026, 1, 1), Bad())

    def test_fixed_offset_tzinfo_works(self):
        tz = timezone(timedelta(hours=14))
        self.assertEqual(
            next_fire("0 0 * * *", datetime(2026, 1, 1), tz, 1)[0].isoformat(),
            "2026-01-02T00:00:00+14:00")


class GapNote(unittest.TestCase):
    def test_apia_shifted_note_names_the_day(self):
        # Noon on the skipped 2011-12-30 shifts to noon on 2011-12-31,
        # colliding with that day's real noon job: one normal fire.
        results = next_fire_detailed(
            "0 12 * * *", datetime(2011, 12, 29, 13), "Pacific/Apia", 2)
        self.assertEqual(results[0].instant.isoformat(),
                         "2011-12-31T12:00:00+14:00")
        self.assertEqual(results[0].status, "normal")


if __name__ == "__main__":
    unittest.main()
