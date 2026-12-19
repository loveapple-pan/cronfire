"""DST behaviour: spring-forward gaps and fall-back overlaps, in both
hemispheres, with 30/45-minute offsets, negative DST and a skipped day.

Reference transitions (IANA tzdata):
- America/New_York 2026: forward Sun 2026-03-08 02:00->03:00,
  back Sun 2026-11-01 02:00->01:00.
- Europe/London 2026: forward 2026-03-29 01:00->02:00,
  back 2026-10-25 02:00->01:00.
- Australia/Sydney 2026: back 2026-04-05 03:00->02:00,
  forward 2026-10-04 02:00->03:00.
- Australia/Lord_Howe: 30-minute DST; back 2026-04-05, forward 2026-10-04.
- Pacific/Chatham: +12:45/+13:45; back 2026-04-05, forward 2026-09-27.
- Pacific/Apia skipped 2011-12-30 entirely (-10:00 -> +14:00).
"""

import unittest
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from cronfire import next_fire, next_fire_detailed

NY = "America/New_York"


def iso(results):
    return [r.isoformat() for r in results]


class TestSpringForwardGap(unittest.TestCase):
    def test_shift_forward_is_default(self):
        after = datetime(2026, 3, 7)
        results = next_fire_detailed("30 2 * * *", after, NY, 3)
        self.assertEqual(iso([r.instant for r in results]), [
            "2026-03-07T02:30:00-05:00",
            "2026-03-08T03:30:00-04:00",  # 02:30 did not exist; +1h gap
            "2026-03-09T02:30:00-04:00",
        ])
        self.assertEqual([r.status for r in results],
                         ["normal", "gap-shifted", "normal"])
        self.assertEqual(results[1].wall_time, datetime(2026, 3, 8, 2, 30))
        self.assertEqual(results[1].utc.isoformat(),
                         "2026-03-08T07:30:00+00:00")

    def test_skip_policy(self):
        after = datetime(2026, 3, 7)
        self.assertEqual(
            iso(next_fire("30 2 * * *", after, NY, 3, gap_policy="skip")), [
                "2026-03-07T02:30:00-05:00",
                "2026-03-09T02:30:00-04:00",
                "2026-03-10T02:30:00-04:00",
            ])

    def test_gap_edges(self):
        # 02:00 is the first nonexistent minute; 03:00 exists.
        after = datetime(2026, 3, 8)
        results = next_fire_detailed("0 2,3 * * *", after, NY, 2)
        # 02:00 shifts to 03:00 and collides with the real 03:00 job:
        # one fire, reported as the ordinary one.
        self.assertEqual(iso([r.instant for r in results]), [
            "2026-03-08T03:00:00-04:00",
            "2026-03-09T02:00:00-04:00",
        ])
        self.assertEqual(results[0].status, "normal")

    def test_shifted_job_colliding_with_real_job_fires_once(self):
        after = datetime(2026, 3, 7)
        results = next_fire("30 2,3 * * *", after, NY, 4)
        self.assertEqual(iso(results), [
            "2026-03-07T02:30:00-05:00",
            "2026-03-07T03:30:00-05:00",
            "2026-03-08T03:30:00-04:00",  # shifted 02:30 == real 03:30
            "2026-03-09T02:30:00-04:00",
        ])
        self.assertEqual(len(set(results)), 4)

    def test_after_inside_the_shifted_window(self):
        # It is already 03:15 EDT on gap day; the 02:30 job, shifted to
        # 03:30, is still in the future and must not be missed even
        # though its intended wall time is "earlier" than now.
        after = datetime(2026, 3, 8, 3, 15, tzinfo=ZoneInfo(NY))
        self.assertEqual(iso(next_fire("30 2 * * *", after, NY, 1)),
                         ["2026-03-08T03:30:00-04:00"])

    def test_yearly_job_on_gap_day(self):
        after = datetime(2026, 1, 1)
        self.assertEqual(iso(next_fire("30 2 8 3 *", after, NY, 1)),
                         ["2026-03-08T03:30:00-04:00"])
        # With skip, the next March 8 is in 2027 (DST starts Mar 14 then).
        self.assertEqual(
            iso(next_fire("30 2 8 3 *", after, NY, 1, gap_policy="skip")),
            ["2027-03-08T02:30:00-05:00"])

    def test_london_and_dublin_gap(self):
        after = datetime(2026, 3, 28)
        self.assertEqual(
            iso(next_fire("30 1 * * *", after, "Europe/London", 2)), [
                "2026-03-28T01:30:00+00:00",
                "2026-03-29T02:30:00+01:00",
            ])
        # Europe/Dublin has negative DST in tzdata; the wall-clock
        # behaviour must still be a plain spring-forward gap.
        self.assertEqual(
            iso(next_fire("30 1 * * *", after, "Europe/Dublin", 2)), [
                "2026-03-28T01:30:00+00:00",
                "2026-03-29T02:30:00+01:00",
            ])


