"""verify.py: run the real product end to end on an invented Saturday. OFFLINE.

    python scripts/ci/verify.py

The nightly refresh's own commands, run as commands, in a throwaway copy of the
code with invented data (verify_world.py), then the site they publish:

  refresh_boxscores.py                       Friday's fantasy points
  live_monitor.py, build_matchup_dashboard.py   what the hourly cloud job runs
  injury_status.py, build_triangulate_universe.py, run_triangulate.py,
  build_triangulate_dashboard.py             the player cards
  build_xfp_board_dashboard.py, build_player_profiles_dashboard.py,
  build_index_dashboard.py                   the other pages
  stage_site.py, assemble_site.py            the package GitHub Pages serves
  verify_pages.mjs                           all six pages, opened and used

The constants below hold the answers, worked out by hand. Never paste in what a
page printed: the point is that two independent readings agree.

Exit 0 passed, 1 a check failed, 2 a tool is missing (the message has the
command). How to read a failure, and what this cannot see:
.claude/skills/verify/SKILL.md.
"""
from __future__ import annotations

import csv
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import verify_world as world

REPO = Path(__file__).resolve().parents[2]
DEPS = Path(os.environ.get("PLV_VERIFY_DEPS") or Path.home() / ".cache" / "plv-verify")
# The index page runs on the exact React and Babel versions it names.
NPM = "jsdom@31 react@18.3.1 react-dom@18.3.1 @babel/standalone@7.23.5"

OUT, RES = "data/outputs/", "data/research/"
CACHE, TRI = RES + "xfp_cache/", RES + "triangulate_universe/"
NIGHT = TRI + "triangulate_nightly_2026-08-08"

# ------------------------------------------------------------ what we invent
#: hitter: points a game, plate appearances a team game (per PA = per game / 3.5)
HITTERS = {700001: (2.0, 4.0), 700002: (2.4, 4.2), 700003: (3.0, 4.1), 700004: (2.8, 3.0),
           700011: (2.5, 4.2), 700012: (2.0, 3.8), 700021: (2.6, 4.0), 700023: (1.5, 3.0)}
#: starter: points a start, starts a team game
STARTERS = {700005: (12.5, .17), 700006: (10.0, .16), 700014: (14.0, .18), 700022: (11.0, .15)}
#: reliever: points left this season, role. 35.7 / 51 days / .35 = 2 an outing
RELIEVERS = {700007: (35.7, "closer"), 700015: (71.4, "setup"), 700024: (17.85, "middle")}
#: club: bat index, pitching index
STRENGTH = {"NYY": (1.10, .95), "BOS": (1.25, 1.10), "SEA": (.90, 1.0), "LAD": (1.05, .90)}

# --------------------------------------------------------------- the answers
# The rest of the week, from Saturday 5 PM. Saturday's Yankee game is final, so
# NYY and BOS have 1 game left, SEA and LAD 3 (Saturday night and two on Sunday).
#   hitter   per game * games * the other club's pitching index * form
#   starter  per start / the other club's bat index, held to 0.8 to 1.2 * form
#   reliever 2 an outing * games * the chance of pitching in one
# form = 1 + .15 * (Friday's points / expected - 1), the ratio held to .5 to 2
REST = {
    "Abe Carver": 2.035,       # 2.0 * 1 * 1.10 * .925        Friday -1 of 2.0, held to .5
    "Ned Foss": 6.480,         # 2.4 * 3 * .90
    "Cy Dunmore": 9.000,       # 3.0 * 3 * 1.00               on the bench, still counts
    "Gus Pell": 0.0,           # 60-day IL
    "Tug Barlow": 10.504,      # 12.5 * .8 * 1.0504           BOS bats 1.25; Friday 16.7
    "Ike Sorrel": 9.524,       # 10 / 1.05
    "Moe Tansy": 1.200,        # 2 * 1 * (1 + 8 * .55) / (1 + 8)
}                              # 38.743
THEIR_REST = 29.087            # Quill 2.5*.95*1.15 = 2.731, Vance 6, Whitby 14/.9, Crane 4*3*.4
TOTALS = ("138.7", "133.6")    # 100.0 and 104.5 already scored
# Spread: a start 25, a hitter game (.517 * 1.517531 * 4.0016)^2 = 9.857, an outing 6.25.
# 122.7 and 71.9, so 5.156 / sqrt(194.7) = .3695 deviations = 64.4%. The page draws
# 5,000 skewed weeks instead, so allow it 2 points.
WIN = 64.4
LIVE = {"Moe Tansy": "+10.3", "Abe Carver": "+9.0", "Ray Quill": "-2.0"}   # BOXES[9002]
# Rest of season on the board, to September 20: 43 days * 6.3 / 7 = 38.7 team games.
# Points = per PA * PA a team game * 38.7, or per start * starts a team game * 38.7.
# Pell is back on August 29: 22 days, 19.8 games.
BOARD = {"Abe Carver": 88, "Ned Foss": 111, "Cy Dunmore": 136, "Gus Pell": 48, "Bo Larkin": 115,
         "Jem Oakes": 50, "Tug Barlow": 82, "Ike Sorrel": 62, "Wes Tarn": 64}
