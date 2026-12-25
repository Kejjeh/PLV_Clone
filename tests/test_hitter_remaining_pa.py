"""Hitter rest-of-season PA: calendar days are not games played."""
from __future__ import annotations

import inspect

import pandas as pd

from plv_clone.league_config import SEASON_DAYS, SEASON_GAMES, remaining_pa
from plv_clone.models.xfp import rh3, rh3_april
from plv_clone.paths import ROOT


def test_agrees_with_games_actually_left():
    """On day 159 of 2026 clubs had about 24 games left. Reading day 159 as
    game 159 of 162 left everyday hitters 12 PA instead of about 105."""
    v = pd.read_csv(ROOT / "data/outputs/xfp_volume_projections.csv")
    day = int(v["split_day"].max())
    games_left = SEASON_GAMES - v["team_games_to"]
    actual = v["pa_to"] / v["team_games_to"] * games_left
    ours = remaining_pa(v["pa_to"], day)
    assert abs(ours.mean() / actual.mean() - 1) < 0.10


def test_season_boundaries():
    pa = pd.Series([400.0])
    assert remaining_pa(pa, SEASON_DAYS)[0] == 0
    assert remaining_pa(pa, SEASON_DAYS + 5)[0] == 0
    assert remaining_pa(pa, 93)[0] == 400      # halfway: as many again
    assert remaining_pa(pd.Series([0.0]), 0)[0] == 0


def test_both_hitter_models_use_it():
    for mod in (rh3, rh3_april):
        src = inspect.getsource(mod)
        assert "remaining_pa(valid['pa_to'], latest_split)" in src, mod.__name__
