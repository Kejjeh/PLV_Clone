"""projection_ensemble puts outside projections on the scale of our own."""
from __future__ import annotations

import math
import sys

import pandas as pd

from plv_clone.paths import ROOT

sys.path.insert(0, str(ROOT / "scripts" / "xfp"))
import projection_ensemble as pe

HITTER = {"PA": 600, "H": 150, "2B": 30, "3B": 2, "HR": 25, "R": 85, "RBI": 80,
          "SB": 10, "BB": 60, "HBP": 5, "SO": 120}
STARTER = {"GS": 30, "G": 30, "IP": 180, "H": 160, "ER": 70, "BB": 50, "HBP": 6, "SO": 190}


def test_hitter_rate_uses_full_league_scoring():
    """rh3 is full scoring; leaving out R, RBI and SB put every outside
    projection about 0.23 FP/PA low, so our model looked bullish on everyone."""
    tb = 93 + 2 * 30 + 3 * 2 + 4 * 25
    assert math.isclose(pe.hitter_fp_per_pa(HITTER),
                        (85 + tb + 80 + 60 + 5 + 10 - 120) / 600)


def test_starter_rate_is_per_start():
    assert math.isclose(pe.pitcher_fp_per_g(STARTER),
                        (190 + 180 * 3.3 - 160 - 2 * 70 - 50 - 6) / 30)


def test_relief_heavy_line_has_no_per_start_rate():
    """A season of relief divided by a fraction of a start read 856 FP/start."""
    reliever = {**STARTER, "GS": 0.1, "G": 60, "IP": 62}
    assert math.isnan(pe.pitcher_fp_per_g(reliever))
    assert math.isnan(pe.pitcher_fp_per_g({**reliever, "GS": 0}))
    assert math.isnan(pe.pitcher_fp_per_g({**reliever, "GS": 0, "G": 0}))


def test_committed_outside_projections_land_on_our_scale():
    hit = pe.load_external("hitters")
    regulars = hit[hit["pa"] >= 400].groupby("system")["fp_per_pa"].mean()
    assert len(regulars) == 4 and regulars.between(0.40, 0.65).all(), regulars.to_dict()
    pit = pe.load_external("pitchers")
    assert pit["fp_per_g"].max() < 25


def test_committed_hitter_output_is_not_one_sided():
    df = pd.read_csv(pe.OUT / "projection_ensemble_hitters.csv")
    bullish = (df["xfp_rh3_per_pa"] > df["ext_mean_fp_per_pa"]).mean()
    assert 0.2 < bullish < 0.8
