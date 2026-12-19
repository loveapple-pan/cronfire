# cronfire

**Code Olympics Winter Championship 2026 — Precision lane.**

cronfire is a DST-aware cron next-fire calculator and explainer. It answers
one question precisely: *given a 5-field cron expression, a timezone, and a
starting instant, when does this job actually fire next — including on the
two days a year when local time lies?*

Most cron tools silently normalise the hard cases. A job scheduled for
02:30 on spring-forward day does not exist; a job scheduled for 01:30 on
fall-back day exists twice. cronfire makes both cases explicit, selectable,
and explainable instead of picking an answer behind your back.

Python 3.9+ standard library only (`zoneinfo` for the IANA timezone
database). No third-party dependencies, no `eval`, no network.

## Run it

```console
$ python3 -m cronfire "30 2 * * *" --after 2026-03-07T00:00:00 --tz America/New_York --count 3 --explain
2026-03-07T02:30:00-05:00
  wall 2026-03-07T02:30 utc 2026-03-07T07:30:00Z [normal] ordinary local time
2026-03-08T03:30:00-04:00
  wall 2026-03-08T02:30 utc 2026-03-08T07:30:00Z [gap-shifted] nonexistent local time (clocks jumped forward); shifted forward to 03:30 local
2026-03-09T02:30:00-04:00
  wall 2026-03-09T02:30 utc 2026-03-09T06:30:00Z [normal] ordinary local time
```

On 2026-03-08, New York clocks jump 02:00 → 03:00, so 02:30 never happens.
cronfire says so, and tells you what it did instead.

```console
$ python3 -m cronfire "30 1 * * *" --after 2026-10-31T00:00:00 --tz America/New_York --count 4 --overlap-policy both
2026-10-31T01:30:00-04:00
2026-11-01T01:30:00-04:00
2026-11-01T01:30:00-05:00
2026-11-02T01:30:00-05:00
```

On 2026-11-01, 01:30 happens twice (EDT, then EST). `--overlap-policy both`
returns both instants; the default returns only the first.

```console
$ python3 -m cronfire "0 0 13 * FRI" --after 2026-01-01T00:00:00 --tz UTC --count 4
2026-01-02T00:00:00+00:00
2026-01-09T00:00:00+00:00
2026-01-13T00:00:00+00:00
2026-01-16T00:00:00+00:00
```

The classic Vixie OR rule: both day fields restricted, so it fires on
Fridays *and* on the 13th.

Impossible schedules terminate with a clear error instead of hanging:

```console
$ python3 -m cronfire "0 0 30 2 *" --after 2026-01-01T00:00:00
error: no fire time for '0 0 30 2 *' within 10 years after 2026-01-01T00:00:00+00:00 in UTC (found 0 of 1 requested); the schedule may be impossible, e.g. February 30
```

(exit code 1; invalid input exits 2; success exits 0.)

### As a library

```python
from datetime import datetime
from cronfire import next_fire

for t in next_fire("30 2 * * *", datetime(2026, 3, 7), "America/New_York", 3):
    print(t.isoformat())
# 2026-03-07T02:30:00-05:00
# 2026-03-08T03:30:00-04:00
# 2026-03-09T02:30:00-04:00
```

`next_fire_detailed(...)` returns `FireResult` objects with the intended
wall time, a `status` (`normal`, `gap-shifted`, `overlap-first`,
`overlap-second`), and a human-readable note — the data behind `--explain`.

Machine-readable output for scripts and judges: add `--json` to get an
array of `{instant, wall_time, utc, status, note}` objects.
A runnable tour of both DST cases lives in `examples/demo.py`
(`python3 examples/demo.py`).

## Run the tests

One command, from the repository root:

```console
$ python3 -m unittest discover -s tests -v
```

88 tests, about 1.6 seconds on the development machine. The suite is the
specification; see "Edge cases" below for what it pins down. It includes an
independent oracle cross-check (a brute-force minute-by-minute scan in UTC,
converted to local wall time, compared against the production algorithm
across 12 expression/timezone/start combinations including DST transitions
in both hemispheres) and fixed-seed randomized property tests (results are
strictly after the start, sorted, duplicate-free, minute-aligned, and the
intended wall time always matches the expression).

## Expression grammar

Five fields: `minute hour day-of-month month day-of-week`.

