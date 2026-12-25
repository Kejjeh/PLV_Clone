"""rollover_scan.py — list every current-season literal on the nightly path.

    python scripts/ci/rollover_scan.py                 # year = league_config.SEASON_YEAR
    python scripts/ci/rollover_scan.py --year 2026 --md docs/rollover_inventory.md

WHY THIS EXISTS
`league_config.SEASON_YEAR` is meant to be the one rollover switch, and
`tests/test_season_year_single_source.py` keeps `scripts/xfp/lib` honest. The
nightly scripts outside lib are not policed: on 2026-12-06 they still carried
the season as file names (`pitcher_schedule_2026.csv`, `*_2018_2026.csv`),
calendar constants (`SEASON_END = date(2026, 9, 28)`, the cap_math period
table) and dict keys (`SEASON_STARTS`). Bumping SEASON_YEAR alone leaves those
reading or writing last season's files while reporting success.

This tool is read-only. It finds the literals so a rollover is a reviewed
list, not a search. It does not judge them: some are legitimate history (a
validated panel's last year, an era boundary). Each hit is a line to read,
not a line to change.

SCOPE (discovery, not enumeration — don't-do #18)
- every script that refresh_dashboards.py or refresh_all.py runs,
- the whole `src/plv_clone` package and `scripts/xfp/lib`,
- every repo module any of those import, followed all the way down.

WHAT COUNTS
- an int literal equal to the year (`2026`),
- the year after it (`2027`), the open end of a `range(2018, 2027)`,
- a string literal containing the year (`'2026-03-26'`, `'..._2018_2026.csv'`).
Docstrings and comments are skipped; they are history, not behaviour.

Offline, no data files needed. Exit code is always 0: this is an inventory.
"""
from __future__ import annotations

import argparse
import ast
import re
import sys
from dataclasses import dataclass
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
XFP = REPO / "scripts" / "xfp"
DRIVERS = (XFP / "refresh_dashboards.py", XFP / "refresh_all.py")

_PATH_RE = re.compile(r"scripts/[\w/]+\.py")
_BARE_RE = re.compile(r"['\"](\w+\.py)['\"]")


@dataclass(frozen=True)
class Hit:
    path: str
    line: int
    kind: str      # "int" | "str"
    text: str


def nightly_files() -> list[Path]:
    """Every .py file the nightly drivers run, plus the package and lib."""
    found: set[Path] = set(DRIVERS)
    for driver in DRIVERS:
        src = driver.read_text(encoding="utf-8")
        for rel in _PATH_RE.findall(src):
            p = REPO / rel
            if p.is_file():
                found.add(p)
        # refresh_all's stage table names bare script files under scripts/xfp
        for name in _BARE_RE.findall(src):
            p = XFP / name
            if p.is_file():
                found.add(p)
    found.update((REPO / "src" / "plv_clone").rglob("*.py"))
    found.update((XFP / "lib").glob("*.py"))
    queue = list(found)
    while queue:
        for p in _repo_imports(queue.pop()) - found:
            found.add(p)
            queue.append(p)
    return sorted(found)


def _repo_imports(path: Path) -> set[Path]:
    """Repo files that `path` imports, at module level or inside a function.

    Scripts reach each other as `scripts.xfp.x`, as `x` (scripts/xfp is on
    sys.path) and from their own folder, so all three roots are tried."""
    try:
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    except SyntaxError:
        return set()
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.update(a.name for a in node.names)
        elif isinstance(node, ast.ImportFrom) and not node.level and node.module:
            names.add(node.module)
            names.update(f"{node.module}.{a.name}" for a in node.names)
    out: set[Path] = set()
    for name in names:
        rel = Path(*name.split(".")).with_suffix(".py")
        for root in (REPO, XFP, path.parent):
            if (root / rel).is_file():
                out.add(root / rel)
    return out


def _docstring_ids(tree: ast.AST) -> set[int]:
    ids: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef,
                             ast.ClassDef)):
            body = getattr(node, "body", [])
            if (body and isinstance(body[0], ast.Expr)
                    and isinstance(body[0].value, ast.Constant)
                    and isinstance(body[0].value.value, str)):
                ids.add(id(body[0].value))
    return ids


def scan_file(path: Path, year: int) -> list[Hit]:
    src = path.read_text(encoding="utf-8")
    try:
        tree = ast.parse(src, filename=str(path))
    except SyntaxError:
        return [Hit(str(path.relative_to(REPO)), 0, "error", "could not parse")]
    skip = _docstring_ids(tree)
    lines = src.splitlines()
    ystr = str(year)
    hits: list[Hit] = []
    seen: set[tuple[int, str]] = set()
    for node in ast.walk(tree):
        if not isinstance(node, ast.Constant) or id(node) in skip:
            continue
        v = node.value
        if isinstance(v, bool):
            continue
        if isinstance(v, int) and v in (year, year + 1):
            kind = "int"
        elif isinstance(v, str) and ystr in v:
            kind = "str"
        else:
            continue
        key = (node.lineno, kind)
        if key in seen:
            continue
        seen.add(key)
        text = lines[node.lineno - 1].strip() if node.lineno <= len(lines) else ""
        hits.append(Hit(str(path.relative_to(REPO)).replace("\\", "/"),
                        node.lineno, kind, text[:140]))
    return sorted(hits, key=lambda h: h.line)


def scan(year: int) -> dict[str, list[Hit]]:
    out: dict[str, list[Hit]] = {}
    for p in nightly_files():
        hits = scan_file(p, year)
        if hits:
            out[str(p.relative_to(REPO)).replace("\\", "/")] = hits
    return out


def to_markdown(result: dict[str, list[Hit]], year: int, n_files: int) -> str:
    total = sum(len(h) for h in result.values())
    rows = sorted(result.items(), key=lambda kv: (-len(kv[1]), kv[0]))
    out = [
        f"# Season-literal inventory for {year}",
        "",
        ("Generated by `python scripts/ci/rollover_scan.py "
         f"--year {year} --md <path>`. Do not hand-edit; re-run it."),
        "",
        f"{total} literal(s) in {len(result)} of {n_files} files on the nightly path.",
        "",
        "| file | int | str |",
        "|---|---:|---:|",
    ]
    for f, hits in rows:
        ni = sum(h.kind == "int" for h in hits)
        out.append(f"| `{f}` | {ni} | {len(hits) - ni} |")
    out.append("")
    for f, hits in rows:
        out.append(f"## `{f}`")
        out.append("")
        for h in hits:
            out.append(f"- L{h.line} ({h.kind}): `{h.text.replace('`', chr(39))}`")
        out.append("")
    return "\n".join(out)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--year", type=int, default=None,
                    help="season to look for (default: league_config.SEASON_YEAR)")
    ap.add_argument("--md", type=Path, default=None,
                    help="write a markdown inventory to this path")
    args = ap.parse_args(argv)

    year = args.year
    if year is None:
        sys.path.insert(0, str(REPO / "src"))
        from plv_clone.league_config import SEASON_YEAR
        year = SEASON_YEAR

    n_files = len(nightly_files())
    result = scan(year)
    total = sum(len(h) for h in result.values())
    for f, hits in sorted(result.items(), key=lambda kv: (-len(kv[1]), kv[0])):
        print(f"{len(hits):4d}  {f}")
    print(f"\n{total} literal(s) equal to or containing {year} in "
          f"{len(result)} of {n_files} nightly-path files.")
    if args.md:
        args.md.write_text(to_markdown(result, year, n_files) + "\n", encoding="utf-8")
        print(f"wrote {args.md}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
