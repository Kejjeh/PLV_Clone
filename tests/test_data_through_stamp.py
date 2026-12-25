"""The matchup page says how old its projection data is."""
from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts" / "xfp"))

import build_matchup_dashboard as bmd

from scripts.xfp.lib.freshness import (
    data_through,
    projection_data_through,
    write_projection_meta,
)


def test_data_through_skips_provisional_rows(tmp_path):
    panel = tmp_path / "statcast.parquet"
    pd.DataFrame({"game_date": ["2026-08-30", "2026-08-31", "2026-09-01"],
                  "source": ["savant", "savant", "gf_provisional"]}).to_parquet(panel)
    assert data_through(panel) == "2026-08-31"
    assert data_through(tmp_path / "absent.parquet") is None


def test_projection_date_survives_without_the_statcast_cache(tmp_path):
    """The hourly cloud build has only committed files."""
    meta = tmp_path / "meta.json"
    assert projection_data_through(meta) is None
    write_projection_meta(meta, through="2026-08-31")
    assert projection_data_through(meta) == "2026-08-31"


def test_stamp_flags_old_or_unknown_data():
    today = date(2026, 9, 1)
    assert bmd._data_through_stamp("2026-08-31", today) == (
        '<p class="data-through">Projection data through 2026-08-31</p>')
    assert "(7 days ago)" in bmd._data_through_stamp("2026-08-25", today)
    assert "unknown" in bmd._data_through_stamp(None, today)


def test_page_header_carries_the_stamp():
    source = (ROOT / "scripts" / "xfp" / "build_matchup_dashboard.py").read_text(encoding="utf-8")
    header = source.split("<header>", 1)[1].split("</header>", 1)[0]
    assert "{_data_through_stamp(projection_data_through())}" in header
