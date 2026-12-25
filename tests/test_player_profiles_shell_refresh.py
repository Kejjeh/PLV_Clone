"""The daily profiles build republishes the page when its template changed.

The refresh used to skip the page whenever one was on disk. A template that read
a renamed data key then stayed unpublished, and the live page kept asking the new
data file for the old key.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts" / "xfp"))

import build_player_profiles_dashboard as builder


@pytest.fixture
def daily_build(tmp_path, monkeypatch):
    shell = tmp_path / "player_profiles.html"
    monkeypatch.setattr(builder, "OUT_LOCAL", shell)
    monkeypatch.setattr(builder, "OUT_PUB", tmp_path / "site" / shell.name)
    monkeypatch.setattr(builder, "build_payload",
                        lambda: {"hitters": [], "sps": [], "years": [2025, 2026]})
    monkeypatch.setattr(sys, "argv", ["build", "--payload-only"])

    def run():
        builder.main()
        return shell

    return run


def test_a_changed_template_is_written(daily_build):
    shell = daily_build()
    current = shell.read_text(encoding="utf-8")
    shell.write_text("page from an older template", encoding="utf-8")
    assert daily_build().read_text(encoding="utf-8") == current


def test_an_unchanged_page_is_left_alone(daily_build):
    shell = daily_build()
    before = shell.stat().st_mtime_ns
    assert daily_build().stat().st_mtime_ns == before
    assert (shell.parent / "player_profiles_data.js").exists()


def test_the_published_copy_is_restored_every_run(daily_build, tmp_path, monkeypatch):
    """Pulling the site checkout can replace the page there with another one."""
    monkeypatch.setattr(builder.sys, "exit", lambda code: None)   # the made-up data file is tiny
    (tmp_path / "site").mkdir()
    published = tmp_path / "site" / "player_profiles.html"
    shell = daily_build()
    published.write_text("a redirect", encoding="utf-8")
    daily_build()
    assert published.read_text(encoding="utf-8") == shell.read_text(encoding="utf-8")
