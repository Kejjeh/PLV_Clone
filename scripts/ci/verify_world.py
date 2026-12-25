"""verify_world.py: the invented league and ballgames that verify.py runs on.

Imported twice. verify.py writes the data files from it. Every command verify.py
starts loads it too (through a sitecustomize.py) and calls install(), which

  * freezes the clock at NOW,
  * hands out the invented ESPN league in place of espn_api's League,
  * answers the MLB and ESPN addresses below from invented data. Any other
    address is refused and written to VERIFY_NET_LOG, which fails the run.

Every player here is made up. If you add one, make sure he is made up too.
"""
from __future__ import annotations

import json
import os
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

#: Saturday, 5 PM Eastern. One game is final, the late one has not started.
NOW = datetime(2026, 8, 8, 21, 0, tzinfo=timezone.utc)
PERIOD = 18
#: The published site. assemble_site.py copies the pages a job did not build from it.
SITE = "https://kejjeh.github.io/PLV_Clone/"

#: Text other people control must reach the pages as text (docs/SECURITY.md).
HOSTILE = "</script><i class=\"planted\">x</i>"
MINE, OPPONENT = "New York Ligers", "Harbor Owls" + HOSTILE

CLUBS = {"NYY": 147, "BOS": 111, "SEA": 136, "LAD": 119}
#: game id, Eastern date, first pitch in UTC, away, home, state, away and home probable
GAMES = [
    (9001, "2026-08-07", "2026-08-07T23:05:00Z", "BOS", "NYY", "Final", None, None),
    (9002, "2026-08-08", "2026-08-08T17:05:00Z", "BOS", "NYY", "Final", None, None),
    (9003, "2026-08-08", "2026-08-09T01:40:00Z", "LAD", "SEA", "Scheduled", None, None),
    (9004, "2026-08-09", "2026-08-09T17:35:00Z", "BOS", "NYY", "Scheduled", None, 700005),
    (9005, "2026-08-09", "2026-08-09T20:10:00Z", "LAD", "SEA", "Scheduled", 700014, 700006),
    (9006, "2026-08-09", "2026-08-10T00:10:00Z", "LAD", "SEA", "Scheduled", None, None),
    (9007, "2026-08-10", "2026-08-11T01:40:00Z", "LAD", "SEA", "Scheduled", None, None),
]

# mlb id, name, position, club, where: my team with a slot, the other team, or a free agent
PLAYERS = [
    (700001, "Abe Carver", "C", "NYY", "mine", "C"),
    (700002, "Ned Foss", "SS", "SEA", "mine", "SS"),
    (700003, "Cy Dunmore", "OF", "LAD", "mine", "BE"),
    (700004, "Gus Pell", "OF", "BOS", "mine", "IL"),
    (700005, "Tug Barlow", "SP", "NYY", "mine", "P"),
    (700006, "Ike Sorrel", "SP", "SEA", "mine", "P"),
    (700007, "Moe Tansy", "RP", "NYY", "mine", "P"),
    (700011, "Ray Quill", "1B", "BOS", "theirs", "1B"),
    (700012, "Lou Vance", "OF", "LAD", "theirs", "OF"),
    (700014, "Hal Whitby", "SP", "LAD", "theirs", "P"),
    (700015, "Sid Crane", "RP", "SEA", "theirs", "P"),
    (700021, "Bo Larkin" + HOSTILE, "OF", "SEA", "fa", ""),
    (700022, "Wes Tarn", "SP", "BOS", "fa", ""),
    (700023, "Jem Oakes", "C", "LAD", "fa", ""),
    (700024, "Pip Rudd", "RP", "BOS", "fa", ""),
]
ESPN_ID = {mlb: 40000 + mlb % 1000 for mlb, *_ in PLAYERS}
STARTERS_ONLY = {"SP": 18, "RP": 0}            # games started this season

