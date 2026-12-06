"""stage_site.py — copy the pages a refresh built into the deploy staging dir.

    python scripts/ci/stage_site.py --src xfp-model/docs --out .cache/site docs/index.html ...

refresh_dashboards.py step 5 calls this with ONLY the pages whose builds
succeeded (a failed builder's page is withheld, never staged). The workflow
then uploads `--out` and assemble_site.py fills the rest from the live site.
Replaces the old commit-and-push into xfp-model (2026-12-06).
"""
from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path


def stage(src: Path, out: Path, pages: list[str]) -> list[str]:
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    staged = []
    for page in pages:
        name = Path(page).name
        f = src / name
        if f.is_file() and f.stat().st_size > 0:
            shutil.copy2(f, out / name)
            staged.append(name)
        else:
            print(f"  ! {f} missing or empty, not staged")
    return staged


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--src", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("pages", nargs="+")
    a = ap.parse_args(argv)
    staged = stage(a.src, a.out, a.pages)
    print(f"staged {len(staged)} page(s) into {a.out}: {staged}")
    return 0 if staged else 1


if __name__ == "__main__":
    sys.exit(main())
