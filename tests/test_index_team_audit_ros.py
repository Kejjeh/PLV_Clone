"""Team Audit rest-of-season totals follow the part of the season that is left."""
from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts" / "xfp"))

import build_index_dashboard as bid

SKUBAL = 669373


def _audit(monkeypatch, *, team_games_to, left, starts):
    """Run the real audit with one ace, one reliever and one IL stash."""
    import plv_clone.league_state as ls

    class League:
        def all_teams(self):
            return pd.DataFrame([
                {"player_name": "Tarik Skubal", "position": "SP", "team_name": bid.MY_TEAM_NAME},
                {"player_name": "Mason Miller", "position": "RP", "team_name": bid.MY_TEAM_NAME},
                {"player_name": "Landon Knack", "position": "SP", "team_name": bid.MY_TEAM_NAME},
            ])

        def standings(self):
            return pd.DataFrame()

    volume = pd.DataFrame({"mlbam_id": [SKUBAL], "proj_ros_starts": [starts],
                           "team_games_to": [team_games_to],
                           "team_games_remaining_implied": [left]})
    # Not committed: built on the PC from raw data.
    relievers = pd.DataFrame({"pitcher": [695243], "year": [bid.SEASON_YEAR], "split_day": [159],
                              "fp_with_role_to": [276.0], "g_to": [55], "sv_to": [32],
                              "hld_to": [0], "role_lag1": ["CLOSER"]})
    real = pd.read_csv

    def read_csv(path, *args, **kwargs):
        name = Path(path).name
        if name == "xfp_sp_volume_projections.csv":
            return volume
        if name == "rolling_relievers_2018_2026.csv":
            return relievers
        return real(path, *args, **kwargs)

    monkeypatch.setattr(ls, "LeagueState", League)
    monkeypatch.setattr(bid, "_pitcher_names", lambda: pd.DataFrame(
        {"pitcher": [695243], "name": ["Mason Miller"]}))
    monkeypatch.setattr(bid.pd, "read_csv", read_csv)
    audit = bid.build_team_audit()
    assert "error" not in audit, audit
    found = {}

    def walk(node):
        if isinstance(node, dict):
            if "ros_fp" in node and "bucket" in node:
                found[node["name"]] = node
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for value in node:
                walk(value)

    walk(audit)
    return found


def test_late_season_totals_use_the_games_left(monkeypatch):
    players = _audit(monkeypatch, team_games_to=138, left=24, starts=4.8)
    ace, closer, stash = (players[n] for n in ("Tarik Skubal", "Mason Miller", "Landon Knack"))
    assert ace["ros_fp"] == pytest.approx(ace["fp_per"] * 4.8)
    assert closer["ros_fp"] == pytest.approx(276.0 * 24 / 138)
    assert stash["marcel_3yr"] and stash["ros_fp"] == pytest.approx(
        stash["marcel_3yr"] * 24 * 24 / 162)


def test_late_may_matches_the_old_fixed_numbers(monkeypatch):
    players = _audit(monkeypatch, team_games_to=67, left=95, starts=19.0)
    assert players["Mason Miller"]["ros_fp"] == pytest.approx(276.0 * 1.42, rel=0.01)
    stash = players["Landon Knack"]
    assert stash["ros_fp"] == pytest.approx(stash["marcel_3yr"] * 14, rel=0.02)