# Box scores. Points by hand, at R + TB + RBI + BB + HBP + SB - K for hitters
# and K + 3.3*IP - H - 2*ER - BB - HBP + 5*SV + 3*HLD for pitchers.
BOXES = {
    9001: {                                                       # Friday
        700001: ("batting", dict(plateAppearances=4, atBats=4, hits=1, totalBases=1, strikeOuts=2)),  # -1
        700005: ("pitching", dict(inningsPitched="5.2", hits=4, earnedRuns=2, baseOnBalls=1,
                                  strikeOuts=7, gamesStarted=1, battersFaced=22)),      # 16.7
        700007: ("pitching", dict(inningsPitched="1.0", hits=1, baseOnBalls=1, strikeOuts=1,
                                  holds=1, battersFaced=5)),                            # 5.3
        700011: ("batting", dict(plateAppearances=5, atBats=4, hits=2, doubles=1, totalBases=3,
                                 runs=1, rbi=1, baseOnBalls=1)),                        # 6
    },
    9002: {                                                       # Saturday, final
        700001: ("batting", dict(plateAppearances=5, atBats=4, hits=2, homeRuns=1, totalBases=5,
                                 runs=1, rbi=2, baseOnBalls=1, stolenBases=1, strikeOuts=1)),  # 9
        700007: ("pitching", dict(inningsPitched="1.0", strikeOuts=2, saves=1,
                                  battersFaced=3)),                                     # 10.3
        700011: ("batting", dict(plateAppearances=4, atBats=4, hits=0, totalBases=0,
                                 strikeOuts=2)),                                        # -2
    },
}
SCORE = {MINE: 100.0, OPPONENT: 104.5}
BANKED = {1: 7, 2: 6}                          # starts already used, of 10


def rows(where: str):
    return [p for p in PLAYERS if p[4] == where]


# ------------------------------------------------------------ the ESPN league
class Player:
    def __init__(self, mlb, name, pos, club, where, slot):
        self.name, self.position, self.proTeam = name, pos, club
        self.playerId = ESPN_ID[mlb]
        self.lineupSlot = self.slot_position = slot
        self.lineup_slot = slot
        self.eligibleSlots = {"SP": ["SP", "P", "BE", "IL"], "RP": ["RP", "P", "BE", "IL"],
                              "OF": ["OF", "UTIL", "BE", "IL"]}.get(pos, [pos, "UTIL", "BE", "IL"])
        self.injured = slot == "IL"
        self.injuryStatus = "SIXTY_DAY_DL" if self.injured else "ACTIVE"
        self.percent_owned = 95.0 if where != "fa" else 20.0
        self.percent_started = self.percent_owned
        self.points = self.projected_points = self.total_points = 0.0
        self.projected_total_points = 0.0
        self.stats, self.points_breakdown = {}, {}
        self.acquisitionType = "DRAFT"
        self.returnDate = None


class Team:
    def __init__(self, team_id, name, where, wins, losses):
        self.team_id, self.team_name, self.team_abbrev = team_id, name, name[:3].upper()
        self.owner, self.owners = "", []
        self.wins, self.losses, self.ties, self.standing = wins, losses, 0, team_id
        self.points_for, self.points_against = 5000.0 + wins, 5000.0
        self.roster = [Player(*p) for p in rows(where)]
        self.schedule, self.scores, self.outcomes = [], [], []


class BoxScore:
    def __init__(self, home, away):
        self.home_team, self.away_team = home, away
        self.home_lineup, self.away_lineup = home.roster, away.roster
        self.home_score, self.away_score = SCORE[home.team_name], SCORE[away.team_name]


class Activity:
    """My team picked up its reliever on Thursday."""
    def __init__(self, team):
        self.date = int((NOW - timedelta(days=2)).timestamp() * 1000)
        self.actions = [(team, "FA ADDED", "Moe Tansy")]


class _Settings:
    matchup_periods = {str(n): [n] for n in range(1, 27)}
    reg_season_count, playoff_team_count, name = 22, 4, "Invented"


class _Request:
    def get_pro_schedule(self):
        clubs = []
        for club, cid in CLUBS.items():
            by_day = {}
            for n, (gid, day, utc, away, home, *_rest) in enumerate(GAMES):
                if club in (away, home):
                    ms = int(datetime.fromisoformat(utc.replace("Z", "+00:00")).timestamp() * 1000)
                    by_day.setdefault(str(n), []).append(
                        {"id": gid, "date": ms, "homeProTeamId": CLUBS[home],
                         "awayProTeamId": CLUBS[away]})
            clubs.append({"id": cid, "abbrev": club, "proGamesByScoringPeriod": by_day})
        return {"settings": {"proTeams": clubs}}

    def league_get(self, params=None, headers=None, **_kw):
        views = (params or {}).get("view", [])
        if "mSettings" in views:
            return {"settings": {"rosterSettings": {}}}

        def side(tid):
            return {"teamId": tid, "cumulativeScore": {
                "statBySlot": {"22": {"statId": 33, "value": BANKED[tid]}}}}
        return {"schedule": [{"matchupPeriodId": PERIOD, "home": side(1), "away": side(2)}]}