class TestFallBackOverlap(unittest.TestCase):
    def test_first_is_default(self):
        after = datetime(2026, 10, 31)
        results = next_fire_detailed("30 1 * * *", after, NY, 3)
        self.assertEqual(iso([r.instant for r in results]), [
            "2026-10-31T01:30:00-04:00",
            "2026-11-01T01:30:00-04:00",  # first (EDT) occurrence
            "2026-11-02T01:30:00-05:00",
        ])
        self.assertEqual(results[1].status, "overlap-first")

    def test_second_policy(self):
        after = datetime(2026, 10, 31)
        results = next_fire_detailed("30 1 * * *", after, NY, 3,
                                     overlap_policy="second")
        self.assertEqual(iso([r.instant for r in results]), [
            "2026-10-31T01:30:00-04:00",
            "2026-11-01T01:30:00-05:00",  # second (EST) occurrence
            "2026-11-02T01:30:00-05:00",
        ])
        self.assertEqual(results[1].status, "overlap-second")

    def test_both_policy(self):
        after = datetime(2026, 10, 31)
        results = next_fire_detailed("30 1 * * *", after, NY, 4,
                                     overlap_policy="both")
        self.assertEqual(iso([r.instant for r in results]), [
            "2026-10-31T01:30:00-04:00",
            "2026-11-01T01:30:00-04:00",
            "2026-11-01T01:30:00-05:00",
            "2026-11-02T01:30:00-05:00",
        ])
        self.assertEqual([r.status for r in results],
                         ["normal", "overlap-first", "overlap-second",
                          "normal"])

    def test_both_interleaves_in_utc_order(self):
        after = datetime(2026, 11, 1, 0, 0)
        results = next_fire("0,30 1,2 * * *", after, NY, 5,
                            overlap_policy="both")
        self.assertEqual(iso(results), [
            "2026-11-01T01:00:00-04:00",
            "2026-11-01T01:30:00-04:00",
            "2026-11-01T01:00:00-05:00",
            "2026-11-01T01:30:00-05:00",
            "2026-11-01T02:00:00-05:00",
        ])

    def test_after_first_occurrence_second_still_found(self):
        # Now is 01:15 EDT (first pass). The 01:00 job's second
        # occurrence (01:00 EST) is in the future despite its wall
        # time looking earlier than now.
        after = datetime(2026, 11, 1, 1, 15, tzinfo=ZoneInfo(NY))  # fold=0
        self.assertEqual(
            iso(next_fire("0 1 * * *", after, NY, 1,
                          overlap_policy="second")),
            ["2026-11-01T01:00:00-05:00"])
        self.assertEqual(
            iso(next_fire("0 1 * * *", after, NY, 1,
                          overlap_policy="first")),
            ["2026-11-02T01:00:00-05:00"])

    def test_naive_after_in_overlap_means_first_occurrence(self):
        after = datetime(2026, 11, 1, 1, 15)  # naive: first 01:15 (EDT)
        self.assertEqual(
            iso(next_fire("30 1 * * *", after, NY, 2,
                          overlap_policy="both")),
            ["2026-11-01T01:30:00-04:00", "2026-11-01T01:30:00-05:00"])


class TestOtherZones(unittest.TestCase):
    def test_sydney_southern_hemisphere(self):
        # DST ends in April, starts in October.
        self.assertEqual(
            iso(next_fire("30 2 * * *", datetime(2026, 4, 4),
                          "Australia/Sydney", 3, overlap_policy="both")), [
                "2026-04-04T02:30:00+11:00",
                "2026-04-05T02:30:00+11:00",
                "2026-04-05T02:30:00+10:00",
            ])
        self.assertEqual(
            iso(next_fire("30 2 * * *", datetime(2026, 10, 3),
                          "Australia/Sydney", 2)), [
                "2026-10-03T02:30:00+10:00",
                "2026-10-04T03:30:00+11:00",
            ])

    def test_lord_howe_half_hour_dst(self):
        # Gap is only 02:00-02:29; 02:15 shifts by 30 minutes to 02:45.
        self.assertEqual(
            iso(next_fire("15 2 * * *", datetime(2026, 10, 3),
                          "Australia/Lord_Howe", 2)), [
                "2026-10-03T02:15:00+10:30",
                "2026-10-04T02:45:00+11:00",
            ])
        self.assertEqual(
            iso(next_fire("45 1 * * *", datetime(2026, 4, 4),
                          "Australia/Lord_Howe", 3,
                          overlap_policy="both")), [
                "2026-04-04T01:45:00+11:00",
                "2026-04-05T01:45:00+11:00",
                "2026-04-05T01:45:00+10:30",
            ])

    def test_chatham_three_quarter_hour_offset(self):
        self.assertEqual(
            iso(next_fire("0 3 * * *", datetime(2026, 9, 26),
                          "Pacific/Chatham", 2)), [
                "2026-09-26T03:00:00+12:45",
                "2026-09-27T04:00:00+13:45",  # 03:00 in the gap, +1h
            ])

    def test_apia_skipped_a_whole_day(self):
        after = datetime(2011, 12, 1)
        results = next_fire_detailed("0 12 30 12 *", after, "Pacific/Apia", 1)
        self.assertEqual(iso([r.instant for r in results]),
                         ["2011-12-31T12:00:00+14:00"])
        self.assertEqual(results[0].status, "gap-shifted")
        self.assertEqual(
            iso(next_fire("0 12 30 12 *", after, "Pacific/Apia", 1,
                          gap_policy="skip")),
            ["2012-12-30T12:00:00+14:00"])

    def test_no_dst_zones(self):
        self.assertEqual(
            iso(next_fire("30 2 * * *", datetime(2026, 3, 7),
                          "Asia/Shanghai", 2)), [
                "2026-03-07T02:30:00+08:00",
                "2026-03-08T02:30:00+08:00",
            ])
        fixed = timezone(timedelta(hours=5, minutes=30))
        results = next_fire("0 9 * * *", datetime(2026, 1, 1), fixed, 1)
        self.assertEqual(results[0].utcoffset(), timedelta(hours=5, minutes=30))


if __name__ == "__main__":
    unittest.main()
