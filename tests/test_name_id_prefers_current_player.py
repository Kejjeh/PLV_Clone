"""A name shared by two players must resolve to the one who is playing now.

Defect (found 2026-12-25): both name -> MLBAM caches kept the FIRST row per name
and the multi-year files run oldest to newest, so the retired namesake won. The
2026 hitter Jose Fernandez (699912) drew the id of the pitcher who last batted
in 2016 (605228); that id is the game-log join and the Monte Carlo draw key. The
API fallback had the same shape: asked for a hitter, it preferred a pitcher.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts" / "xfp"))

import build_matchup_dashboard as BMD
import lib.leverage_engine as E

from plv_clone.mlb_stats import resolve_mlbam

HITTERS = """year,batter,player_name
2015,605228,José Fernández
2016,605228,José Fernández
2025,571970,Max Muncy
2025,691777,Max Muncy
2026,699912,Jose Fernandez
2026,571970,Max Muncy
2026,691777,Max Muncy
"""
SPS = """year,pitcher,player_name
2016,605228,"Fernández, José"
2021,663531,"Allen, Logan"
2025,671106,"Allen, Logan"
"""
RELIEVERS = """season,year,pitcher,name
2020,2020,111,Some Reliever
"""


@pytest.fixture
def caches(tmp_path, monkeypatch):
    (tmp_path / "hitters_multiyr_2015_2026.csv").write_text(HITTERS, encoding="utf-8")
    (tmp_path / "sp_multiyr_2015_2025.csv").write_text(SPS, encoding="utf-8")
    (tmp_path / "relievers_multiyr_2018_2026.csv").write_text(RELIEVERS, encoding="utf-8")
    monkeypatch.setattr(BMD, "CACHE", tmp_path)


def test_shared_hitter_name_goes_to_the_most_recent_season(caches):
    assert BMD.player_mlbam_lookup("Jose Fernandez", cache={}) == 699912


def test_shared_pitcher_name_goes_to_the_most_recent_season(caches):
    assert BMD._pitcher_mlbam_lookup("Logan Allen", cache={}) == 671106


def test_pitcher_cache_still_finds_a_pitcher_whose_name_a_hitter_now_has(caches):
    assert BMD._pitcher_mlbam_lookup("Jose Fernandez", cache={}) == 605228


def test_same_season_namesakes_keep_file_order(caches):
    # Recency cannot separate two active players; KNOWN_COLLISIONS does.
    assert BMD.player_mlbam_lookup("Max Muncy", cache={}) == 571970


def test_a_name_only_in_the_reliever_file_still_resolves(caches):
    assert BMD.player_mlbam_lookup("Some Reliever", cache={}) == 111


# ── API fallback (audit 2026-09-19, O5) ──────────────────────────────────────

def _api(*people):
    payload = {"people": [{"id": i, "primaryPosition": {"abbreviation": pos}}
                          for i, pos in people]}
    return lambda url, **kw: type("R", (), {"json": staticmethod(lambda: payload)})()


def test_api_hitter_lookup_skips_the_pitcher_namesake():
    get = _api((1, "P"), (2, "SS"))
    assert resolve_mlbam(["Same Name"], kind="batter", http_get=get) == {"Same Name": 2}
    assert resolve_mlbam(["Same Name"], http_get=get) == {"Same Name": 1}


def test_api_hitter_lookup_accepts_a_two_way_player():
    assert resolve_mlbam(["Two Way"], kind="batter",
                         http_get=_api((1, "P"), (3, "TWP"))) == {"Two Way": 3}


def test_api_hitter_lookup_is_missing_not_a_pitcher():
    assert resolve_mlbam(["Only Arms"], kind="batter", http_get=_api((1, "P"))) == {}


def test_api_rejects_an_unknown_kind():
    with pytest.raises(ValueError):
        resolve_mlbam(["X"], kind="hitter", http_get=_api((1, "P")))


def test_api_cache_keeps_the_two_kinds_apart(monkeypatch):
    monkeypatch.setattr(BMD, "resolve_mlbam",
                        lambda names, kind: {names[0]: 2 if kind == "batter" else 1})
    cache = {}
    assert BMD._resolve_mlbam_via_api("Same Name", cache=cache) == 1
    assert BMD._resolve_mlbam_via_api("Same Name", kind="batter", cache=cache) == 2


def test_engine_asks_the_api_for_a_hitter(monkeypatch):
    asked = []
    monkeypatch.setattr(E, "player_mlbam_lookup", lambda name: None)
    monkeypatch.setattr(E, "_resolve_mlbam_via_api",
                        lambda name, kind="pitcher": asked.append(kind) or 7)
    p = type("P", (), {"name": "New Bat", "position": "OF", "proTeam": "NYY"})()
    assert E.resolve_player_mlbam(p) == 7
    assert asked == ["batter"]


def test_hitter_report_still_prints_when_the_dashboard_cannot_be_imported(monkeypatch, capsys):
    """hitter_sustainability swaps in stand-in lookups when the import fails;
    they must accept the same arguments as the real ones."""
    import hitter_sustainability as hs
    calls = []
    monkeypatch.setitem(sys.modules, "build_matchup_dashboard", None)
    monkeypatch.setitem(sys.modules, "sustainability_logger",
                        type("L", (), {"log_call": staticmethod(lambda **k: calls.append(k))}))
    monkeypatch.setattr(sys, "argv", ["x", "--players", "Juan Soto", "--brief"])
    hs.main()
    assert "Juan Soto" in capsys.readouterr().out
    assert [c["player_id"] for c in calls] == [None]
