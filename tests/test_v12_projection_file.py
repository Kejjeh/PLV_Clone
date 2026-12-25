"""The V12 projections file names its pitchers from the data the model reads.

It copied names and season actuals from the V11 file, frozen in May 2026, so a
pitcher who arrived later had neither.
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts" / "xfp"))

import xfp_v12_lock as V12


def test_names_and_actuals_follow_the_season(tmp_path, monkeypatch):
    rng = np.random.default_rng(0)
    years = [*V12.TRAIN_YEARS, V12.SEASON_YEAR]
    panel = pd.DataFrame([{"pitcher": p, "year": y, "player_name": f"Arm, {p}", "gs": 20}
                          for y in years for p in range(1, 41)])
    for column in [*V12.V12_FEATS, "k_pct"]:
        panel[column] = rng.normal(size=len(panel))
    panel["fp_per_start_actual"] = 10 + panel["zone_pct"] + rng.normal(size=len(panel))
    monkeypatch.setattr(V12, "load_substrate", lambda: panel)
    monkeypatch.setattr(V12, "cross_year_evaluate", lambda *a, **k: {"r": 0.5, "k_bias_hi": 0.0})
    monkeypatch.setattr(V12, "build_blended_inputs",
                        lambda df, feats: df[df["year"] == V12.SEASON_YEAR][["pitcher", *feats]])
    monkeypatch.setattr(V12, "OUT_CSV", tmp_path / "v12.csv")
    monkeypatch.setattr(V12, "OUT_PKL", tmp_path / "v12.pkl")
    V12.main()

    out = pd.read_csv(tmp_path / "v12.csv").set_index("pitcher")
    now = panel[panel["year"] == V12.SEASON_YEAR].set_index("pitcher")
    assert len(out) == 40
    assert out["player_name"].to_dict() == now["player_name"].to_dict()
    for column in ("gs", "fp_per_start_actual", "k_pct"):
        np.testing.assert_allclose(out[f"{column}_{V12.SEASON_YEAR}"].sort_index(), now[column])
