"""Issue #114: the three volume steps must not crash in a season's first weeks.

Before any club has played TEAMGAMES_TO_MIN games, no player qualifies, and
`predict` on the empty table raised "Found array with 0 sample(s)". Each step
now stops with a plain message and leaves its file untouched. The real steps
need caches that are only on the owner's PC, so this pins the shared guard and
checks that each step calls it before it predicts.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts" / "xfp"))

from lib.volume_model import make_pipe, nothing_to_project

STEPS = ["xfp_volume_pipeline.py", "xfp_sp_volume_pipeline.py",
         "xfp_rp_volume_pipeline.py"]


def test_the_crash_this_guards_against_is_real():
    pipe = make_pipe()
    pipe.fit([[0.0], [1.0], [2.0], [3.0], [4.0], [5.0]], [0, 1, 2, 3, 4, 5])
    empty = pd.DataFrame({"x": []})
    with pytest.raises(ValueError, match="0 sample"):
        pipe.predict(empty[["x"]].values)


def test_empty_table_stops_and_says_why(capsys):
    empty = pd.DataFrame({"x": []})
    assert nothing_to_project(empty, proj_year=2027, unit="SP volume",
                              min_team_games=15, out_csv="some.csv") is True
    said = capsys.readouterr().out
    assert "NO 2027 SP volume PROJECTION WRITTEN" in said
    assert "15 games" in said
    assert "left unchanged" in said and "previous season" in said


def test_rows_to_project_pass_through_quietly(capsys):
    rows = pd.DataFrame({"x": [1.0]})
    assert nothing_to_project(rows, proj_year=2027, unit="SP volume",
                              min_team_games=15, out_csv="some.csv") is False
    assert capsys.readouterr().out == ""


@pytest.mark.parametrize("step", STEPS)
def test_each_step_checks_before_it_predicts_or_writes(step):
    src = (ROOT / "scripts" / "xfp" / step).read_text(encoding="utf-8")
    guard = src.index("if nothing_to_project(df_26")
    assert guard < src.index("pipe.predict(df_26["), step
    assert guard < src.index(".to_csv(PROJ_CSV"), step
    after = src[guard:guard + 220]
    assert "min_team_games=TEAMGAMES_TO_MIN" in after and "return verdict" in after
