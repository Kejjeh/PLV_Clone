"""Offline tests for the pure logic in weekly_cap_check — the start projection
(esp. break/off-day sliding, which was a real bug) and the value blend."""
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts" / "xfp"))

import weekly_cap_check as w  # noqa: E402


def test_ip_float():
    assert w._ip_float("5.2") == 5 + 2 / 3
    assert w._ip_float("6.0") == 6.0
    assert w._ip_float(None) == 0.0


def test_proj_val_blend():
    # median-of-two = average; blends season proj with recent form
    assert w._proj_val(11.45, 2.88) == 7.16      # cold arm dragged down
    assert w._proj_val(10.26, 14.2) == 12.23     # opener-stale rp3 lifted by form
    assert w._proj_val(12.0, None) == 12.0       # only rp3
    assert w._proj_val(None, 9.0) == 9.0         # only form
    assert w._proj_val(None, None) == 0.0


def test_project_confirmed_wins():
    conf = {1: [date(2026, 7, 12), date(2026, 7, 18)]}
    out = w._project_starts(1, date(2026, 7, 7), 5, conf, set(),
                            date(2026, 7, 12), date(2026, 7, 19))
    assert out == [date(2026, 7, 12), date(2026, 7, 18)]


def test_project_cadence_slides_off_break():
    # last start 7/9, cadence 6 -> lands 7/15 (ASG break, no games) -> must slide
    # to the next game day (7/16), NOT skip the start entirely.
    game_days = {date(2026, 7, 16), date(2026, 7, 17), date(2026, 7, 18), date(2026, 7, 19)}
    out = w._project_starts(1, date(2026, 7, 9), 6, {}, game_days,
                            date(2026, 7, 16), date(2026, 7, 19))
    assert out == [date(2026, 7, 16)]            # slid off the break, not dropped


def test_project_counts_two_starts_in_window():
    game_days = {date(2026, 7, d) for d in range(16, 27)}
    out = w._project_starts(1, date(2026, 7, 15), 5, {}, game_days,
                            date(2026, 7, 16), date(2026, 7, 26))
    assert out == [date(2026, 7, 20), date(2026, 7, 25)]


def test_project_no_last_start():
    assert w._project_starts(1, None, 5, {}, set(),
                             date(2026, 7, 16), date(2026, 7, 19)) == []


# ── O1 (audit 2026-09-19): a posted probable must not hide the next turn ─────

def _days(lo, hi):
    return {date(2026, 7, d) for d in range(lo, hi + 1)}


def test_confirmed_monday_keeps_the_projected_saturday_turn():
    conf = {1: [date(2026, 7, 20)]}
    out = w._project_starts(1, date(2026, 7, 15), 5, conf, _days(20, 26),
                            date(2026, 7, 20), date(2026, 7, 26))
    assert out == [date(2026, 7, 20), date(2026, 7, 25)]


def test_projection_rolls_from_the_confirmed_date_not_the_last_start():
    # Pushed back two days: the next turn is measured from the confirmed 7/22,
    # which leaves no second turn in the week.
    conf = {1: [date(2026, 7, 22)]}
    out = w._project_starts(1, date(2026, 7, 15), 5, conf, _days(20, 26),
                            date(2026, 7, 20), date(2026, 7, 26))
    assert out == [date(2026, 7, 22)]


def test_unannounced_turn_before_a_confirmed_one_needs_a_full_cadence():
    win = (date(2026, 7, 20), date(2026, 7, 26))
    # 7/20 slot, confirmed 7/25: a full turn apart, both count.
    assert w._project_starts(1, date(2026, 7, 15), 5, {1: [date(2026, 7, 25)]},
                             _days(20, 26), *win) == [date(2026, 7, 20), date(2026, 7, 25)]
    # 7/20 slot, confirmed 7/23: the same turn pushed back, counted once.
    assert w._project_starts(1, date(2026, 7, 15), 5, {1: [date(2026, 7, 23)]},
                             _days(20, 26), *win) == [date(2026, 7, 23)]


def test_confirmed_start_with_no_game_log_still_projects_the_next_turn():
    out = w._project_starts(1, None, 5, {1: [date(2026, 7, 20)]}, _days(20, 26),
                            date(2026, 7, 20), date(2026, 7, 26))
    assert out == [date(2026, 7, 20), date(2026, 7, 25)]


def _game(home, away, home_pp=None, away_pp=None):
    def side(tid, pp):
        out = {"team": {"id": tid}}
        if pp:
            out["probablePitcher"] = {"id": pp}
        return out
    return {"teams": {"home": side(home, home_pp), "away": side(away, away_pp)}}


