"""A rollover is SEASON_YEAR plus one opening day, and nothing may opt out.

Before plv_clone.season_calendar each nightly script kept its own year list or
opening-day table. A table without the new year does not fail, it just stops at
last season: `for yr in season_starts` never builds 2027 and the step reports
success.
"""
from __future__ import annotations

import ast
import json
import re
import subprocess
import sys
from datetime import date
from pathlib import Path

import pytest

from plv_clone import cap_math
from plv_clone import season_calendar as cal
from plv_clone.league_config import SEASON_YEAR

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts" / "ci"))
import rollover_scan

NEXT = SEASON_YEAR + 1


def test_the_current_season_has_an_opening_day():
    assert cal.opening_day().year == SEASON_YEAR


def test_an_unrecorded_season_raises_and_says_where_to_add_it():
    with pytest.raises(ValueError, match="season_calendar.py"):
        cal.opening_day(NEXT + 50)


def test_season_lists_run_through_the_current_season():
    assert cal.seasons(2018, skip=(2020,))[:3] == [2018, 2019, 2021]
    assert cal.seasons(2018)[-1] == SEASON_YEAR
    days = cal.opening_days(2018, skip=(2020,))
    assert list(days) == cal.seasons(2018, skip=(2020,))
    assert days[2025] == "2025-03-27"


def test_the_2026_dates_are_unchanged():
    assert cal.season_end(2026) == date(2026, 9, 28)
    assert cal.fantasy_calendar(2026) == (date(2026, 8, 17), date(2026, 9, 20))


def test_an_estimated_fantasy_calendar_keeps_the_2026_shape(monkeypatch):
    monkeypatch.setattr(cal, "FANTASY_CALENDAR", {})
    assert cal.fantasy_calendar(2026) == (date(2026, 8, 17), date(2026, 9, 20))


def test_the_all_star_cap_belongs_to_its_own_season():
    for by_season in (cap_math._CAP_OVERRIDES_BY_SEASON,
                      cap_math._WINDOW_OVERRIDES_BY_SEASON):
        assert set(by_season) <= set(cal.OPENING_DAY)
    for year, windows in cap_math._WINDOW_OVERRIDES_BY_SEASON.items():
        assert {d.year for w in windows.values() for d in w} == {year}


def test_a_forgotten_switch_stops_the_build_once_spring_starts():
    cal.require_season_switch(date(NEXT, 2, 28))
    with pytest.raises(SystemExit, match=f"SEASON_YEAR is still {SEASON_YEAR}"):
        cal.require_season_switch(date(NEXT, 3, 1))


@pytest.mark.parametrize("script", ["refresh_dashboards", "build_matchup_dashboard"])
def test_the_scheduled_builds_check_the_switch_first(script):
    tree = ast.parse((ROOT / f"scripts/xfp/{script}.py").read_text(encoding="utf-8"))
    main = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "main")
    assert ast.unparse(main.body[0]) == "require_season_switch()"


#: script -> an expression whose value must reach next season after a rollover
FOLLOWS = {
    "build_bx_priors": "max(m.TARGET_YEARS)",
    "build_hitter_lineup": "max(m.YEARS)",
    "build_hitter_lineup_features": "max(m.YEARS)",
    "build_hitters_multiyr": "max(m.YEARS)",
    "build_il_history": "max(m.YEARS)",
    "build_il_split_features": "max(m.SEASON_STARTS)",
    "build_pitcher_counting": "max(m.YEARS)",
    "build_relievers_multiyr": "max(m.YEARS)",
    "build_role_usage": "max(m.YEARS)",
    "build_rolling_hitters": "max(m.WEEKLY_YEARS)",
    "build_rolling_pitchers": "max(m.WEEKLY_YEARS)",
    "build_rolling_relievers": "min(max(m.YEARS), max(m.WEEKLY_YEARS), max(m.SEASON_STARTS))",
    "build_ros_schedule_features": "max(m.YEARS)",
    "build_sp_multiyr": "min(max(m.YEARS), max(m.SEASON_DATES))",
    "build_weekly_fp_substrate": "max(m.YEARS)",
    "build_xfp_boards": "min(m.SEASON_END.year, m.PLAYOFF_START.year)",
    "lib.pl_cache": "m.PL_WEEK_ANCHOR_MONDAY.year",
    "lib.talent_prior": "max(m.W) + 1",
    "opponent_lineup_overlap": "m.SEASON_END_DATE.year",
}

