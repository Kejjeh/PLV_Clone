"""League power rankings: starters count for the starts they have left."""
from __future__ import annotations

import re
import sys
from types import SimpleNamespace

import pandas as pd

import plv_clone.league_state as ls
from plv_clone.paths import ROOT

sys.path.insert(0, str(ROOT / "scripts" / "xfp"))
import build_matchup_dashboard as bmd


def test_starter_total_is_rate_times_starts_left():
    rp3 = pd.DataFrame({"nk": ["ace", "outforyear"], "pitcher": [1, 2],
                        "xfp_rp3_per_start": [15.0, 14.0],
                        "xfp_rp3_per_start_sched": [16.0, 14.0],
                        "ros_fixed": [384.0, 280.0]})
    volume = pd.DataFrame({"mlbam_id": [1], "proj_ros_starts": [4.5]})
    assert bmd._sp_ros_totals(rp3, volume) == {"ace": 72.0}


def _player(name, *slots):
    return SimpleNamespace(name=name, eligibleSlots=list(slots))


def test_rankings_render_from_committed_projections(monkeypatch):
    """Late in 2026, 24 starts apiece put this one-ace team at 438 points."""
    teams = [SimpleNamespace(team_name="Aces", roster=[_player("Jacob Misiorowski", "SP", "P")]),
             SimpleNamespace(team_name="Ligers", roster=[_player("Juan Soto", "OF", "UTIL"),
                                                         _player("Nobody Atall", "OF")])]
    monkeypatch.setattr(ls, "LeagueState",
                        lambda: SimpleNamespace(_get_league=lambda: SimpleNamespace(teams=teams)))
    html = bmd.render_power_rankings()
    rows = {m[0].split(" ")[0]: (float(m[1]), int(m[2])) for m in re.findall(
        r"<tr><td>\d+</td><td>(.*?)</td><td>(-?\d+)</td><td.*?</td><td>(\d+)</td></tr>", html)}
    assert set(rows) == {"Aces", "Ligers"}, html
    assert 0 < rows["Aces"][0] < 24 * 18 / 2
    assert rows["Aces"][1] == 0
    assert rows["Ligers"][1] == 1
