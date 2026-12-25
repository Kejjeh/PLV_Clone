"""The Advisory tab embeds an on-demand panel only while it is current.

Nothing nightly runs these scripts, so the 2026 index kept showing May's
"you are under cap this week" into September."""
from __future__ import annotations

import ast
import json
import sys
from datetime import date, timedelta

import pytest

from plv_clone.paths import ROOT

sys.path.insert(0, str(ROOT / "scripts" / "xfp"))
import build_index_dashboard as bid


@pytest.fixture
def panel(tmp_path, monkeypatch):
    out = tmp_path / "data" / "outputs"
    out.mkdir(parents=True)
    monkeypatch.setattr(bid, "ROOT", tmp_path)

    def write(fname, payload):
        (out / fname).write_text(json.dumps(payload), encoding="utf-8")
    return write


def _days_ago(n):
    return str(date.today() - timedelta(days=n))


def test_current_panel_is_embedded(panel):
    panel("punt_detector.json", {"as_of": _days_ago(7), "advice": ["x"]})
    out = bid.build_advisory_payload()
    assert out["punt_detector"]["advice"] == ["x"]
    assert out["hidden_panels"] == []


def test_old_undated_and_broken_panels_are_hidden_and_named(panel):
    panel("punt_detector.json", {"as_of": _days_ago(8), "advice": ["stale"]})
    panel("monte_carlo.json", {"n_sims": 10})
    panel("opponent_scouting.json", [{"team_id": 1}])      # pre-as_of list format
    (bid.ROOT / "data/outputs/waiver_watch.json").write_text("{oops", encoding="utf-8")
    out = bid.build_advisory_payload()
    for key in ("punt_detector", "monte_carlo", "opponent_scouting", "waiver_watch"):
        assert out[key] is None, key
    assert {h["file"]: h["as_of"] for h in out["hidden_panels"]} == {
        "punt_detector": _days_ago(8), "monte_carlo": None,
        "opponent_scouting": None, "waiver_watch": None}


@pytest.mark.parametrize("fname", [f for _, f in bid.ADVISORY_PANELS])
def test_every_panel_writer_stamps_as_of(fname):
    """An unstamped writer would be hidden forever, even right after a run."""
    script = {"eligibility_changes.json": "eligibility_watch.py"}.get(
        fname, fname.replace(".json", ".py"))
    tree = ast.parse((ROOT / "scripts/xfp" / script).read_text(encoding="utf-8"))
    keys = {k.value for d in ast.walk(tree) if isinstance(d, ast.Dict)
            for k in d.keys if isinstance(k, ast.Constant)}
    assert "as_of" in keys, script
