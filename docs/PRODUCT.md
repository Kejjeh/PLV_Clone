# Product principles

What the fantasy layer is for, and how to choose when two good options conflict. The numbered rules are in `docs/memory/dont_do.md` and `docs/memory/gotchas.md`, the settled choices in `docs/DECISIONS.md`. Where this page and those disagree, they win.

Lines marked **(inferred)** are conclusions, not something the repo states. Owner: correct or delete them.

## Who it is for

One manager in one 8-team head-to-head points league on ESPN. In season it answers: **(inferred)**

1. Am I winning this week, and what would change that?
2. Which free agent helps, and whom do I drop for them?
3. Whose good or bad run is real?
4. Were the last moves right?

## Principles

1. **A move is judged by the chance to win,** not by expected points (`docs/memory/pwin_layer.md`). Run the optimizer before the move, or it cannot be graded.
2. **Missing is not zero.** A player with no projection says so. A quiet 0 looks like an injured player, and is the worst thing a page here can do.
3. **Points are never counted twice.** Finished games are in the live score, so they leave the projection.
4. **The week is the league's week.** The start cap, the date window and "today" follow ESPN's period and Eastern time, not the computer's calendar.
5. **A player is an id, not a name.** Two players can share a name. Ask which one, or say it is unknown.
6. **Rate times volume.** Rest-of-season points use the projected playing time, never a flat number of games.
7. **Context never moves a projection.** Stuff+, trends and archetypes sit beside the number (ADR 0008).
8. **No model change without proof.** It must beat the model that already has every feature (`/validate-feature`). Failed ideas are written down.
9. **A verdict changes on new data or a corrected mistake,** and says which (don't-do 12).
10. **Stale is labelled, and a failed page is held back.** The site keeps its last good copy of a page that did not build.
11. **It costs nothing extra to run.** Public data, the owner's own computer, free Actions and Pages. **(inferred)**

## The owner's calls

Bring these with a recommendation. Do not settle them in code.

- A feature in or out of rh3, rp3 or rprs2, and adding a season to their training.
- A standing roster rule, such as the floor of four relievers.
- What is published, and turning the scheduled jobs back on for a new season (`HANDOFF.md`).

## Out of scope

- Making a lineup, waiver or trade move on ESPN. **(inferred)**
- Reviving the dormant PLV and Process+ clone (ADR 0009).
- Other leagues, or serving other people. **(inferred)**
