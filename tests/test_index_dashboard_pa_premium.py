"""PA Prem compares a hitter's plate appearances per club game with 3.5.

It divided the season's plate appearances by 35 games, the count on 2026-05-06,
so by September a regular looked like he batted 17 times a game.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts" / "xfp"))

import build_index_dashboard as B


def test_pa_premium_uses_the_clubs_real_game_count(tmp_path, monkeypatch):
    h2 = pd.read_csv(ROOT / "data" / "outputs" / "xfp_h2_projections.csv").head(2)
    h2 = h2.assign(batter=[1, 2], xfp_h2_per_pa=[0.5, 0.5], pa_premium=[99.0, 99.0])
    h2.to_csv(tmp_path / "h2.csv", index=False)
    pd.DataFrame({"mlbam_id": [1], "pa_per_teamgame_to": [4.3]}).to_csv(tmp_path / "volume.csv", index=False)
    monkeypatch.setattr(B, "H2_PROJ_CSV", tmp_path / "h2.csv")
    monkeypatch.setattr(B, "H_VOLUME_CSV", tmp_path / "volume.csv")
    records = {r["mlbId"]: r for r in B.build_hitter_records()[0]}
    assert records[1]["paPremium"] == pytest.approx(0.4)
    assert records[2]["paPremium"] is None