FRIDAY = {"Tug Barlow": 16.7, "Moe Tansy": 5.3, "Abe Carver": -1.0, "Ray Quill": 6.0}


def missing_tools() -> str:
    for mod in ("pandas", "numpy", "pyarrow", "sklearn", "joblib", "requests", "duckdb",
                "espn_api", "pydantic_settings"):
        if importlib.util.find_spec(mod) is None:
            return (f"{mod} is missing from this Python. Install the repo's own list:\n"
                    f"  {sys.executable} -m pip install -e \".[dev]\"")
    if shutil.which("node") is None:
        return "node is missing. The page checks need Node 22 or newer."
    if not all((DEPS / "node_modules" / m).is_dir()
               for m in ("jsdom", "react", "react-dom", "@babel/standalone")):
        return f"The page tools are missing. They stay outside the repo:\n  npm install --prefix \"{DEPS}\" {NPM}"
    return ""


_passed = _failed = _known = 0


def check(name: str, ok: bool, got: object = "") -> None:
    global _passed, _failed
    _passed, _failed = _passed + bool(ok), _failed + (not ok)
    print(f"  {'ok  ' if ok else 'FAIL'}  {name}"
          + ("" if ok or got == "" else f"\n          got: {str(got)[:700]}"), flush=True)


# ------------------------------------------------------------- the data files
class Data:
    """Writes the files the models would have written, with the real columns."""

    def __init__(self, root: Path) -> None:
        self.root, self.who = root, {p[0]: p for p in world.PLAYERS}

    def name(self, pid: int, flip: bool = False) -> str:
        first, _, last = self.who[pid][1].partition(" ")
        return f"{last}, {first}" if flip else f"{first} {last}"

    def table(self, rel: str, rows: list[dict], columns: list[str] | None = None) -> None:
        if columns is None:                 # the committed file's own header
            with (REPO / rel).open(encoding="utf-8", newline="") as f:
                columns = next(csv.reader(f))
        with (self.root / rel).open("w", encoding="utf-8", newline="") as f:
            out = csv.DictWriter(f, columns)
            out.writeheader()
            out.writerows(rows)

    def write(self) -> None:
        for d in (OUT, CACHE, RES + "fg_asof", "data/models", "xfp-model/docs"):
            (self.root / d).mkdir(parents=True, exist_ok=True)
        self.projections()
        self.name_caches()
        self.ratings()
        self.index_only()
        for f in (self.root / "data").rglob("*"):       # as old as the frozen clock
            os.utime(f, (world.NOW.timestamp(),) * 2)

    def projections(self) -> None:
        def ranked(d):
            return {i: n for n, i in enumerate(sorted(d, key=lambda i: -d[i][0]), 1)}
        rank = ranked(HITTERS)
        self.table(OUT + "xfp_rh3_projections.csv", [dict(
            rank=rank[i], batter=i, player_name=self.name(i), team=self.who[i][3],
            primary_position=self.who[i][2], pa_to=400, pa_last21=80, prior_fp_per_pa=.5,
            xfp_rh3_per_pa=round(g / 3.5, 6), xfp_rh3_per_game=g, xfp_rh3_sigma=.05,
            batter_sigma_factor=1.0, xfp_rh3_p25=.4, xfp_rh3_p75=.8, expected_pa_remaining=150,
            expected_total_fp_remaining=round(g / 3.5 * 150, 1), replacement_xfp_per_pa=.5,
            replacement_delta=round(g / 3.5 - .5, 4), signal="hold")
            for i, (g, _v) in HITTERS.items()])
        self.table(OUT + "xfp_volume_projections.csv", [dict(
            mlbam_id=i, player_name=self.name(i), team=self.who[i][3], pa_to=400,
            proj_ros_pa_per_teamgame=v, pa_per_teamgame_to=3.5, team_games_to=115, pa_last21=80)
            for i, (_g, v) in HITTERS.items()])
        rank = ranked(STARTERS)
        self.table(OUT + "xfp_rp3_projections.csv", [dict(
            rank=rank[i], pitcher=i, player_name=self.name(i, True), gs_to=20, gs_last21=4,
            fp_per_start_to=g + 1, fp_per_start_last21=g, data_quality_tag="data_driven_high",
            is_on_il_at_split=0, xfp_rp3_per_start=g, xfp_rp3_sigma=5.0, xfp_rp3_p25=g - 3,
            xfp_rp3_p75=g + 3, xfp_rp3_per_start_sched=g, replacement_xfp_per_start=9,
            replacement_delta=g - 9, signal="hold") for i, (g, _v) in STARTERS.items()])
        # Starts left, for the front page: Barlow 8, Sorrel 7.5, Whitby 8.5, Tarn 7.
        self.table(OUT + "xfp_sp_volume_projections.csv", [dict(
            mlbam_id=i, player_name=self.name(i, True), team=self.who[i][3], gs_to=20,
            proj_ros_gs_per_teamgame=v, proj_ros_starts=round(v * 47, 1), team_games_to=115,
            team_games_remaining_implied=47) for i, (_g, v) in STARTERS.items()])
        self.table(OUT + "xfp_rprs2_projections.csv", [dict(
            rank=n, pitcher=i, name_api=self.name(i), data_quality_tag="ok", role_lag1=role,
            g_to=40, sv_to=20, hld_to=6, sv_2026=20, hld_2026=6,
            xfp_full_year=3 * x, xfp_p25=3 * x - 20, xfp_p75=3 * x + 20, xfp_ros=x,
            xfp_ros_p25=x - 5, xfp_ros_p75=x + 5, replacement_xfp=20,
            replacement_delta=x - 20, signal="hold")
            for n, (i, (x, role)) in enumerate(RELIEVERS.items(), 1)])
        self.table(CACHE + "team_strength_2026.csv", [dict(
            team=t, bat_index=b, bat_index_recent=b, pit_index=p, pit_index_recent=p)
            for t, (b, p) in STRENGTH.items()])

    def name_caches(self) -> None:
        self.table(CACHE + "hitters_multiyr_2015_2026.csv", [dict(
            batter=i, player_name=self.name(i), mlb_name=self.name(i), team=self.who[i][3],
            year=y, pa=400) for i in HITTERS for y in (2025, 2026)])
        # Tarn is a debutant, so he has no row from earlier seasons.
        self.table(CACHE + "sp_multiyr_2015_2025.csv", [dict(
            pitcher=i, player_name=self.name(i, True), year=2025, gs=28, tbf=700)
            for i in STARTERS if i != 700022])
        self.table(CACHE + "relievers_multiyr_2018_2026.csv", [dict(
            pitcher=i, name=self.name(i), team_abbr=self.who[i][3], year=y, season=y, g=60, gs=0)
            for i in RELIEVERS for y in (2025, 2026)])

    def ratings(self) -> None:
        """The 20 to 80 ratings behind the profile pages: 50 everywhere but OVERALL."""
        words = dict.fromkeys(("contact_subtype", "power_subtype", "discipline_subtype",
                               "stuff_subtype", "spray_archetype", "velo_tier"), "BALANCED")
        words |= dict.fromkeys(("CLOSER", "HIGH_LEVERAGE", "MULTI_INNING_BULK",
                                "OBVIOUS_PLATOON_GUY", "FIREMAN"), False)
        words |= dict(data_tier="FULL", lineup_role_tier="MIDDLE", traj_flag="STABLE",
                      babip_luck_flag="NORMAL", archetype="AVERAGE", sb_tier="LOW_SB",
                      cell="AVG/AVG/AVG", age_tier="PEAK", boundary_tier="SOLID",
                      pitch_archetype="FB_SL", primary_group="FB", secondary_group="SL",
                      leverage_tier="MIDDLE", role="middle", age=28)
        for role, key, club, ids in (("hitter", "batter", "team", HITTERS),
                                     ("sp", "pitcher", None, STARTERS),
                                     ("rp", "pitcher", "team_abbr", RELIEVERS)):
            for kind in ("archetype_definitions", "boundary_validation"):
                shutil.copy(REPO / RES / f"{role}_{kind}.json", self.root / RES)
            rel = RES + f"{role}_ratings_master.csv"
            with (REPO / rel).open(encoding="utf-8", newline="") as f:
                columns = next(csv.reader(f))
            people = [(y, n, i, self.name(i, role == "sp"), self.who[i][3], 70 - 5 * n)
                      for y in (2025, 2026) for n, i in enumerate(ids)]
            if role == "hitter":
                # The build refuses to publish a data file under 1 MB, so old
                # seasons hold a crowd. No page shows them until a year is picked.
                people += [(2018 + n % 8, n, 800000 + n, f"Filler {n:03d}", "NYY", 50)
                           for n in range(800)]
            self.table(rel, [
                {c: words.get(c, 50) for c in columns}
                | {"year": y, "rank_in_year": n + 1, key: i, "player_name": name, "OVERALL": o}
                | ({club: team} if club else {}) for y, n, i, name, team, o in people], columns)

        # The Stuff+ model is refitted from the committed 2021 to 2025 files. Its
        # one 2026 arm is on no roster, so every board number comes from rp3.
        for old in (REPO / RES / "fg_asof").glob("fg_pit_202[1-5]_*.csv"):
            if re.search(r"_(pre|ros)(_05-16)?\.csv$", old.name):
                shutil.copy(old, self.root / RES / "fg_asof")
        self.table(RES + "fg_asof/fg_pit_2026_current.csv", [dict(
            mlb_id=700099, player_name_fg="Filler Arm", team="NYY", season=2026, ip=120.0, g=20,
            gs=20, so=100, h=100, er=50, bb=40, hbp=2, k_pct=.22, bb_pct=.08, swstr_pct=.1,
            siera=4, stuff_plus=100, location_plus=100, pitching_plus=100, pb_stuff=50,
            pb_command=50)])

    def index_only(self) -> None:
        """The model facts the front page lists, its hitter table and its reliever table."""
        import joblib
        import numpy as np
        from sklearn.linear_model import RidgeCV
        from sklearn.pipeline import Pipeline

        pipe = Pipeline([("r", RidgeCV(alphas=[1.0]))]).fit(
            np.array([[0.0, 1.0], [1.0, 0.0], [2.0, 1.0]]), np.array([1.0, 2.0, 3.0]))
        both = dict(features=["k_pct", "bb_pct"], cross_year_r=.5, formula="invented",
                    trained_date="2026-03-01")
        joblib.dump(dict(both, pipeline=pipe, k_bias_hi=0, score_current=.5, n_train=3,
                         score_tolerance_T1=.4), self.root / "data/models/xfp_v11_pipeline.pkl")
        joblib.dump(dict(both, pipeline_full=pipe, power_bias_hi=0, team_context_bias=0,
                         score_T1=.4, n_train_full=3, training_years="2020-2025",
                         pa_per_game=3.5), self.root / "data/models/xfp_h2_pipeline.pkl")
        self.table(OUT + "xfp_h2_projections.csv", [dict(
            rank=1, batter=i, player_name=self.name(i), primary_position=self.who[i][2],
            fantasy_positions_display=self.who[i][2], team_2026=self.who[i][3],
            xfp_h2_per_pa=round(g / 3.5, 4), core_xfp_per_pa=.3, xfp_h2_full_fp=g, pa_2026=400,
            fp_per_pa_actual_2026=.6, fp_total_actual_2026=240, r_2026=50, rbi_2026=50,
            hr_2026=15, cohort="A", weight_2026=.5, has_bat_tracking=True)
            for i, (g, _v) in HITTERS.items()])
        rates = ("swstr_pct_to", "c_plus_swstr_to", "bb_pct_to", "avg_velo_to", "gb_pct_to",
                 "barrel_pct_to", "hard_hit_pct_to", "xwoba_on_contact_to")
        row = dict.fromkeys(rates, .3) | dict(year=2026, split_day=135, cutoff_date="2026-08-07",
                                              g_to=40, sv_to=20, hld_to=5)
        self.table(CACHE + "rolling_relievers_2018_2026.csv", [
            row | dict(pitcher=i, fp_with_role_to=x * 3, role_lag1=role)
            for i, (x, role) in RELIEVERS.items()],
            [*row, "pitcher", "fp_with_role_to", "role_lag1"])
        (self.root / CACHE / "pitcher_counting_stats_2026.json").write_text(json.dumps(
            [{"pitcher": i, "name": self.name(i)} for i in RELIEVERS]), "utf-8")


