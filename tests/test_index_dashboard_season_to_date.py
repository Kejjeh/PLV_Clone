"""The index Pitchers tab's GS / 2026 FP must be season-to-date (rp3, rebuilt
nightly), not the V11 file's YTD columns, which froze at 2026-05-04 while the
page said data through August (dashboard audit 2026-12-06)."""
from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts" / "xfp"))

import build_index_dashboard as B

OUT = ROOT / "data" / "outputs"


def test_gs_and_fp_actual_come_from_rp3_when_present(tmp_path, monkeypatch):
    # Two real V11 rows (all columns the builder reads), one of them scored by rp3.
    v11 = pd.read_csv(OUT / "xfp_v11_projections.csv").head(2).copy()
    ids = v11["pitcher"].tolist()
    v11[f"gs_{B.SEASON_YEAR}"] = [7, 6]
    v11[f"fp_per_start_actual_{B.SEASON_YEAR}"] = [10.0, 9.0]
    rp3 = pd.read_csv(OUT / "xfp_rp3_projections.csv").head(1).copy()
    rp3["pitcher"] = ids[0]
    rp3["gs_to"] = 29
    rp3["fp_per_start_to"] = 13.5
    v11.to_csv(tmp_path / "v11.csv", index=False)
    rp3.to_csv(tmp_path / "rp3.csv", index=False)
    monkeypatch.setattr(B, "PROJ_CSV", tmp_path / "v11.csv")
    monkeypatch.setattr(B, "V12_PROJ_CSV", tmp_path / "absent_v12.csv")
    monkeypatch.setattr(B, "RP1_PROJ_CSV", tmp_path / "rp3.csv")

    recs = B.build_records()[0]
    by = {r["mlbId"]: r for r in recs}
    assert by[ids[0]]["gs"] == 29 and by[ids[0]]["fpActual"] == 13.5   # rp3 season-to-date
    assert by[ids[1]]["gs"] == 6 and by[ids[1]]["fpActual"] == 9.0     # fallback: rp3 lacks him