def _fake_get(by_day, logs):
    """Stand-in for `_get`: schedule by date, game log by pitcher id."""
    def get(url, params=None):
        if url.endswith("/schedule"):
            games = by_day.get(params["date"], [])
            return {"totalGames": len(games), "dates": [{"games": games}] if games else []}
        mid = int(url.split("/people/")[1].split("/")[0])
        return {"stats": [{"splits": logs.get(mid, [])}]}
    return get


def _log(team, *days):
    return [{"date": d, "team": {"id": team},
             "stat": {"gamesStarted": 1, "inningsPitched": "6.0", "strikeOuts": 6}}
            for d in days]


def test_window_schedule_open_days_are_the_teams_undecided_games(monkeypatch):
    monkeypatch.setattr(w, "_get", _fake_get({
        "2026-07-20": [_game(147, 111, home_pp=1, away_pp=99)],
        "2026-07-21": [_game(147, 111, away_pp=98)],
        "2026-07-22": [_game(111, 120)],                     # 147 is off
    }, {}))
    confirmed, game_days, open_days, team_of = w._window_schedule(
        {1}, date(2026, 7, 20), date(2026, 7, 22))
    assert confirmed == {1: [date(2026, 7, 20)]}
    assert team_of == {1: 147}
    assert game_days == _days(20, 22)
    assert open_days[147] == {date(2026, 7, 21)}
    assert open_days[111] == {date(2026, 7, 22)}


def _run_main(monkeypatch, capsys, *, by_day, logs, banked):
    from types import SimpleNamespace as NS
    roster = [NS(name="Two Start", lineup_slot="P", injuryStatus="ACTIVE")]
    team = NS(team_name="Mine", team_id=1, roster=roster)
    state = NS(_get_league=lambda: NS(teams=[team]), _find_my_team=lambda: team)
    monkeypatch.setattr(w, "LeagueState", lambda: state)
    monkeypatch.setattr(w, "resolve_current_period_meta", lambda lg, today: {
        "period": 17, "sp_cap": 10, "weeks": 1,
        "week_start": "2026-07-20", "week_end": "2026-07-26"})
    monkeypatch.setattr(w, "espn_period_meta", lambda *a: {"my_banked": banked})
    monkeypatch.setattr(w, "_per_start_map", lambda: {1: (12.0, "data_driven_full")})
    monkeypatch.setattr(w, "_name_to_mlbam", lambda: {"two start": 1})
    monkeypatch.setattr(w, "detect_pitcher_role", lambda p: "SP")
    monkeypatch.setattr(w, "_get", _fake_get(by_day, logs))
    monkeypatch.setattr(sys, "argv", ["weekly_cap_check.py", "--date", "2026-07-20"])
    w.main()
    return capsys.readouterr().out


def test_report_counts_the_second_turn_and_calls_over_cap(monkeypatch, capsys):
    """9 banked + Monday (posted) + Saturday (not posted) is 11 against 10. The
    old code counted Monday only and reported UNDER CAP — start everyone."""
    by_day = {f"2026-07-{d}": [_game(147, 111)] for d in range(21, 27)}
    by_day["2026-07-20"] = [_game(147, 111, home_pp=1)]
    out = _run_main(monkeypatch, capsys, by_day=by_day, banked=9,
                    logs={1: _log(147, "2026-06-30", "2026-07-05", "2026-07-10", "2026-07-15")})
    assert "banked 9 + projected 2 = 11  vs cap 10" in out
    assert "OVER CAP by 1" in out
    rows = [ln for ln in out.splitlines() if ln.startswith("2026-07-")]
    assert [("~proj" in r) for r in rows] == [False, True], rows


def test_report_slides_past_the_teams_off_day_and_other_mens_starts(monkeypatch, capsys):
    """Saturday 7/25 is a league game day, but this arm's team is off and its
    Sunday starter is already posted as someone else: no second turn."""
    by_day = {f"2026-07-{d}": [_game(147, 111)] for d in range(21, 25)}
    by_day["2026-07-20"] = [_game(147, 111, home_pp=1)]
    by_day["2026-07-25"] = [_game(120, 111)]
    by_day["2026-07-26"] = [_game(147, 111, home_pp=55)]
    out = _run_main(monkeypatch, capsys, by_day=by_day, banked=0,
                    logs={1: _log(147, "2026-06-30", "2026-07-05", "2026-07-10", "2026-07-15")})
    assert "banked 0 + projected 1 = 1  vs cap 10" in out
