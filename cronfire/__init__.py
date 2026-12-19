"""cronfire: DST-aware cron next-fire calculator with explicit policies.

Public API: parse, next_fire, next_fire_detailed, CronError, NoMatchError.
"""

from .core import (
    GAP_POLICIES,
    HORIZON_YEARS,
    MAX_COUNT,
    MAX_EXPRESSION_LENGTH,
    OVERLAP_POLICIES,
    CronError,
    CronExpression,
    FireResult,
    NoMatchError,
    next_fire,
    next_fire_detailed,
    parse,
)

__version__ = "1.0.0"

__all__ = [
    "CronError",
    "NoMatchError",
    "CronExpression",
    "FireResult",
    "parse",
    "next_fire",
    "next_fire_detailed",
    "GAP_POLICIES",
    "OVERLAP_POLICIES",
    "HORIZON_YEARS",
    "MAX_COUNT",
    "MAX_EXPRESSION_LENGTH",
    "__version__",
]