class League:
    def __init__(self, *_a, **_kw):
        self.year, self.currentMatchupPeriod, self.scoringPeriodId = 2026, PERIOD, 136
        self.current_week = PERIOD
        self.settings, self.espn_request = _Settings(), _Request()
        self.teams = [Team(1, MINE, "mine", 12, 5), Team(2, OPPONENT, "theirs", 9, 8)]

    def box_scores(self, matchup_period=None, scoring_period=None, matchup_total=True):
        return [BoxScore(self.teams[0], self.teams[1])]

    def free_agents(self, week=None, size=50, position=None, position_id=None):
        return [Player(*p) for p in rows("fa") if position in (None, p[2])]

    def recent_activity(self, size=25, msg_type=None, offset=0):
        return [] if offset else [Activity(self.teams[0])]

    def standings(self):
        return list(self.teams)


# ----------------------------------------------------------- the web addresses
def _game(row):
    gid, day, utc, away, home, state, away_sp, home_sp = row
    names = {p[0]: p[1] for p in PLAYERS}

    def side(club, sp):
        out = {"team": {"id": CLUBS[club], "abbreviation": club, "name": club}}
        if sp:
            out["probablePitcher"] = {"id": sp, "fullName": names[sp]}
        return out
    return {"gamePk": gid, "gameDate": utc, "officialDate": day, "gameType": "R",
            "status": {"abstractGameState": "Final" if state == "Final" else "Preview",
                       "detailedState": state},
            "venue": {"id": 1, "name": home + " Park"}, "linescore": {},
            "teams": {"away": side(away, away_sp), "home": side(home, home_sp)}}


def _box(gid):
    row = next(g for g in GAMES if g[0] == gid)
    who = {p[0]: p for p in PLAYERS}

    def side(club):
        mine = {pid: line for pid, line in BOXES.get(gid, {}).items() if who[pid][3] == club}
        return {"team": {"id": CLUBS[club], "name": club},
                "pitchers": [p for p, (kind, _s) in mine.items() if kind == "pitching"],
                "batters": [p for p, (kind, _s) in mine.items() if kind == "batting"],
                "players": {f"ID{p}": {"person": {"id": p, "fullName": who[p][1]},
                                       "stats": {kind: stats}} for p, (kind, stats) in mine.items()}}
    return {"teams": {"away": side(row[3]), "home": side(row[4])}}


def _stats(pid, query):
    pos = next((p[2] for p in PLAYERS if p[0] == pid), "")
    if query.get("group") != ["pitching"] or pos not in ("SP", "RP"):
        return {"stats": [{"splits": []}]}
    started = pos == "SP"
    if query.get("stats") == ["gameLog"]:
        days = [date(2026, 8, 4) - timedelta(days=5 * n) for n in range(4)][::-1]
        return {"stats": [{"splits": [
            {"date": d.isoformat(), "stat": {"gamesStarted": int(started), "gamesPlayed": 1,
                                             "inningsPitched": "6.0" if started else "1.0",
                                             "hits": 5, "earnedRuns": 2, "baseOnBalls": 1,
                                             "strikeOuts": 6, "numberOfPitches": 90}}
            for d in days]}]}
    return {"stats": [{"splits": [{"stat": {"gamesStarted": 20 if started else 0,
                                            "gamesPlayed": 20 if started else 40}}]}]}