| Construct | Example | Meaning |
|---|---|---|
| wildcard | `*` | every value |
| list | `1,15,30` | those values (duplicates removed) |
| range | `9-17`, `MON-FRI`, `JAN-MAR` | inclusive range |
| step | `*/15`, `9-17/2`, `5/20` | every n-th; `5/20` means `5-59/20` |
| names | `JAN`–`DEC`, `SUN`–`SAT` | case-insensitive, month/day-of-week only |
| shortcuts | `@hourly @daily @midnight @weekly @monthly @yearly @annually` | standard expansions |

Ranges: minute 0–59, hour 0–23, day-of-month 1–31, month 1–12,
day-of-week 0–7 where both 0 and 7 mean Sunday.

Rejected with a specific error naming the field and the problem: wrong
field count (including 6-field seconds/year forms), out-of-range values,
zero or negative steps, reversed ranges (ranges never wrap: `SAT-SUN` and
`MON-SUN` are errors; write `SAT,SUN` or `5-7`), unknown names, names in
numeric fields, ranges mixing a name and a number (`1-MAR`), empty list
items (`1,,2`), Quartz extensions (`L`, `W`, `?`, `#` — named as such in
the error), `@reboot` (explicitly unsupported: this is a calendar
calculator, it has no notion of system startup), unknown `@shortcuts`,
non-ASCII input, and oversized input (see "Hostile input").

## Design decisions

**DST gap policy** (`--gap-policy`, default `shift-forward`). When the
intended wall time does not exist, `shift-forward` moves it forward by the
length of the gap: 02:30 in a 02:00→03:00 gap fires at 03:30 local. This
is the default because the job still runs that day rather than being
silently dropped, and shifting by the gap length (rather than clamping to
03:00) preserves each job's offset into the hour, so jobs inside the gap
keep their spacing and order. It also matches `java.time`'s
`ZonedDateTime` resolution. `skip` drops that occurrence entirely, for
schedules where a late run is worse than no run.

**DST overlap policy** (`--overlap-policy`, default `first`). When the
intended wall time occurs twice, `first` (default) fires only the earlier
instant — the at-most-once behaviour most people expect from cron.
`second` fires only the later instant; `both` fires both, in UTC order.

**Detection, not assumption.** A wall time is classified by round-trip:
attach the zone with each `fold`, convert to UTC and back, and keep the
folds whose wall time survives. Two survivors = overlap, one = normal,
zero = gap. Nothing assumes the offset moves in a particular direction or
by one hour, so this works for 30-minute DST (Australia/Lord_Howe),
45-minute base offsets (Pacific/Chatham), negative-DST tzdata
(Europe/Dublin), southern-hemisphere seasons (Australia/Sydney), and the
whole calendar day Pacific/Apia skipped in 2011 (a noon job on
2011-12-30 shifts to noon on 2011-12-31 under the default policy).

**Day-of-month / day-of-week OR rule.** When both fields are restricted,
matching either is enough (Vixie semantics); otherwise both must match.
"Restricted" is defined by coverage: a field whose expanded set is the
full range is unrestricted, so `*`, `*/1`, and `1-31` (day-of-month) all
behave the same, while `*/2` is restricted. This deliberately differs from
the historical Vixie star-flag quirk (where `*/2` counts as "starred");
coverage-based restriction is the behaviour users can predict from the
expression's meaning, and tests pin it down.

**Strictly after, minute-aligned.** Results are always strictly after the
`after` instant (an exact fire instant is excluded) and always at second
`:00`. A naive `after` is read as wall time in the chosen timezone (first
occurrence if ambiguous; pass an aware datetime to be exact). The default
timezone is UTC so results never depend on the machine's local zone.

**Bounded search.** If no fire time exists within 10 years after the start
(the horizon restarts after each fire found, so a Feb-29 schedule can
return many results, including across the 2096→2104 eight-year gap), the
search stops and raises `NoMatchError` / exits 1. February 30 terminates
immediately; nothing can hang.

**Collisions fire once.** If a gap-shifted job lands exactly on another
scheduled instant (e.g. `30 2,3 * * *` on spring-forward day: shifted
02:30 and real 03:30), that instant fires once and is reported as the
ordinary occurrence. Results are always sorted by instant with no
duplicate instants; only `overlap-policy both` may repeat a wall time.

