"""season_calendar.py: the one place that knows when a season starts and ends.

A rollover is two edits:

1. ``league_config.SEASON_YEAR``
2. that year's entry in ``OPENING_DAY`` below

Every nightly script takes its year lists, season-start tables and season-end
dates from here. Before this module each script kept its own copy, and a copy
without the new year did not fail: ``build_rolling_hitters`` looped over its own
table, so a 2027 run would have rebuilt 2018-2026 and reported success with no
2027 rows.

A year with no opening day raises. Do not add a guess: the split-day grid, the
injured-list features and the volume models all count days from this date.
"""
from __future__ import annotations

from datetime import date, timedelta

from plv_clone.league_config import SEASON_DAYS, SEASON_YEAR

#: Day 0 of the split-day grid for each season.
#: 2026 is the first full slate. One game (Yankees at Giants) was played on
#: March 25, and the 2026 caches start on the 26th without it. Moving the date
#: now would shift every stored 2026 split_day, so it stays.
OPENING_DAY: dict[int, date] = {
    2015: date(2015, 4, 5),
    2016: date(2016, 4, 3),
    2017: date(2017, 4, 2),
    2018: date(2018, 3, 29),
    2019: date(2019, 3, 20),
    2020: date(2020, 7, 23),
    2021: date(2021, 4, 1),
    2022: date(2022, 4, 7),
    2023: date(2023, 3, 30),
    2024: date(2024, 3, 28),
    2025: date(2025, 3, 27),
    2026: date(2026, 3, 26),
}

#: The BrownU head-to-head calendar as (playoffs start, last scoring day), read
#: from ESPN. A year that is missing here is estimated from opening week.
FANTASY_CALENDAR: dict[int, tuple[date, date]] = {
    2026: (date(2026, 8, 17), date(2026, 9, 20)),
}


def opening_day(year: int = SEASON_YEAR) -> date:
    """MLB opening day for ``year``. Raises ``ValueError`` if it is not recorded."""
    try:
        return OPENING_DAY[year]
    except KeyError:
        raise ValueError(
            f"no opening day recorded for {year}; add it to OPENING_DAY in "
            "src/plv_clone/season_calendar.py once MLB confirms the date"
        ) from None


def season_end(year: int = SEASON_YEAR) -> date:
    """First day after the regular season, ``SEASON_DAYS`` after opening day."""
    return opening_day(year) + timedelta(days=SEASON_DAYS)


def seasons(first: int, *, skip: tuple[int, ...] = ()) -> list[int]:
    """Every season from ``first`` through the current one, except ``skip``."""
    return [y for y in range(first, SEASON_YEAR + 1) if y not in skip]


def opening_days(first: int, *, skip: tuple[int, ...] = ()) -> dict[int, str]:
    """``{year: 'YYYY-MM-DD'}`` for :func:`seasons`, for the loops that need both."""
    return {y: opening_day(y).isoformat() for y in seasons(first, skip=skip)}


def fantasy_calendar(year: int = SEASON_YEAR) -> tuple[date, date]:
    """``(playoffs start, last scoring day)`` of the BrownU season.

    Uses ESPN's dates where they are recorded. Otherwise it assumes the 2026
    shape: playoffs start 21 weeks after the Monday of opening week and the last
    scoring day is the Sunday that closes week 26.
    """
    if year in FANTASY_CALENDAR:
        return FANTASY_CALENDAR[year]
    start = opening_day(year)
    monday = start - timedelta(days=start.weekday())
    return monday + timedelta(weeks=21), monday + timedelta(weeks=26, days=-1)


def require_season_switch(today: date | None = None) -> None:
    """Stop a nightly or hourly build that would mix two seasons.

    The Statcast pull follows the calendar and everything else follows
    ``SEASON_YEAR``. From March of a new year with the switch still on last
    season, the pull would fill the new season's file while the models and pages
    went on reading the old one.
    """
    today = today or date.today()
    if today >= date(SEASON_YEAR + 1, 3, 1):
        raise SystemExit(
            f"SEASON_YEAR is still {SEASON_YEAR}, but it is {today}. Follow the "
            "restart checklist in HANDOFF.md before building anything.")
