---
name: verify
description: Run the real product end to end on an invented Saturday, offline, in about 25 seconds - the nightly commands, the site package, and all six pages opened and used. Use after any change to scoring, projections, the matchup, the boards, the player cards, the profiles, the front page or the site scripts; when reviewing someone else's PR; or when asked "does it actually work", "verify this", "check it end to end".
---

# verify

```bash
python scripts/ci/verify.py        # expect VERIFY PASSED on the last line
```

Do not say that a page works on the strength of unit tests alone. Run this, then the smoke check and the full suite.

It copies the code to a temporary folder, writes invented projections there, and runs the nightly page-building commands against an invented ESPN league and seven invented ballgames between four clubs. The clock stands at Saturday, 5 PM Eastern. Then it compares with sums done by hand:

1. **Friday's box scores** become fantasy points.
2. **The week:** each player's rest of the week, both totals, the chance to win. One game is already final and Sunday has a doubleheader.
3. **The site:** the nightly package, the hourly one that keeps the other four pages and the profile data file, and a deploy that must be refused.
4. **The pages in jsdom:** sort, search, filter, switch season, simulate a swap, follow links between pages. Any console error, broken word, dead link or rendered markup fails.

Exit 2 means a tool is missing, and the message has the one command. The page tools stay outside the repo.

## Known faults

Lines marked `known` are faults already known. They do not fail the run. Fix one and its line reads `GONE`: turn that `fault(...)` in `verify_pages.mjs` into a `check(...)` in the same PR. Never add a line there to get past a failure you caused.

## When it fails

Decide which side is wrong before editing either.

- **The product:** fix it.
- **The expectation,** because behaviour was meant to change: redo the sum in `verify.py` by hand and change the constant with its working. Never paste what the page printed.

A change that adds a page, a page control, a site file or an MLB or ESPN address needs a line in `verify_world.py`, `verify.py` or `verify_pages.mjs` in the same PR. `PLV_VERIFY_KEEP=1` keeps the built site for a look.

## What it cannot see

- **The nightly driver.** It runs the page-building commands one by one, not `refresh_dashboards.py` or its publish gate.
- **Layout.** jsdom has no layout engine. Charts are not drawn, only asked for.
- **The models.** The projections are invented. Use `/golden-run` for a refactor of rh3, rp3 or rprs2, `/validate-feature` for a new feature, `/model-health` for accuracy and stale data.
- **Real ESPN and MLB replies.** The league is a stand-in for the espn-api package, not a recording. On the first build with real data use `/matchup-audit`.
- **Statcast sections** (trend watch, boom and bust, in-season charts): there is no Statcast file, as on the hourly cloud build.
- **Windows and the workflows.** For the code itself, `/production-audit`.

At the season rollover, move the dates in `verify_world.py` and redo the sums.
