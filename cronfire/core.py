"""cronfire core: parse 5-field cron expressions and compute next fire times
with explicit, selectable DST gap/overlap policies.

Standard library only. See README.md for the full semantics contract.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone, tzinfo
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

__all__ = [
    "CronError",
    "NoMatchError",
    "CronExpression",
    "FireResult",
    "parse",
    "next_fire",
    "next_fire_detailed",
    "MAX_EXPRESSION_LENGTH",
    "MAX_COUNT",
    "HORIZON_YEARS",
    "GAP_POLICIES",
    "OVERLAP_POLICIES",
]

MAX_EXPRESSION_LENGTH = 512
MAX_COUNT = 1000
HORIZON_YEARS = 10
GAP_POLICIES = ("skip", "shift-forward")
OVERLAP_POLICIES = ("first", "second", "both")

_MONTH_NAMES = {
    "JAN": 1, "FEB": 2, "MAR": 3, "APR": 4, "MAY": 5, "JUN": 6,
    "JUL": 7, "AUG": 8, "SEP": 9, "OCT": 10, "NOV": 11, "DEC": 12,
}
_DOW_NAMES = {
    "SUN": 0, "MON": 1, "TUE": 2, "WED": 3, "THU": 4, "FRI": 5, "SAT": 6,
}

_SHORTCUTS = {
    "@hourly": "0 * * * *",
    "@daily": "0 0 * * *",
    "@midnight": "0 0 * * *",
    "@weekly": "0 0 * * 0",
    "@monthly": "0 0 1 * *",
    "@yearly": "0 0 1 1 *",
    "@annually": "0 0 1 1 *",
}

# field name, min, max, names-or-None.  Day-of-week max is 7 (7 == Sunday,
# normalised to 0 after range/step expansion).
_FIELDS = (
    ("minute", 0, 59, None),
    ("hour", 0, 23, None),
    ("day-of-month", 1, 31, None),
    ("month", 1, 12, _MONTH_NAMES),
    ("day-of-week", 0, 7, _DOW_NAMES),
)

# A number longer than this is rejected before int() ever sees it, so a
# megabyte of digits cannot make the parser do big-int work.
_MAX_NUMBER_DIGITS = 4

_QUARTZ_CHARS = "?#"


class CronError(ValueError):
    """The expression or arguments are invalid. Message says exactly why."""


class NoMatchError(CronError):
    """No fire time exists within the bounded search horizon."""


@dataclass(frozen=True)
class CronExpression:
    """A parsed expression: one frozenset of allowed values per field."""

    source: str
    minutes: frozenset
    hours: frozenset
    days_of_month: frozenset
    months: frozenset
    days_of_week: frozenset  # normalised: 0=Sunday .. 6=Saturday

    @property
    def dom_restricted(self) -> bool:
        """Restricted = the expanded set is a proper subset of 1..31.

        So ``*``, ``*/1`` and ``1-31`` are all unrestricted. This is a
        deliberate, documented choice (see README): it differs from the
        Vixie star-flag quirk where ``*/2`` counts as starred.
        """
        return len(self.days_of_month) < 31

    @property
    def dow_restricted(self) -> bool:
        return len(self.days_of_week) < 7

    def matches_wall(self, wall: datetime) -> bool:
        """True if a naive local wall-clock datetime matches every field.

        Day rule (Vixie OR): when both day-of-month and day-of-week are
        restricted, matching either one is enough; otherwise both must
        match (an unrestricted field matches everything anyway).
        """
        if wall.minute not in self.minutes or wall.hour not in self.hours:
            return False
        if wall.month not in self.months:
            return False
        dom_match = wall.day in self.days_of_month
        cron_dow = (wall.weekday() + 1) % 7  # Mon=1 .. Sat=6, Sun=0
        dow_match = cron_dow in self.days_of_week
        if self.dom_restricted and self.dow_restricted:
            return dom_match or dow_match
        return dom_match and dow_match

    def day_matches(self, day: date) -> bool:
        if day.month not in self.months:
            return False
        dom_match = day.day in self.days_of_month
        dow_match = (day.weekday() + 1) % 7 in self.days_of_week
        if self.dom_restricted and self.dow_restricted:
            return dom_match or dow_match
        return dom_match and dow_match


@dataclass(frozen=True)
class FireResult:
    """One fire time plus how DST treated the intended wall time."""

    instant: datetime      # aware, in the requested timezone
    wall_time: datetime    # naive intended local wall time from the schedule
    status: str            # normal | gap-shifted | overlap-first | overlap-second
    note: str

    @property
    def utc(self) -> datetime:
        return self.instant.astimezone(timezone.utc)


# --------------------------------------------------------------------------
# Parsing
# --------------------------------------------------------------------------

def parse(expression) -> CronExpression:
    """Parse a 5-field cron expression (or @shortcut) or raise CronError."""
    if not isinstance(expression, str):
        raise CronError(
            f"expression must be a string, got {type(expression).__name__}"
        )
    if len(expression) > MAX_EXPRESSION_LENGTH:
        raise CronError(
            f"expression is {len(expression)} characters; "
            f"the limit is {MAX_EXPRESSION_LENGTH}"
        )
    if not expression.isascii():
        raise CronError("expression contains non-ASCII characters")
    if "\x00" in expression:
        raise CronError("expression contains a NUL byte")

    text = expression.strip()
    if not text:
        raise CronError("expression is empty")

    if text.startswith("@"):
        lowered = text.lower()
        first = lowered.split()[0]
        if first in _SHORTCUTS or first == "@reboot":
            if len(lowered.split()) > 1:
                raise CronError(
                    f"shortcut {first!r} takes no additional fields"
                )
        if lowered == "@reboot":
            raise CronError(
                "@reboot is not supported: cronfire computes calendar "
                "fire times and has no notion of system startup"
            )
        if lowered in _SHORTCUTS:
            text = _SHORTCUTS[lowered]
        else:
            supported = ", ".join(sorted(_SHORTCUTS))
            raise CronError(
                f"unknown shortcut {text.split()[0]!r}; supported: {supported}"
            )

    parts = text.split()
    if len(parts) != 5:
        hint = ""
        if len(parts) == 6:
            hint = (" (6 fields usually means a seconds or year field; "
                    "cronfire supports exactly 5 fields)")
        raise CronError(
            f"expected 5 fields (minute hour day-of-month month "
            f"day-of-week), got {len(parts)}{hint}"
        )

    values = [
        _parse_field(part, name, lo, hi, names)
        for part, (name, lo, hi, names) in zip(parts, _FIELDS)
    ]
    # Normalise day-of-week 7 -> 0 (both mean Sunday).
    dow = frozenset(0 if v == 7 else v for v in values[4])
    return CronExpression(
        source=expression.strip(),
        minutes=values[0],
        hours=values[1],
        days_of_month=values[2],
        months=values[3],
        days_of_week=dow,
    )


def _parse_field(text, field_name, lo, hi, names) -> frozenset:
    if text == "":
        raise CronError(f"{field_name} field is empty")
    result = set()
    for item in text.split(","):
        if item == "":
            raise CronError(
                f"{field_name} field {text!r} contains an empty list item"
            )
        result |= _parse_item(item, field_name, lo, hi, names)
    if not result:  # cannot happen given the checks below; kept as a guard
        raise CronError(f"{field_name} field {text!r} matches nothing")
    return frozenset(result)


def _parse_item(item, field_name, lo, hi, names) -> set:
    for ch in _QUARTZ_CHARS:
        if ch in item:
            raise CronError(
                f"{field_name} field {item!r}: {ch!r} is a Quartz "
                f"extension and is not supported"
            )
    if item.upper() in ("L", "W", "LW") or (
            re.search(r"[LW]$", item) and not item.isalpha()):
        raise CronError(
            f"{field_name} field {item!r}: 'L'/'W' are Quartz extensions "
            f"and are not supported"
        )

    if item.count("/") > 1:
        raise CronError(f"{field_name} field {item!r}: more than one '/'")
    if "/" in item:
        base, _, step_text = item.partition("/")
        step = _parse_step(step_text, item, field_name)
    else:
        base, step = item, 1

    if base == "*":
        start, end = lo, hi
    elif "-" in base:
        pieces = base.split("-")
        if len(pieces) != 2 or not pieces[0] or not pieces[1]:
            raise CronError(
                f"{field_name} field {item!r}: malformed range {base!r}"
            )
        start, start_is_name = _parse_value(pieces[0], item, field_name, lo, hi, names)
        end, end_is_name = _parse_value(pieces[1], item, field_name, lo, hi, names)
        if start_is_name != end_is_name:
            raise CronError(
                f"{field_name} field {item!r}: range mixes a name and a "
                f"number; use one or the other"
            )
        if start > end:
            raise CronError(
                f"{field_name} field {item!r}: reversed range "
                f"{pieces[0]}-{pieces[1]} (ranges do not wrap around)"
            )
    elif base == "":
        raise CronError(f"{field_name} field {item!r}: missing value before '/'")
    else:
        start, _ = _parse_value(base, item, field_name, lo, hi, names)
        # "a/n" means "a-max/n"; a bare "a" means just a.
        end = hi if "/" in item else start

    return set(range(start, end + 1, step))


def _parse_step(step_text, item, field_name) -> int:
    if step_text == "":
        raise CronError(f"{field_name} field {item!r}: missing step after '/'")
    if step_text.startswith("-"):
        raise CronError(
            f"{field_name} field {item!r}: step must be positive, "
            f"got {step_text!r}"
        )
    if not step_text.isdigit():
        raise CronError(
            f"{field_name} field {item!r}: step {step_text!r} is not a "
            f"positive integer"
        )
    if len(step_text) > _MAX_NUMBER_DIGITS:
        raise CronError(
            f"{field_name} field {item!r}: step {step_text!r} is "
            f"unreasonably large"
        )
    step = int(step_text)
    if step == 0:
        raise CronError(
            f"{field_name} field {item!r}: step must be at least 1, got 0"
        )
    return step


def _parse_value(token, item, field_name, lo, hi, names):
    """Return (value, was_name)."""
    if token.isalpha():
        if names is None:
            raise CronError(
                f"{field_name} field {item!r}: names are not allowed here, "
                f"got {token!r}"
            )
        key = token.upper()
        if key not in names:
            valid = ", ".join(sorted(names, key=names.get))
            raise CronError(
                f"{field_name} field {item!r}: unknown name {token!r}; "
                f"valid names: {valid}"
            )
        return names[key], True
    if token.startswith("-"):
        raise CronError(
            f"{field_name} field {item!r}: negative values are not allowed"
        )
    if not token.isdigit():
        raise CronError(
            f"{field_name} field {item!r}: {token!r} is not a number"
            + (" or a valid name" if names else "")
        )
    if len(token) > _MAX_NUMBER_DIGITS:
        raise CronError(
            f"{field_name} field {item!r}: number {token!r} is "
            f"unreasonably large"
        )
    value = int(token)
    if not lo <= value <= hi:
        raise CronError(
            f"{field_name} field {item!r}: value {value} is out of "
            f"range {lo}-{hi}"
        )
    return value, False


# --------------------------------------------------------------------------
# Wall time -> instant(s), with explicit DST classification
# --------------------------------------------------------------------------

def _classify_wall(wall: datetime, tz: tzinfo):
    """Classify a naive wall time in tz.

    Returns (kind, instants) where kind is "normal", "overlap" or "gap"
    and instants are the aware datetimes (in tz) the wall time maps to,
    sorted by UTC. For a gap, instants is empty.

    Detection is by round-trip: attach the zone with each fold, convert to
    UTC and back; a fold is real only if the wall time survives. This does
    not rely on the offset changing in any particular direction, so it
    works for negative-DST zones (Europe/Dublin), 30-minute shifts
    (Australia/Lord_Howe) and whole skipped days (Pacific/Apia 2011).
    """
    fold0 = wall.replace(tzinfo=tz, fold=0)
    fold1 = wall.replace(tzinfo=tz, fold=1)
    if fold0.utcoffset() == fold1.utcoffset():
        # Gaps and overlaps are exactly the wall times whose two folds
        # disagree on the offset; equal offsets mean an ordinary time.
        return "normal", [fold0]
    found = {}
    for aware in (fold0, fold1):
        as_utc = aware.astimezone(timezone.utc)
        back = as_utc.astimezone(tz)
        if back.replace(tzinfo=None) == wall:
            found[as_utc] = back
    instants = [found[k] for k in sorted(found)]
    if len(instants) == 2:
        return "overlap", instants
    if len(instants) == 1:
        return "normal", instants
    return "gap", []


def _gap_shifted(wall: datetime, tz: tzinfo):
    """Shift a nonexistent wall time forward by the length of the gap.

    02:30 in a 02:00->03:00 spring-forward gap becomes 03:30 local. This
    preserves the offset into the hour and the ordering/spacing of jobs
    inside the gap, and matches java.time's ZonedDateTime resolution.
    Returns (aware_instant, shifted_wall) or None if it still does not
    exist after a few shifts (should not happen with real tzdata).
    """
    current = wall
    for _ in range(4):
        offset_before = current.replace(tzinfo=tz, fold=0).utcoffset()
        offset_after = current.replace(tzinfo=tz, fold=1).utcoffset()
        gap = offset_after - offset_before
        if gap <= timedelta(0):
            return None
        current = current + gap
        kind, instants = _classify_wall(current, tz)
        if kind == "normal":
            return instants[0], current
        if kind == "overlap":
            return instants[0], current
    return None


def _resolve_wall(wall, tz, gap_policy, overlap_policy):
    """Map one intended wall time to zero, one or two FireResults."""
    kind, instants = _classify_wall(wall, tz)
    if kind == "normal":
        return [FireResult(instants[0], wall, "normal", "ordinary local time")]
    if kind == "overlap":
        first, second = instants
        if overlap_policy == "first":
            return [FireResult(
                first, wall, "overlap-first",
                "ambiguous local time (clocks went back); first occurrence "
                "chosen, second skipped by policy",
            )]
        if overlap_policy == "second":
            return [FireResult(
                second, wall, "overlap-second",
                "ambiguous local time (clocks went back); second "
                "occurrence chosen, first skipped by policy",
            )]
        return [
            FireResult(first, wall, "overlap-first",
                       "ambiguous local time (clocks went back); "
                       "first of two occurrences"),
            FireResult(second, wall, "overlap-second",
                       "ambiguous local time (clocks went back); "
                       "second of two occurrences"),
        ]
    # gap
    if gap_policy == "skip":
        return []
    shifted = _gap_shifted(wall, tz)
    if shifted is None:
        return []
    instant, shifted_wall = shifted
    return [FireResult(
        instant, wall, "gap-shifted",
        f"nonexistent local time (clocks jumped forward); shifted "
        f"forward to {shifted_wall:%Y-%m-%d %H:%M} local"
        if shifted_wall.date() != wall.date() else
        f"nonexistent local time (clocks jumped forward); shifted "
        f"forward to {shifted_wall:%H:%M} local",
    )]


# --------------------------------------------------------------------------
# Next-fire search
# --------------------------------------------------------------------------

def _coerce_tz(tz) -> tzinfo:
    if isinstance(tz, tzinfo):
        try:
            probe = datetime(2026, 1, 1, tzinfo=tz)
            if probe.utcoffset() is None:
                raise CronError("tz tzinfo returns no UTC offset")
        except CronError:
            raise
        except Exception as exc:
            raise CronError(f"tz tzinfo is not usable: {exc}") from None
        return tz
    if isinstance(tz, str):
        if not tz or len(tz) > 128 or not tz.isascii() or "\x00" in tz:
            raise CronError(f"invalid timezone name {tz!r}")
        try:
            return ZoneInfo(tz)
        except (ZoneInfoNotFoundError, ValueError, KeyError):
            raise CronError(
                f"unknown timezone {tz!r}; use an IANA name such as "
                f"'America/New_York' or 'UTC'"
            ) from None
    raise CronError(
        f"tz must be an IANA name or a tzinfo, got {type(tz).__name__}"
    )


def _validate_args(after, count, gap_policy, overlap_policy):
    if not isinstance(after, datetime):
        raise CronError(
            f"after must be a datetime, got {type(after).__name__}"
        )
    if isinstance(count, bool) or not isinstance(count, int):
        raise CronError(f"count must be an integer, got {count!r}")
    if not 1 <= count <= MAX_COUNT:
        raise CronError(f"count must be between 1 and {MAX_COUNT}, got {count}")
    if gap_policy not in GAP_POLICIES:
        raise CronError(
            f"gap_policy must be one of {GAP_POLICIES}, got {gap_policy!r}"
        )
    if overlap_policy not in OVERLAP_POLICIES:
        raise CronError(
            f"overlap_policy must be one of {OVERLAP_POLICIES}, "
            f"got {overlap_policy!r}"
        )


def _validate_expression(expr):
    """Reject hand-built CronExpression objects with out-of-range values,
    so they fail with CronError like parsed input, not a stray ValueError
    from datetime construction deep in the search."""
    fields = (
        ("minute", expr.minutes, 0, 59),
        ("hour", expr.hours, 0, 23),
        ("day-of-month", expr.days_of_month, 1, 31),
        ("month", expr.months, 1, 12),
        ("day-of-week", expr.days_of_week, 0, 6),
    )
    for name, values, lo, hi in fields:
        try:
            bad = [v for v in values
                   if isinstance(v, bool) or not isinstance(v, int)
                   or not lo <= v <= hi]
        except TypeError:
            raise CronError(f"{name} values must be a set of integers") from None
        if bad:
            raise CronError(
                f"{name} values out of range {lo}-{hi}: {sorted(bad, key=repr)!r}"
            )


def _add_years(day: date, years: int) -> date:
    try:
        return day.replace(year=day.year + years)
    except ValueError:
        # Feb 29 -> Feb 28 in a non-leap target year; also year > 9999.
        if day.year + years > 9999:
            return date.max
        return day.replace(year=day.year + years, day=28)


def _next_fire_detailed_impl(expression, after, tz="UTC", count=1,
                             gap_policy="shift-forward",
                             overlap_policy="first"):
    """Return the next `count` fire times strictly after `after`.

    expression: cron string or a parsed CronExpression.
    after: datetime; naive means wall time in tz, aware is converted.
    tz: IANA name or tzinfo.
    gap_policy: "shift-forward" (default) or "skip" for nonexistent
        local times during spring-forward.
    overlap_policy: "first" (default), "second" or "both" for ambiguous
        local times during fall-back.

    Raises NoMatchError if no fire time exists within HORIZON_YEARS years
    after `after` (the horizon restarts after each fire found, so a
    Feb-29 schedule can return many results, but Feb 30 terminates).
    """
    _validate_args(after, count, gap_policy, overlap_policy)
    zone = _coerce_tz(tz)
    expr = expression if isinstance(expression, CronExpression) else parse(expression)
    _validate_expression(expr)

    if after.tzinfo is None:
        # A naive `after` is a wall time in tz. If it is ambiguous, take
        # the first occurrence; if nonexistent, zoneinfo's fold=0 reading
        # is used. Documented in README; pass an aware datetime to be exact.
        after_aware = after.replace(tzinfo=zone)
    else:
        after_aware = after.astimezone(zone)
    after_utc = after_aware.astimezone(timezone.utc)

    hours = sorted(expr.hours)
    minutes = sorted(expr.minutes)

    # Start scanning wall-clock days a little before `after`: a candidate
    # whose intended wall time is earlier than `after`'s wall time can
    # still fire after it (gap-shifted forward, or the second occurrence
    # of an ambiguous time). Three days covers even a skipped calendar
    # day (Pacific/Apia, 2011-12-30).
    try:
        scan_day = after_aware.date() - timedelta(days=3)
    except OverflowError:
        scan_day = date.min
    deadline = _add_years(after_aware.date(), HORIZON_YEARS)

    results_by_instant = {}  # utc instant -> FireResult (dedupe collisions)
    one_day = timedelta(days=1)

    while scan_day <= deadline:
        if scan_day.month not in expr.months:
            # Skip to the first day of next month.
            if scan_day.month == 12:
                if scan_day.year >= 9999:
                    break
                scan_day = date(scan_day.year + 1, 1, 1)
            else:
                scan_day = date(scan_day.year, scan_day.month + 1, 1)
            continue

        if expr.day_matches(scan_day):
            for hour in hours:
                for minute in minutes:
                    wall = datetime(scan_day.year, scan_day.month,
                                    scan_day.day, hour, minute)
                    for result in _resolve_wall(wall, zone, gap_policy,
                                                overlap_policy):
                        instant_utc = result.instant.astimezone(timezone.utc)
                        if instant_utc <= after_utc:
                            continue
                        existing = results_by_instant.get(instant_utc)
                        if existing is None:
                            results_by_instant[instant_utc] = result
                        elif existing.status != "normal" and result.status == "normal":
                            # A gap-shifted job landing exactly on a real
                            # scheduled time is one fire, not two; report
                            # it as the ordinary one.
                            results_by_instant[instant_utc] = result
            if results_by_instant:
                # The horizon restarts after the latest fire found so far.
                latest_local = max(results_by_instant).astimezone(zone).date()
                deadline = max(deadline, _add_years(latest_local, HORIZON_YEARS))

        # Stop once we hold `count` results and have scanned far enough
        # past the count-th one that no unscanned wall time could still
        # resolve to an earlier instant (max shift is a skipped day).
        if len(results_by_instant) >= count:
            ordered = sorted(results_by_instant)
            nth_local_date = ordered[count - 1].astimezone(zone).date()
            if scan_day > nth_local_date + timedelta(days=2):
                return [results_by_instant[k] for k in ordered[:count]]

        if scan_day >= date.max - one_day:
            break
        scan_day += one_day

    ordered = sorted(results_by_instant)
    if len(ordered) >= count:
        return [results_by_instant[k] for k in ordered[:count]]
    raise NoMatchError(
        f"no fire time for {expr.source!r} within {HORIZON_YEARS} years "
        f"after {after_aware.isoformat()} in {zone} "
        f"(found {len(ordered)} of {count} requested); the schedule may "
        f"be impossible, e.g. February 30"
    )


def next_fire_detailed(expression, after, tz="UTC", count=1,
                       gap_policy="shift-forward", overlap_policy="first"):
    """Public wrapper: converts datetime overflow at the representable
    range edges (year 1 / year 9999) into a clean NoMatchError."""
    try:
        return _next_fire_detailed_impl(expression, after, tz, count,
                                        gap_policy, overlap_policy)
    except OverflowError:
        raise NoMatchError(
            "no fire time within the representable datetime range "
            "(years 1-9999) after the given start"
        ) from None


def next_fire(expression, after, tz="UTC", count=1,
              gap_policy="shift-forward", overlap_policy="first"):
    """Like next_fire_detailed, but return just the aware datetimes."""
    return [
        r.instant
        for r in next_fire_detailed(expression, after, tz, count,
                                    gap_policy, overlap_policy)
    ]