**Sunday arithmetic.** Day-of-week ranges and steps are expanded over
0–7 and then 7 is normalised to 0, so `5-7` is Fri/Sat/Sun and `MON/2`
is Mon/Wed/Fri/Sun. Tests pin this.

## Hostile input

Judges feed empty, malformed, huge, and ambiguous input; the parser is
built for it:

- Expressions are capped at 512 characters; numbers longer than 4 digits
  are rejected before `int()` conversion, so digit floods cost nothing.
- Non-ASCII characters and NUL bytes are rejected outright.
- `count` must be an integer in 1..1000 (`bool` is not accepted as an
  integer). Timezone names are length-capped and validated against the
  IANA database; unknown names, empty strings, and path-like strings get
  a clear error. Wrong argument types raise `CronError`, never a stray
  `TypeError` from deep inside.
- Start instants at the edges of the representable range (years 1 and
  9999) produce a clean `NoMatchError`, not an `OverflowError`.
- There is no `eval` or shell anywhere; an expression is only ever parsed
  as five fields.

## Edge cases

Covered and pinned by named tests:

| Area | Cases |
|---|---|
| Parsing | lists, ranges, all step forms, names (case-insensitive), shortcuts, Sunday as 0 and 7, duplicate list items, leading zeros, tab/multiple-space separators |
| Rejection | every error class listed under "Expression grammar", each asserted with its message |
| Day rule | 13th-or-Friday, dom-only, dow-only, full-coverage fields unrestricted, stepped dom restricted |
| Calendar | Feb 29, century non-leap 2100 (2096→2104), 31st skipping short months, year boundary, weekday schedules |
| DST gap | New York, London, Dublin (negative DST), Sydney, Lord Howe (30 min), Chatham (+12:45), Apia skipped day; shift vs skip; gap-edge minutes; shifted/real collisions; start instant inside the shifted window |
| DST overlap | first/second/both; interleaving in UTC order; start during the first occurrence with the second still ahead; naive start in an overlap |
| No match | Feb 30, Apr 31, partial count then no match — all terminate fast with a clear error |
| Hostile | 100k-character expression, digit floods, non-ASCII, NUL, wrong types, absurd counts/policies/timezones, datetime range edges |
| Cross-check | brute-force UTC oracle (12 cases) + 150 fixed-seed randomized property cases |

Honestly **not** handled:

- `@reboot`, `@every`, Quartz `L`/`W`/`?`/`#`, seconds or year fields,
  and full crontab lines (environment assignments, comments, commands) —
  all rejected explicitly rather than misparsed.
- Sub-minute scheduling and leap seconds (like cron itself, this is
  POSIX-style minute arithmetic).
- Executing jobs. cronfire computes and explains fire times; it is not a
  daemon.
- Timezone data itself: correctness depends on the system's IANA tz
  database via `zoneinfo`. On a system with no tz database (some Windows
  installs), Python's optional `tzdata` package would be needed; the code
  itself remains standard-library only.
- A naive `after` that falls inside a spring-forward gap is read with
  `fold=0` (the pre-transition offset). It is accepted, but an aware
  datetime is the unambiguous way to say what you mean.
- Fire times beyond year 9999 (the `datetime` limit) raise `NoMatchError`.

## Layout

```
cronfire/
  __init__.py    public API
  __main__.py    CLI (python3 -m cronfire)
  core.py        parser, DST classification, next-fire search
tests/
  test_parsing.py   grammar: exact expansions and exact rejections
  test_schedule.py  strictly-after, dom/dow OR, leap years, no-match
  test_dst.py       gap/overlap policies across seven zones
  test_oracle.py    brute-force UTC oracle + randomized properties
  test_hostile.py   oversized/malformed/wrong-type input
  test_cli.py       exact CLI stdout and exit codes
  test_json_cli.py  --json output shape
  test_polish.py    hand-built expressions, broken tzinfo, gap notes
examples/
  demo.py           runnable tour of both DST cases
```

## AI-use disclosure

This project was built with AI assistance: the code, tests, and this
README were drafted with an AI coding assistant during the competition
window, under the entrant's direction. The entrant has reviewed the
design decisions documented above and can explain the code, its DST
policies, and its limitations.

## Rights

All rights reserved by the entrant. No open-source licence is granted.
