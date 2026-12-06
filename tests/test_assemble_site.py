"""Pins scripts/ci/assemble_site.py + stage_site.py, the Pages deploy path that
replaced committing dashboards into xfp-model (2026-12-06). Offline: every
fetch is a stub."""
from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent


def _load(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / "ci" / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


A = _load("assemble_site")
S = _load("stage_site")


def _fetcher(served: dict[str, bytes]):
    calls = []

    def fetch(url, timeout=120):
        calls.append(url)
        return served.get(url)
    fetch.calls = calls
    return fetch


def test_pages_match_the_refresh_publish_list():
    sys.path.insert(0, str(ROOT / "scripts" / "xfp"))
    import refresh_dashboards as R
    want = {p.removeprefix("docs/") for p in R.PUBLISH_PAGES_CORE + R.PUBLISH_PAGES_PROFILES}
    assert set(A.PAGES) == want


def test_first_deploy_fills_from_legacy_not_the_old_v11_page(tmp_path):
    staged = tmp_path / "staged"; staged.mkdir()
    (staged / "matchup.html").write_text("new matchup")
    served = {A.SITE_URL + "index.html": b"OLD V11 PAGE"}   # no manifest yet
    served.update({A.LEGACY_URL + p: f"legacy {p}".encode() for p in A.PAGES})
    m = A.assemble(staged, tmp_path / "out", fetch=_fetcher(served))
    out = tmp_path / "out"
    assert (out / "matchup.html").read_text() == "new matchup"
    assert (out / "index.html").read_text() == "legacy index.html"
    assert m["filled_from"] == A.LEGACY_URL
    assert json.loads((out / A.MANIFEST).read_text())["pages"]["matchup.html"]["from"] == "this deploy"


def test_later_deploys_fill_from_the_new_site(tmp_path):
    staged = tmp_path / "staged"; staged.mkdir()
    (staged / "live_dashboard.html").write_text("live")
    prev = {"pages": {"index.html": {"built_utc": "2027-04-01T11:00:00+00:00", "from": "this deploy"}}}
    served = {A.SITE_URL + A.MANIFEST: json.dumps(prev).encode()}
    served.update({A.SITE_URL + p: f"site {p}".encode() for p in A.PAGES})
    m = A.assemble(staged, tmp_path / "out", fetch=_fetcher(served))
    assert m["filled_from"] == A.SITE_URL
    assert (tmp_path / "out" / "index.html").read_text() == "site index.html"
    # a carried-over page keeps its original build time, not this deploy's
    assert m["pages"]["index.html"]["built_utc"] == "2027-04-01T11:00:00+00:00"


def test_a_page_found_nowhere_fails_the_deploy(tmp_path):
    staged = tmp_path / "staged"; staged.mkdir()
    with pytest.raises(SystemExit):
        A.assemble(staged, tmp_path / "out", fetch=_fetcher({}))


def test_stage_copies_only_named_nonempty_pages(tmp_path):
    src = tmp_path / "docs"; src.mkdir()
    (src / "index.html").write_text("x")
    (src / "matchup.html").write_text("")          # truncated build
    (src / "xfp_board.html").write_text("y")       # built but withheld
    out = tmp_path / "site"
    got = S.stage(src, out, ["docs/index.html", "docs/matchup.html"])
    assert got == ["index.html"]
    assert sorted(p.name for p in out.iterdir()) == ["index.html"]
