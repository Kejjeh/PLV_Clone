# scripts/xfp

Engines, nightly steps and hand-run tools. `docs/ARCHITECTURE.md` maps them.

- **Nightly:** `refresh_dashboards.py` runs every step in order and publishes the
  site. `refresh_all.py` is its model stage. Read those two for the live step list.
- **Models:** `xfp_rh3_pipeline.py` (hitters), `xfp_rp3_pipeline.py` (starters),
  `xfp_rprs2_pipeline.py` (relievers). The code is in `src/plv_clone/models/xfp/`.
- **Library:** `lib/`.
- **Hand-run tools:** the skills in `.claude/skills/` call them.
- **Frozen 2026 record:** `xfp_v7_pipeline.py`, `xfp_v8_*`, `xfp_v11_lock.py`,
  `v11_*spotcheck.py` and `xfp_rolling_ip.py`. The V12 step imports helpers from
  some of them. Don't run them to update a page.
- **Not run by anything:** `archive/`, `_attic/`, `_research/`, `research/`.