def answer(url: str):
    """The reply to one address, or None when it is not on the list."""
    u = urlsplit(url)
    q, parts = parse_qs(u.query), u.path.strip("/").split("/")
    if u.netloc == "site.web.api.espn.com" and "athletes" in parts:
        hurt = parts[-1] == str(ESPN_ID[700004])
        return {"athlete": {"injuries": [{"details": {
            "type": "Hamstring", "returnDate": "2026-08-29T07:00Z"}}] if hurt else []}}
    if u.netloc != "statsapi.mlb.com" or parts[:2] != ["api", "v1"]:
        return None
    match parts[2:]:
        case ["schedule"]:
            first = (q.get("startDate") or q.get("date"))[0]
            last = (q.get("endDate") or q.get("date"))[0]
            days = {}
            for g in GAMES:
                if first <= g[1] <= last:
                    days.setdefault(g[1], []).append(_game(g))
            return {"dates": [{"date": d, "games": gs} for d, gs in sorted(days.items())]}
        case ["game", gid, "boxscore"]:
            return _box(int(gid))
        case ["people", "search"]:
            return {"people": [
                {"id": i, "fullName": n, "primaryPosition": {
                    "abbreviation": "P" if pos in ("SP", "RP") else pos}}
                for i, n, pos, *_ in PLAYERS if n == q.get("names", [""])[0]]}
        case ["people", pid, "stats"]:
            return _stats(int(pid), q)
        case ["people", pid]:
            club = next((p[3] for p in PLAYERS if p[0] == int(pid)), None)
            return {"people": [{"id": int(pid), "currentTeam": {"id": CLUBS.get(club)}}]}
        case ["teams"]:
            return {"teams": [{"id": i, "abbreviation": c, "name": c} for c, i in CLUBS.items()]}
        case ["teams", _tid, "leaders"]:
            return {"teamLeaders": []}
    return None


# --------------------------------------------------- inside each child process
def install() -> None:
    import socket
    import time

    log = os.environ["VERIFY_NET_LOG"]

    def refused(where):
        with open(log, "a", encoding="utf-8") as f:
            f.write(f"{where}\n")
        raise OSError(f"verify.py: no network here ({where})")

    # Third-party packages load first and keep the real clock; the repo's own
    # modules load afterwards and see the frozen one.
    import espn_api.baseball
    import numpy                                                    # noqa: F401
    import pandas as pd
    import pyarrow.parquet                                          # noqa: F401
    import requests
    import urllib.error
    import urllib.request
    import datetime as dt

    espn_api.baseball.League = League
    socket.socket.connect = lambda self, where, *a, **k: refused(where)
    socket.getaddrinfo = lambda host, *a, **k: refused(host)

    def fetch(self, method, url, params=None, **_kw):
        full = requests.Request(method, url, params=params).prepare().url
        body = answer(full) if method.upper() == "GET" else None
        if body is None:
            refused(full)
        r = requests.Response()
        r.status_code, r.url, r._content = 200, full, json.dumps(body).encode()
        return r

    class Reply:
        status = 200

        def __init__(self, body):
            self.body = body if isinstance(body, bytes) else json.dumps(body).encode()

        def read(self):
            return self.body

        def __enter__(self):
            return self

        def __exit__(self, *_a):
            return False

    def urlopen(req, *_a, **_kw):
        url = req if isinstance(req, str) else req.full_url
        if url.startswith(SITE) and os.environ.get("VERIFY_LIVE_SITE"):
            page = Path(os.environ["VERIFY_LIVE_SITE"]) / url[len(SITE):]
            if page.is_file():
                return Reply(page.read_bytes())
            raise urllib.error.HTTPError(url, 404, "Not Found", None, None)
        body = answer(url)
        return Reply(body) if body is not None else refused(url)

    requests.Session.request = fetch
    urllib.request.urlopen = urlopen

    real_date, real_datetime = dt.date, dt.datetime
    stamp = NOW.timestamp()

    class AnyDate(type):
        def __instancecheck__(cls, x):
            return isinstance(x, real_date)

    class AnyDatetime(type):
        def __instancecheck__(cls, x):
            return isinstance(x, real_datetime)

    class Date(real_date, metaclass=AnyDate):
        @classmethod
        def today(cls):                    # the runners' clocks are UTC
            return real_datetime.fromtimestamp(stamp, timezone.utc).date()

    class Datetime(real_datetime, metaclass=AnyDatetime):
        @classmethod
        def now(cls, tz=None):
            return real_datetime.fromtimestamp(stamp, tz or timezone.utc).replace(
                **({} if tz else {"tzinfo": None}))

        @classmethod
        def utcnow(cls):
            return cls.now()

        today = now

    dt.date, dt.datetime = Date, Datetime
    time.time = lambda: stamp
    pd.Timestamp.today = pd.Timestamp.now = staticmethod(
        lambda tz=None: pd.Timestamp(Datetime.now(tz)))
