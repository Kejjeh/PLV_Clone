# Design principles

How the six pages should look and behave. The shared parts are in `scripts/xfp/lib/`: `dashboard_chrome.py` (menu, colours, light and dark, column buttons) and `decision_console.py` (the swap console three pages share).

Lines marked **(inferred)** are conclusions, not something the repo states. Owner: correct or delete them.

## The pages

| Page | Its one question |
|---|---|
| Matchup | Am I winning this week, and what can I still do? |
| Live | What are my players doing right now? |
| xFP board | Who is worth most from here to the end of the season? |
| Triangulate | Do the lenses agree on this player? |
| Profiles | What skill lies under the results? |
| XFP (front page) | Where does everyone rank? |

## Principles

1. **One owner for each shared part.** The menu, theme and console come from one module. A copy drifts, and one page once lost its menu styling that way.
2. **The same number everywhere.** Two pages that disagree about one player are a bug, even if each has a reason.
3. **Mark the owner's players, and always show them,** even below a table's cut-off.
4. **Say why a number is soft.** LOW-CONF, est, no proj, unavailable: a word beside the number, with the reason.
5. **Every page says when it was built** and how far its data goes.
6. **A section that fails says so in place.** Trend watch and the decision console say "unavailable this build", and the page still publishes. A matchup section that shows an error stops the build.
7. **A label names the unit.** Points a game, a start, an outing and a season are four different things.
8. **A link lands on the player it names.** If that player has no card, say so. **(inferred)**
9. **Best first.** Every table opens sorted by the number people decide on. **(inferred)**

## Always

- Light and dark both work, and the choice carries across pages (one storage key).
- Pages are plain files. The profile page has one data file beside it. No build step and no server.
- Text from outside goes through `h()` in Python and `escapeHtml()` in scripts. Data blocks go through `script_json()`.
- On a phone the menu wraps and tables scroll inside their own box. **(inferred)**
- Outside addresses are limited to fonts, React, Babel and Plotly at fixed versions.
