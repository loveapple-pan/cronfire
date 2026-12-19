"""Command line interface: python3 -m cronfire "30 2 * * *" --tz America/New_York

Exit codes: 0 success, 1 no fire time within the search horizon,
2 invalid input (bad expression, timezone, date or arguments).
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone

from .core import GAP_POLICIES, OVERLAP_POLICIES, CronError, NoMatchError, next_fire_detailed


def _parse_after(text: str) -> datetime:
    cleaned = text.strip()
    if cleaned.endswith(("Z", "z")):
        cleaned = cleaned[:-1] + "+00:00"
    try:
        return datetime.fromisoformat(cleaned)
    except ValueError:
        raise CronError(
            f"--after {text!r} is not an ISO 8601 datetime; "
            f"example: 2026-03-07T00:00:00 or 2026-03-07T00:00:00Z"
        ) from None


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        prog="cronfire",
        description="Compute the next fire times of a 5-field cron "
                    "expression, with explicit DST gap/overlap policies.",
    )
    parser.add_argument("expression",
                        help='cron expression, e.g. "30 2 * * *" or @daily')
    parser.add_argument("--after", default=None,
                        help="ISO 8601 datetime to start after "
                             "(naive = wall time in --tz; default: now, UTC)")
    parser.add_argument("--tz", default="UTC",
                        help="IANA timezone name (default: UTC)")
    parser.add_argument("--count", type=int, default=1,
                        help="how many fire times to print (default: 1)")
    parser.add_argument("--gap-policy", choices=GAP_POLICIES,
                        default="shift-forward",
                        help="nonexistent local times: shift-forward by the "
                             "gap length (default) or skip that occurrence")
    parser.add_argument("--overlap-policy", choices=OVERLAP_POLICIES,
                        default="first",
                        help="ambiguous local times: first occurrence "
                             "(default), second, or both")
    parser.add_argument("--json", action="store_true",
                        help="emit results as a JSON array (instant, wall_time, utc, status, note)")
    parser.add_argument("--explain", action="store_true",
                        help="also show the intended wall time, UTC instant "
                             "and how DST treated each result")
    args = parser.parse_args(argv)

    try:
        after = (_parse_after(args.after) if args.after is not None
                 else datetime.now(timezone.utc))
        results = next_fire_detailed(
            args.expression, after, tz=args.tz, count=args.count,
            gap_policy=args.gap_policy, overlap_policy=args.overlap_policy,
        )
    except NoMatchError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    except CronError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    if args.json:
        print(json.dumps([{
            "instant": r.instant.isoformat(),
            "wall_time": r.wall_time.strftime("%Y-%m-%dT%H:%M"),
            "utc": r.utc.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "status": r.status,
            "note": r.note,
        } for r in results], indent=2))
        return 0
    for result in results:
        print(result.instant.isoformat())
        if args.explain:
            print(f"  wall {result.wall_time:%Y-%m-%dT%H:%M} "
                  f"utc {result.utc:%Y-%m-%dT%H:%M:%SZ} "
                  f"[{result.status}] {result.note}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
