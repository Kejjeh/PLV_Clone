"""Hand-run scripts read this season's data, not 2026's, once SEASON_YEAR moves.

rollover_scan only follows the nightly drivers, so it does not see these.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts" / "xfp"))
sys.path.insert(0, str(ROOT / "scripts" / "ci"))

import peak_decay_calculator
import rollover_scan

SCRIPTS = ["closer_rank", "sp_stuff_alert", "stream_pick", "monitor_drift",
           "build_sp_pl_board", "build_hitter_pl_board", "peak_decay_calculator"]


@pytest.mark.parametrize("name", SCRIPTS)
def test_no_literal_pins_2026(name):
    hits = rollover_scan.scan_file(ROOT / "scripts" / "xfp" / f"{name}.py", 2026)
    span_files = ("_2018_2026.csv", "_2015_2026.csv")   # every season, year in a column
    assert [h for h in hits if not any(s in h.text for s in span_files)] == []


def test_peak_types_come_from_this_seasons_newest_audit(tmp_path, monkeypatch):
    monkeypatch.setattr(peak_decay_calculator, "RESEARCH_DIR", tmp_path)
    season = peak_decay_calculator.SEASON_YEAR
    pd.DataFrame({"batter": [0]}).to_csv(tmp_path / f"league_sust_full_{season - 1}-09-01.csv", index=False)
    assert peak_decay_calculator._load_sust_csv() is None
    for batter, day in enumerate(["05-25", "07-08"], start=1):
        pd.DataFrame({"batter": [batter]}).to_csv(tmp_path / f"league_sust_full_{season}-{day}.csv", index=False)
    assert peak_decay_calculator._load_sust_csv()["batter"].tolist() == [2]
