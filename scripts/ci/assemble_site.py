"""assemble_site.py — build the complete GitHub Pages site for one deploy.

    python scripts/ci/assemble_site.py --staged <dir> --out _site

WHY THIS EXISTS (2026-12-06)
The dashboards used to be published by committing them into the xfp-model
repo: ~450 bot commits a season and a 42 MB data file re-committed nightly.
They now deploy as a GitHub Pages artifact from PLV_Clone. A Pages deploy
replaces the WHOLE site, but two jobs each build only part of it:

  * the nightly (daily-refresh.yml) builds every page,
  * the hourly in-game job (live-matchup.yml) builds matchup + live only.

So each deploy starts from the pages its own job built (`--staged`) and fills
every other page from what is live now. "Live now" is the new site when it
already carries this tool's `site_manifest.json`, otherwise the legacy
xfp-model copy (first deploy after the move). A page that can be found nowhere
fails the run: a deploy must never silently drop a dashboard.

Stdlib only, so it runs on a bare GitHub-hosted runner.
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
import urllib.error
import urllib.request
from datetime import UTC, datetime
from pathlib import Path

#: Every page the site serves. Must equal refresh_dashboards.PUBLISH_PAGES_CORE
#: + PUBLISH_PAGES_PROFILES with the `docs/` prefix stripped (pinned by
#: tests/test_assemble_site.py).
PAGES = (
    "index.html", "matchup.html", "live_dashboard.html",
    "triangulate.html", "xfp_board.html",
    "player_profiles.html", "player_profiles_data.js",
)

SITE_URL = "https://kejjeh.github.io/PLV_Clone/"
LEGACY_URL = "https://raw.githubusercontent.com/Kejjeh/xfp-model/main/docs/"
MANIFEST = "site_manifest.json"

_UA = {"User-Agent": "plv-clone-site-assembler"}


def _get(url: str, timeout: int = 120) -> bytes | None:
    try:
        req = urllib.request.Request(url, headers=_UA)
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.read() if r.status == 200 else None
    except (urllib.error.URLError, TimeoutError, OSError):
        return None


def fill_source(site_url: str, legacy_url: str, fetch=_get) -> tuple[str, dict]:
    """Where to copy pages this deploy did not build, and that site's manifest.

    The new site is trusted only once it carries our manifest; before that the
    URL serves the retired May-2026 V11 page, which must never be copied in.
    """
    raw = fetch(site_url + MANIFEST)
    if raw:
        try:
            return site_url, json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            pass
    return legacy_url, {}


def assemble(staged: Path, out: Path, *, site_url: str = SITE_URL,
             legacy_url: str = LEGACY_URL, fetch=_get,
             now: datetime | None = None) -> dict:
    now = now or datetime.now(UTC)
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    source, prev = fill_source(site_url, legacy_url, fetch)
    prev_pages = prev.get("pages", {})
    pages: dict[str, dict] = {}
    missing: list[str] = []
    for name in PAGES:
        local = staged / name
        if local.is_file() and local.stat().st_size > 0:
            shutil.copy2(local, out / name)
            pages[name] = {"built_utc": now.isoformat(timespec="seconds"),
                           "from": "this deploy"}
            continue
        body = fetch(source + name)
        if not body:
            missing.append(name)
            continue
        (out / name).write_bytes(body)
        pages[name] = prev_pages.get(name, {"built_utc": None, "from": source})
    if missing:
        raise SystemExit(
            f"assemble_site: {missing} not built by this job and not found at "
            f"{source} — refusing to deploy a site with pages missing.")
    manifest = {"assembled_utc": now.isoformat(timespec="seconds"),
                "filled_from": source, "pages": pages}
    (out / MANIFEST).write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    (out / ".nojekyll").write_text("", encoding="utf-8")
    return manifest


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--staged", type=Path, required=True,
                    help="directory holding the pages this job built")
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--site-url", default=SITE_URL)
    ap.add_argument("--legacy-url", default=LEGACY_URL)
    a = ap.parse_args(argv)
    m = assemble(a.staged, a.out, site_url=a.site_url, legacy_url=a.legacy_url)
    built = [p for p, v in m["pages"].items() if v.get("from") == "this deploy"]
    print(f"assembled {len(m['pages'])} pages into {a.out}; built here: {built}; "
          f"filled from {m['filled_from']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
