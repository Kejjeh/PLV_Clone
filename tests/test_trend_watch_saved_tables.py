"""Physical Trend Watch renders on a machine with no statcast cache (issue #100)."""
from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts" / "xfp"))

import build_matchup_dashboard as bmd

from scripts.xfp.lib import trend_signal as ts

SOTO, SKUBAL, ROOKIE = 665742, 669373, 999001


def _season(year, bump):
    """Statcast rows for one season; `bump` moves Soto's bat and Skubal's velo."""
    rng = np.random.default_rng(year)
    frames = []
    batters = [SOTO, *range(1, 30)] + ([ROOKIE] if year == ts.SEASON_YEAR else [])
    for batter in batters:
        frames.append(pd.DataFrame({
            "batter": batter, "pitcher": 0, "type": "X", "events": "single",
            "estimated_woba_using_speedangle": 0.35, "attack_angle": rng.normal(10, 1, 220),
            "bat_speed": rng.normal(72 + (bump if batter == SOTO else 0), 1, 220)}))
    for pitcher in [SKUBAL, *range(101, 130)]:
        frames.append(pd.DataFrame({
            "batter": 0, "pitcher": pitcher, "type": "S", "events": "strikeout",
            "pitch_type": "FF", "woba_value": 0.0, "woba_denom": 1.0,
            "release_speed": rng.normal(96 - (bump if pitcher == SKUBAL else 0), 0.3, 120)}))
    return pd.concat(frames, ignore_index=True)


@pytest.fixture
def cache(tmp_path, monkeypatch):
    def clear():
        for fn in (ts._hitter_season, ts._pitcher_season, ts.hitter_trend_table,
                   ts.pitcher_trend_table, ts.hitter_level_table, ts.hitter_sb_sprint_trend):
            fn.cache_clear()

    monkeypatch.setattr(ts, "C", tmp_path)
    monkeypatch.setattr(ts, "OUT", tmp_path)
    pd.DataFrame({"batter": [SOTO, SOTO], "year": [ts.SEASON_YEAR - 1, ts.SEASON_YEAR],
                  "pa": [600, 600], "sb_per_pa": [0.02, 0.02], "sprint_speed": [27.0, 27.0]}
                 ).to_csv(tmp_path / "hitters_multiyr_2015_2026.csv", index=False)
    _season(ts.SEASON_YEAR - 1, 0).to_parquet(tmp_path / f"statcast_{ts.SEASON_YEAR - 1}.parquet")
    _season(ts.SEASON_YEAR, 6).to_parquet(tmp_path / f"statcast_{ts.SEASON_YEAR}.parquet")
    clear()

    def drop_statcast():
        for panel in tmp_path.glob("statcast_*.parquet"):
            panel.unlink()
        clear()

    yield SimpleNamespace(drop_statcast=drop_statcast)
    clear()


ROSTER = [SimpleNamespace(name="Juan Soto", proTeam="NYM", position="OF", eligibleSlots=["OF"]),
          SimpleNamespace(name="Tarik Skubal", proTeam="DET", position="SP",
                          eligibleSlots=["SP", "P"])]


def test_the_cloud_page_matches_the_nightly_page(cache):
    nightly = bmd.render_trend_watch(ROSTER)
    assert "Juan Soto" in nightly and "Tarik Skubal" in nightly
    ts.save_watch_tables()
    cache.drop_statcast()
    assert bmd.render_trend_watch(ROSTER) == nightly


def test_a_rookie_with_no_prior_year_does_not_need_the_statcast_cache(cache):
    ts.save_watch_tables()
    cache.drop_statcast()
    hitters, _, levels = ts.watch_tables()
    assert ROOKIE not in hitters.index
    tag, _ = ts.level_for_mlbam(ROOKIE, lvl_tbl=levels)
    assert "LEVEL" in tag


def test_no_cache_and_no_saved_tables_still_says_unavailable(cache):
    cache.drop_statcast()
    assert "unavailable this build" in bmd.render_trend_watch(ROSTER)


def test_last_seasons_saved_tables_are_not_shown_as_this_seasons(cache, monkeypatch):
    ts.save_watch_tables()
    cache.drop_statcast()
    monkeypatch.setattr(ts, "SEASON_YEAR", ts.SEASON_YEAR + 1)
    assert "unavailable this build" in bmd.render_trend_watch(ROSTER)