_ROLLED = """
import importlib, json, sys
from datetime import date
sys.path[:0] = [{xfp!r}, {root!r}]
import plv_clone.league_config as lc
lc.SEASON_YEAR = {year}
import plv_clone.season_calendar as cal
cal.OPENING_DAY[{year}] = date({year}, 3, 24)
from plv_clone import cap_math
out = {{"cap15": cap_math.sp_cap_for_period(15)}}
for name, expr in {follows!r}.items():
    m = importlib.import_module(name)
    out[name] = eval(expr, {{"m": m}})
print("RESULT" + json.dumps(out))
"""


def test_two_edits_move_every_script_to_the_next_season():
    code = _ROLLED.format(xfp=str(ROOT / "scripts" / "xfp"), root=str(ROOT),
                          year=NEXT, follows=FOLLOWS)
    run = subprocess.run([sys.executable, "-X", "utf8", "-c", code], cwd=ROOT,
                         capture_output=True, text=True, encoding="utf-8",
                         timeout=180, check=False)
    assert run.returncode == 0, run.stderr[-3000:]
    out = json.loads(run.stdout.split("RESULT", 1)[1])
    assert out.pop("cap15") == cap_math.SP_CAP, "last season's All-Star cap carried over"
    behind = {k: v for k, v in out.items() if v != NEXT}
    assert not behind, f"still on an earlier season after the rollover: {behind}"


#: Files that may hold the current year (or the one after) as a number.
YEAR_NUMBERS_ALLOWED = {
    "src/plv_clone/league_config.py": "the switch itself",
    "src/plv_clone/season_calendar.py": "the recorded dates, one row per season",
    "src/plv_clone/cap_math.py": "All-Star block overrides, keyed by season",
    "scripts/xfp/build_sp_multiyr.py": "recorded season date ranges, one row per season",
    "scripts/xfp/backfill_pl_streamers.py": "default dates of a one-time 2026 backfill",
    # The cross-year locks blend last season with this one and still name both.
    # They change together with their *_2026 output columns.
    "scripts/xfp/v11_full_spotcheck.py": "pending: season columns",
    "scripts/xfp/v11_spotcheck.py": "pending: season columns",
    "scripts/xfp/xfp_h2_lock.py": "pending: season columns",
    "scripts/xfp/xfp_h2_midseason.py": "pending: season columns",
    "scripts/xfp/xfp_v7_pipeline.py": "pending: season columns",
    "scripts/xfp/xfp_v8_pipeline.py": "pending: season columns",
    "scripts/xfp/xfp_v8_5_pipeline.py": "pending: season columns",
    "scripts/xfp/xfp_v8_midseason.py": "pending: season columns",
}


def test_no_other_nightly_file_names_the_current_season_as_a_number():
    found = {f: [h for h in hits if h.kind == "int"]
             for f, hits in rollover_scan.scan(SEASON_YEAR).items()}
    found = {f: h for f, h in found.items() if h}
    new = {f: [(h.line, h.text) for h in hits]
           for f, hits in found.items() if f not in YEAR_NUMBERS_ALLOWED}
    assert not new, (
        "use SEASON_YEAR, or seasons()/opening_day() from "
        f"plv_clone.season_calendar, instead of a year number: {new}")


#: `statcast_2026.parquet` holds one season. `rolling_hitters_2018_2026.csv` is a
#: fixed name for a file that holds every season, so it does not count.
ONE_SEASON_FILE = re.compile(r"(?<!\d_)(?<!\d)" + str(SEASON_YEAR)
                             + r"(_current|_adjustments)?\.(csv|parquet|json|pkl)")
SEASON_FILES_ALLOWED = {
    ("src/plv_clone/models/xfp/rp3.py", "xfp_milb_pitcher_priors_2026.csv"):
        "an id-to-name list for debutants; ids do not change between seasons",
}


def test_no_nightly_file_pins_a_one_season_file_name():
    pinned = [(f, h.line, h.text)
              for f, hits in rollover_scan.scan(SEASON_YEAR).items() for h in hits
              if h.kind == "str" and ONE_SEASON_FILE.search(h.text)
              and not any(f == file and name in h.text for file, name in SEASON_FILES_ALLOWED)]
    assert not pinned, f"build the name from SEASON_YEAR: {pinned}"


def test_the_allowed_list_has_no_stale_entries():
    # Every season since the list was made: after a rollover the scan looks for
    # the new year, and a file that names 2026 for a reason still needs its entry.
    found = {f for year in range(2026, SEASON_YEAR + 1)
             for f, hits in rollover_scan.scan(year).items()
             if any(h.kind == "int" for h in hits)}
    assert set(YEAR_NUMBERS_ALLOWED) <= found, (
        f"remove from YEAR_NUMBERS_ALLOWED: {set(YEAR_NUMBERS_ALLOWED) - found}")
