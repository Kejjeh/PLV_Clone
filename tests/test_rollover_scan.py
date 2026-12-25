"""Pins scripts/ci/rollover_scan.py: it finds season literals in code and
skips docstrings and comments (history, not behaviour). Offline."""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location(
    "rollover_scan", ROOT / "scripts" / "ci" / "rollover_scan.py")
rollover_scan = importlib.util.module_from_spec(_spec)
sys.modules["rollover_scan"] = rollover_scan  # dataclasses resolve via sys.modules
_spec.loader.exec_module(rollover_scan)


def test_scan_file_finds_code_literals_and_skips_docstrings(tmp_path, monkeypatch):
    monkeypatch.setattr(rollover_scan, "REPO", tmp_path)
    f = tmp_path / "m.py"
    f.write_text(
        '"""Module docstring mentions 2026."""\n'
        "# a comment about 2026\n"
        "YEAR = 2026\n"
        "PATH = 'rolling_2018_2026.csv'\n"
        "OTHER = 2025\n"
        "YEARS = range(2018, 2027)\n"
        "def f():\n"
        '    """2026 in a function docstring."""\n'
        "    return date(2026, 3, 26)\n",
        encoding="utf-8",
    )
    hits = rollover_scan.scan_file(f, 2026)
    assert [(h.line, h.kind) for h in hits] == [
        (3, "int"), (4, "str"), (6, "int"), (9, "int")]


def test_nightly_files_discovers_driver_scripts():
    files = {p.relative_to(ROOT).as_posix() for p in rollover_scan.nightly_files()}
    assert "scripts/xfp/refresh_dashboards.py" in files
    assert "src/plv_clone/league_config.py" in files
    # a script refresh_all names only by bare file name
    assert "scripts/xfp/build_rolling_hitters.py" in files


def test_nightly_files_follows_imports():
    """decision_console imports build_xfp_boards; no driver names it."""
    files = {p.relative_to(ROOT).as_posix() for p in rollover_scan.nightly_files()}
    assert "scripts/xfp/build_xfp_boards.py" in files