# ------------------------------------------------------------ running commands
class Commands:
    def __init__(self, work: Path) -> None:
        self.root, self.net_log = work / "repo", work / "network.log"
        skip = shutil.ignore_patterns("__pycache__", "_attic", "_oneoff", "archive", "templates",
                                      "reports", "pages", "*.csv", "*.md")
        for d in ("src", "app", "scripts"):
            shutil.copytree(REPO / d, self.root / d, ignore=skip)
        guard = work / "guard"
        guard.mkdir()
        shutil.copy(REPO / "scripts/ci/verify_world.py", guard)
        (guard / "sitecustomize.py").write_text(
            "import os, traceback\ntry:\n    import verify_world\n    verify_world.install()\n"
            "except BaseException:\n    traceback.print_exc()\n    os._exit(3)\n", "utf-8")
        # Nothing of the owner's reaches a command: no ESPN login, no overrides.
        # A command whose guard fails to load stops at once, with exit 3.
        self.env = {k: v for k, v in os.environ.items()
                    if not k.startswith(("ESPN_", "PLV_", "GOLDEN_"))}
        self.env.update(
            PYTHONPATH=os.pathsep.join(map(str, (guard, self.root / "src", self.root))),
            PYTHONUTF8="1", VERIFY_NET_LOG=str(self.net_log), VERIFY_LIVE_SITE=str(work / "live"),
            ESPN_LEAGUE_ID="1", ESPN_SWID="invented", ESPN_S2="invented", ESPN_YEAR="2026")

    def run(self, script: str, *args: object, want: int = 0) -> str:
        p = subprocess.run([sys.executable, "-X", "utf8", str(self.root / script),
                            *map(str, args)], cwd=self.root, env=self.env, capture_output=True,
                           text=True, encoding="utf-8", timeout=180)
        log = p.stdout + p.stderr
        if p.returncode != want:
            check(f"{script} exits {want}", False, f"exit {p.returncode}: {log[-600:]}")
        return log


