"""The main page's pitcher table is built from files the nightly refresh rewrites.

It used to start from the V11 projections file, frozen at its 2026-05-04 inputs:
its names, K% and "prev" projection stayed on the page, and in the add/drop
suggestions, for the rest of the season.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts" / "xfp"))

import build_index_dashboard as B
import xfp_v12_lock

OUT = ROOT / "data" / "outputs"
SEASON = B.SEASON_YEAR
VETERAN, ROOKIE = 101, 102


@pytest.fixture
def files(tmp_path, monkeypatch):
    rp3 = pd.read_csv(OUT / "xfp_rp3_projections.csv").head(2)
    rp3 = rp3.assign(pitcher=[VETERAN, ROOKIE], player_name=["Veteran, A", "Rookie, B"],
                     gs_to=[29, 1], fp_per_start_to=[13.5, 9.0], xfp_rp3_per_start=[12.0, 8.0],
                     xfp_rp3_per_start_sched=[13.0, 8.0], prior_fp_per_start=[11.0, 10.0])
    multi = pd.DataFrame({"pitcher": [VETERAN, VETERAN, ROOKIE],
                          "year": [SEASON, SEASON - 1, SEASON - 1],
                          "k_pct": [0.31, 0.20, 0.40], "swstr_pct": [0.14, 0.10, 0.20],
                          "ip_per_start": [5.9, 5.0, 4.0]})
    v12 = pd.DataFrame({"pitcher": [VETERAN], "xfp_v12": [14.0], "il_60_stints_lag1": [1.0]})
    volume = pd.DataFrame({"mlbam_id": [VETERAN], "proj_ros_starts": [4.0],
                           "team_games_to": [138], "team_games_remaining_implied": [24]})
    for name, frame in {"RP1_PROJ_CSV": rp3, "MULTI_CSV": multi, "V12_PROJ_CSV": v12,
                        "SP_VOLUME_CSV": volume}.items():
        frame.to_csv(tmp_path / f"{name}.csv", index=False)
        monkeypatch.setattr(B, name, tmp_path / f"{name}.csv")
    return tmp_path


def _records():
    return {r["mlbId"]: r for r in B.build_records()[0]}


def test_every_rp3_pitcher_is_listed_with_this_seasons_numbers(files):
    veteran = _records()[VETERAN]
    assert (veteran["name"], veteran["gs"], veteran["fpActual"]) == ("Veteran, A", 29, 13.5)
    assert (veteran["kPct"], veteran["swstrPct"], veteran["ipPerStart"]) == (0.31, 0.14, 5.9)
    assert (veteran["xfpV12"], veteran["il60Lag1"], veteran["xfpPrior"]) == (14.0, 1, 11.0)
    assert veteran["delta"] == 0.5


def test_last_seasons_rates_are_not_shown_as_this_seasons(files):
    rookie = _records()[ROOKIE]
    assert rookie["kPct"] is None and rookie["swstrPct"] is None and rookie["ipPerStart"] is None
    assert rookie["xfpV12"] is None


def test_a_pitcher_with_no_starts_has_no_actual(files):
    """rp3 fills fp_per_start_to with the prior when a pitcher has not started
    this season. The page data and CSV download must not call that an actual."""
    rp3 = pd.read_csv(B.RP1_PROJ_CSV)
    rp3.loc[rp3["pitcher"] == ROOKIE, ["gs_to", "fp_per_start_to"]] = [0, 10.0]
    rp3.to_csv(B.RP1_PROJ_CSV, index=False)
    rookie = _records()[ROOKIE]
    assert (rookie["gs"], rookie["xfpPrior"]) == (0, 10.0)
    assert rookie["fpActual"] is None and rookie["fpTotal"] is None and rookie["delta"] is None
    assert _records()[VETERAN]["fpActual"] == 13.5


def test_season_total_is_rate_times_projected_starts(files):
    records = _records()
    assert records[VETERAN]["rosTotalFp"] == 48.0
    assert records[VETERAN]["rosTotalFpSched"] == 52.0
    assert records[ROOKIE]["rosTotalFp"] is None   # the volume model has no row for him


def test_nobody_is_called_a_free_agent_when_espn_is_down(files, monkeypatch):
    from plv_clone import league_state

    def down():
        raise RuntimeError("ESPN is down")

    monkeypatch.setattr(league_state, "LeagueState", down)
    assert {r["roster"] for r in _records().values()} == {None}


@pytest.mark.parametrize("module", [B, xfp_v12_lock], ids=lambda m: m.__name__)
def test_nothing_reads_the_frozen_v11_projections(module):
    assert "xfp_v11_projections" not in Path(module.__file__).read_text(encoding="utf-8")
