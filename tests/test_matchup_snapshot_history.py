"""The "since last snapshot" note and the prediction history table read one
projection version, not the live/shadow pair every build logs (audit O6)."""
from __future__ import annotations

import sys

import pandas as pd
import pytest

from plv_clone.paths import ROOT

sys.path.insert(0, str(ROOT / "scripts" / "xfp"))
import build_matchup_dashboard as bmd


def _row(day, version, mine, opp, wp, period=22, opp_team="Rivals", ts="11:00"):
    return {"timestamp": f"{day}T{ts}:00", "date": day, "period": period,
            "my_team": "Ligers", "opp_team": opp_team, "my_wtd": 0.0,
            "my_projected_total": mine, "opp_wtd": 0.0,
            "opp_projected_total": opp, "win_probability": wp,
            "model_version": version}


@pytest.fixture
def history(tmp_path, monkeypatch):
    monkeypatch.setattr(bmd, "OUT", tmp_path)

    def write(*rows):
        pd.DataFrame(rows).to_csv(tmp_path / "predictions_history.csv", index=False)
    return write


def test_diff_compares_the_live_version_over_time(history):
    history(_row("2026-08-31", "baseline", 700.0, 640.0, 0.80),
            _row("2026-08-31", "MA_v1", 800.0, 700.0, 0.90),
            _row("2026-09-01", "baseline", 690.0, 645.0, 0.75),
            _row("2026-09-01", "MA_v1", 795.0, 710.0, 0.88))
    live = bmd.render_snapshot_diff("baseline")
    assert "-10.0" in live and "+5.0" in live and "-5.0 pp" in live
    shadow = bmd.render_snapshot_diff("MA_v1")
    assert "-5.0" in shadow and "+10.0" in shadow and "-2.0 pp" in shadow


def test_first_build_reports_no_change_instead_of_the_shadow_gap(history):
    history(_row("2026-08-31", "baseline", 700.0, 640.0, 0.80),
            _row("2026-08-31", "MA_v1", 800.0, 700.0, 0.90))
    assert bmd.render_snapshot_diff("baseline") == ""


def test_diff_does_not_subtract_last_weeks_opponent(history):
    history(_row("2026-08-30", "baseline", 380.0, 370.0, 0.60, period=21, opp_team="Others"),
            _row("2026-08-31", "baseline", 700.0, 640.0, 0.80))
    out = bmd.render_snapshot_diff("baseline")
    assert "First snapshot of this matchup" in out and "+320" not in out


def test_history_table_is_one_live_row_per_day(history):
    history(_row("2026-08-31", "baseline", 700.0, 640.0, 0.80),
            _row("2026-08-31", "MA_v1", 800.0, 700.0, 0.90),
            _row("2026-08-31", "baseline", 711.0, 640.0, 0.81, ts="15:00"),
            _row("2026-W35", "backfill_2025_bayes_shrink", 555.0, 500.0, 0.70),
            _row("2026-09-01", "baseline", 690.0, 645.0, 0.75))
    out = bmd.render_accuracy_history("baseline")
    assert out.count("<tr><td>") == 2
    assert "711.0" in out and "690.0" in out
    assert "700.0" not in out and "800.0" not in out and "555.0" not in out
