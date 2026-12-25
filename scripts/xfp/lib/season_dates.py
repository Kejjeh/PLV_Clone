"""MLB opening day per season, for scripts that import from ``lib``.

The dates live in ``plv_clone.season_calendar``; add a new season there.
"""
from __future__ import annotations

from plv_clone.season_calendar import opening_day as season_start

__all__ = ["season_start"]