# ------------------------------------------------------------------ the checks
def story(work: Path) -> None:
    import pandas as pd

    cmd = Commands(work)
    root = cmd.root
    Data(root).write()

    print("\nFriday's box scores")
    cmd.run("scripts/xfp/refresh_boxscores.py")
    got = {}
    for name, column in (("pitchers", "fp_rp"), ("hitters", "fp_h")):
        df = pd.read_parquet(root / CACHE / f"boxscore_{name}.parquet")
        got |= dict(zip(df["player_name"], df[column]))
    check("Friday's points match the hand sums", got == FRIDAY, got)

    print("\nSaturday's build")
    cmd.run("scripts/xfp/lib/injury_status.py")

    def league_pages():
        logs = [cmd.run("scripts/xfp/live_monitor.py", "--dashboard"),
                cmd.run("scripts/xfp/build_matchup_dashboard.py")]
        with ThreadPoolExecutor(2) as pool:         # both only read the matchup's payload
            list(pool.map(cmd.run, ("scripts/xfp/build_xfp_board_dashboard.py",
                                    "scripts/xfp/build_index_dashboard.py")))
        return logs

    def cards():
        cmd.run("scripts/xfp/build_triangulate_universe.py")
        cmd.run("scripts/xfp/run_triangulate.py", "--names-file", TRI + "master_universe.csv",
                "--snapshot", "nightly_2026-08-08", "--run-id", "verify", "--csv-out",
                NIGHT + ".csv", "--json-out", NIGHT + ".json", "--cards-out", NIGHT + "_cards.json")
        cmd.run("scripts/xfp/build_triangulate_dashboard.py")

    with ThreadPoolExecutor(3) as pool:
        jobs = [pool.submit(league_pages), pool.submit(cards),
                pool.submit(cmd.run, "scripts/xfp/build_player_profiles_dashboard.py")]
        _live, matchup = jobs[0].result()
        for job in jobs[1:]:
            job.result()
    totals = re.findall(r"= ([\d.]+) \(σ²=(\d+)\)", matchup)
    check("the week adds up to 138.7 and 133.6, with the hand-worked spread",
          totals == [("138.7", "123"), ("133.6", "72")], totals or matchup[-600:])
    win = re.search(r"Win probability \(bootstrap\): ([\d.]+)%", matchup)
    check(f"the chance to win is within 2 points of {WIN}%",
          bool(win) and abs(float(win[1]) - WIN) <= 2, win and win[0])
    check("two announced starts are still to come",
          "SP starts: 2 confirmed = 2/10 cap" in matchup, matchup[-600:])

    print("\nThe site")
    docs = root / "xfp-model" / "docs"
    shutil.copy(root / OUT / "live_dashboard.html", docs)
    pages = ("index.html", "matchup.html", "live_dashboard.html", "triangulate.html",
             "xfp_board.html", "player_profiles.html", "player_profiles_data.js")
    cmd.run("scripts/ci/stage_site.py", "--src", docs, "--out", work / "staged",
            *(f"docs/{p}" for p in pages))
    cmd.run("scripts/ci/assemble_site.py", "--staged", work / "staged", "--out", work / "live")
    names = sorted(p.name for p in (work / "live").iterdir())
    check("the nightly site is the seven files, its manifest and nothing else",
          names == sorted((*pages, "site_manifest.json", ".nojekyll")), names)
    # The hourly job builds two pages. The other five come from the live site.
    hourly = work / "hourly"
    hourly.mkdir()
    for p in ("matchup.html", "live_dashboard.html"):
        (hourly / p).write_text("newer", "utf-8")
    cmd.run("scripts/ci/assemble_site.py", "--staged", hourly, "--out", work / "site2")
    same = [p for p in pages if (work / "site2" / p).is_file()
            and (work / "site2" / p).read_bytes() == (work / "live" / p).read_bytes()]
    check("an hourly deploy keeps the five pages it did not build",
          same == [p for p in pages if p not in ("matchup.html", "live_dashboard.html")], same)
    (work / "live" / "triangulate.html").rename(work / "aside")
    log = cmd.run("scripts/ci/assemble_site.py", "--staged", hourly, "--out", work / "site3",
                  want=1)
    (work / "aside").rename(work / "live" / "triangulate.html")
    check("a deploy that would drop a page is refused", "refusing to deploy" in log, log[-400:])

    print("\nThe pages, opened and used")
    answers = work / "answers.json"
    answers.write_text(json.dumps(dict(rest=REST, their_rest=THEIR_REST, totals=TOTALS,
                                       live=LIVE, board=BOARD, now=world.NOW.isoformat())), "utf-8")
    def use(*names):
        return subprocess.run(["node", str(Path(__file__).with_name("verify_pages.mjs")),
                               str(work / "live"), str(DEPS), str(answers), *names],
                              capture_output=True, text=True, encoding="utf-8", timeout=180)

    global _passed, _failed, _known
    with ThreadPoolExecutor(2) as pool:             # the front page is half the work
        runs = [pool.submit(use, *(p for p in pages[1:] if p.endswith(".html"))),
                pool.submit(use, "index.html")]
    for run in (r.result() for r in runs):
        lines = run.stdout.splitlines()
        print("\n".join(x for x in lines if x != "pages done"))
        _passed += sum(x.startswith("  ok ") for x in lines)
        _failed += sum(x.startswith("  FAIL") for x in lines)
        _known += sum(x.startswith("  known") for x in lines)
        if run.returncode or lines[-1:] != ["pages done"]:
            check("the page run gets to the end", False, run.stderr[-600:])
    check("no command tried an address outside the list", not cmd.net_log.exists(),
          cmd.net_log.read_text("utf-8") if cmd.net_log.exists() else "")


def main() -> int:
    problem = missing_tools()
    if problem:
        print(problem, file=sys.stderr)
        return 2
    started = time.time()
    work = Path(tempfile.mkdtemp(prefix="plv-verify-"))
    try:
        story(work)
    except Exception as exc:                                    # noqa: BLE001
        check("the run gets to the end", False, f"{type(exc).__name__}: {exc}")
    finally:
        if os.environ.get("PLV_VERIFY_KEEP"):
            print(f"\n  kept: {work}")
        else:
            shutil.rmtree(work, ignore_errors=True)
    print(f"\n  {_passed} passed, {_failed} failed, {_known} known faults, {time.time() - started:.0f} s")
    print("VERIFY FAILED" if _failed else "VERIFY PASSED")
    return 1 if _failed else 0


if __name__ == "__main__":
    sys.exit(main())
