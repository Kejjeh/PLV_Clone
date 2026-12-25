"""Behavioral tests for mlb_stats pure merge + prediction logic.

HTTP-fetching wrapper (`fetch_week_probables`) is tested separately; the
pure prediction unit is what bug B (no-rotation-gap-fallback undercount)
regresses against.
"""
from __future__ import annotations

from datetime import date

from plv_clone.cap_math import WeekProbables
from plv_clone.mlb_stats import fetch_week_probables, predict_rotation_starts, resolve_mlbam


def test_predicts_next_start_at_gap_after_last_actual():
    """Last actual start + rotation gap lands on a team game in window -> one predicted start."""
    last_actual = date(2026, 5, 17)
    prior_start = date(2026, 5, 12)
    week_start = date(2026, 5, 22)
    week_end = date(2026, 5, 28)
    team_schedule = [
        (date(2026, 5, 22), "BAL"),
        (date(2026, 5, 23), "BAL"),
        (date(2026, 5, 24), "NYY"),
    ]

    result = predict_rotation_starts(
        gamelog_dates=[last_actual, prior_start],
        confirmed_dates=[],
        team_schedule=team_schedule,
        week_start=week_start,
        week_end=week_end,
    )

    assert result == [(date(2026, 5, 22), "BAL")]


def test_predicted_start_dedups_against_confirmed_date():
    """A predicted date that is already a confirmed start must not double-emit."""
    result = predict_rotation_starts(
        gamelog_dates=[date(2026, 5, 17), date(2026, 5, 12)],
        confirmed_dates=[date(2026, 5, 22)],
        team_schedule=[(date(2026, 5, 22), "BAL")],
        week_start=date(2026, 5, 22),
        week_end=date(2026, 5, 28),
    )

    assert result == []


def test_gap_clamps_to_seven_when_prior_starts_far_apart():
    """A 10-day gap from extended rest must clamp to 7, not extrapolate the full gap."""
    result = predict_rotation_starts(
        gamelog_dates=[date(2026, 5, 17), date(2026, 5, 7)],
        confirmed_dates=[],
        team_schedule=[
            (date(2026, 5, 24), "NYY"),
            (date(2026, 5, 27), "TBR"),
        ],
        week_start=date(2026, 5, 22),
        week_end=date(2026, 5, 28),
    )

    assert result == [(date(2026, 5, 24), "NYY")]


def test_gap_clamps_to_four_when_prior_starts_close():
    """A 3-day gap (rare back-to-back) must clamp to 4 minimum."""
    result = predict_rotation_starts(
        gamelog_dates=[date(2026, 5, 20), date(2026, 5, 17)],
        confirmed_dates=[],
        team_schedule=[
            (date(2026, 5, 23), "NYY"),
            (date(2026, 5, 24), "NYY"),
        ],
        week_start=date(2026, 5, 22),
        week_end=date(2026, 5, 28),
    )

    assert result == [(date(2026, 5, 24), "NYY")]


# ---- HTTP-wrapper tests with injected transport ------------------------------

class _FakeResponse:
    def __init__(self, payload):
        self._payload = payload
    def json(self):
        return self._payload
    @property
    def status_code(self):
        return 200


def _make_http_get(routes):
    """Build a fake http_get that dispatches by URL substring -> payload."""
    def _http_get(url, **kwargs):
        for needle, payload in routes.items():
            if needle in url:
                return _FakeResponse(payload)
        raise AssertionError(f"unexpected URL: {url}")
    return _http_get


def test_resolve_mlbam_returns_name_to_pitcher_id_map():
    routes = {
        "names=Hunter%20Brown": {"people": [
            {"id": 686613, "primaryPosition": {"abbreviation": "P"}, "fullName": "Hunter Brown"},
        ]},
        "names=Bobby%20Witt": {"people": [
            {"id": 677951, "primaryPosition": {"abbreviation": "SS"}, "fullName": "Bobby Witt Jr."},
        ]},
    }

    result = resolve_mlbam(["Hunter Brown", "Bobby Witt"], http_get=_make_http_get(routes))

    # Hunter Brown is a P -> picks 686613. Bobby Witt is an SS -> still picks first match.
    assert result == {"Hunter Brown": 686613, "Bobby Witt": 677951}


def test_resolve_mlbam_omits_names_with_no_match():
    routes = {"names=Ghost%20Player": {"people": []}}

    result = resolve_mlbam(["Ghost Player"], http_get=_make_http_get(routes))

    assert result == {}


def test_fetch_week_probables_returns_confirmed_starts_matching_pitcher_ids():
    week_start = date(2026, 5, 22)
    week_end = date(2026, 5, 28)
    schedule_payload = {
        "dates": [{"date": "2026-05-24", "games": [
            {
                "gameDate": "2026-05-24T19:00:00Z",
                "teams": {
                    "home": {"team": {"id": 117, "abbreviation": "HOU"},
                              "probablePitcher": {"id": 686613, "fullName": "Hunter Brown"}},
                    "away": {"team": {"id": 110, "abbreviation": "BAL"},
                              "probablePitcher": {"id": 999999, "fullName": "Not Tracked"}},
                },
            },
        ]}]
    }
    # Empty gamelog for our pitcher -> no rotation-gap predictions added.
    gamelog_payload = {"stats": [{"splits": []}]}

    routes = {
        "schedule?sportId=1": schedule_payload,
        "people/686613/stats": gamelog_payload,
    }

    result = fetch_week_probables(
        week_start=week_start, week_end=week_end,
        pitcher_ids=[686613],
        http_get=_make_http_get(routes),
    )

    assert isinstance(result, WeekProbables)
    assert result.starts == {(686613, date(2026, 5, 24)): "BAL"}


def test_fetch_week_probables_folds_rotation_gap_predictions_into_confirmed():
    """Bug B integration: pitcher confirmed Mon + 5-day gap gamelog -> predicted Sat too."""
    week_start = date(2026, 5, 18)
    week_end = date(2026, 5, 24)
    # One block PER DATE, each carrying its `date` — the real /schedule shape.
    schedule_payload = {"dates": [
        # Mon confirmed for our pitcher (HOU home vs BAL)
        {"date": "2026-05-18", "games": [
            {
                "gameDate": "2026-05-18T19:00:00Z",
                "teams": {
                    "home": {"team": {"id": 117, "abbreviation": "HOU"},
                              "probablePitcher": {"id": 686613, "fullName": "Hunter Brown"}},
                    "away": {"team": {"id": 110, "abbreviation": "BAL"}},
                },
            },
        ]},
        # Sat HOU plays NYY — no probable listed; rotation-gap should fill
        {"date": "2026-05-23", "games": [
            {
                "gameDate": "2026-05-23T19:00:00Z",
                "teams": {
                    "home": {"team": {"id": 117, "abbreviation": "HOU"}},
                    "away": {"team": {"id": 147, "abbreviation": "NYY"}},
                },
            },
        ]},
    ]}
    # Last two actual starts 5 days apart -> gap=5 -> next start = 5/18 + 5 = 5/23.
    gamelog_payload = {"stats": [{"splits": [
        {"date": "2026-05-18", "stat": {"gamesStarted": "1"}},
        {"date": "2026-05-13", "stat": {"gamesStarted": "1"}},
    ]}]}

    result = fetch_week_probables(
        week_start=week_start, week_end=week_end,
        pitcher_ids=[686613],
        http_get=_make_http_get({
            "schedule?sportId=1": schedule_payload,
            "people/686613/stats": gamelog_payload,
        }),
    )

    assert result.starts == {
        (686613, date(2026, 5, 18)): "BAL",   # confirmed
        (686613, date(2026, 5, 23)): "NYY",   # rotation-gap fill
    }


def test_anchor_advances_to_latest_confirmed_to_prevent_doublecount():
    """Gray bug: gamelog 5/18 + confirmed 5/24 -> anchor should be 5/24, predict 5/29 not 5/23."""
    result = predict_rotation_starts(
        gamelog_dates=[date(2026, 5, 18), date(2026, 5, 13)],  # gap=5
        confirmed_dates=[date(2026, 5, 24)],                    # future confirmed
        team_schedule=[
            (date(2026, 5, 23), "BAL"),  # would falsely emit without anchor advance
            (date(2026, 5, 29), "BOS"),  # the true next start
        ],
        week_start=date(2026, 5, 18),
        week_end=date(2026, 5, 30),
    )

    # No 5/23 (anchor=5/24, so 5/23 is BEFORE the anchor and not a candidate).
    # 5/29 = anchor + gap = 5/24 + 5; matches BOS in team schedule.
    assert result == [(date(2026, 5, 29), "BOS")]


def test_single_start_gamelog_uses_default_five_day_gap():
    """No IndexError when only one prior start exists; default gap=5."""
    result = predict_rotation_starts(
        gamelog_dates=[date(2026, 5, 18)],
        confirmed_dates=[],
        team_schedule=[(date(2026, 5, 23), "NYY")],
        week_start=date(2026, 5, 18),
        week_end=date(2026, 5, 28),
    )

    assert result == [(date(2026, 5, 23), "NYY")]


def test_predict_returns_multiple_starts_when_window_wide():
    """Wide window + many team games -> emit up to n_predictions rotation slots.

    API default is n_predictions=2; this test asks for 3 explicitly to exercise
    the full pipeline. Production callers (sp-week-plan, matchup dashboard) keep
    the default 2 because BrownU scoring weeks rarely contain a third start.
    """
    result = predict_rotation_starts(
        gamelog_dates=[date(2026, 5, 17), date(2026, 5, 12)],  # gap=5
        confirmed_dates=[],
        team_schedule=[
            (date(2026, 5, 22), "BAL"),
            (date(2026, 5, 27), "NYY"),
            (date(2026, 6, 1), "BOS"),  # third rotation slot
        ],
        week_start=date(2026, 5, 17),
        week_end=date(2026, 6, 5),
        n_predictions=3,
    )

    # 5/17 + 5 = 5/22 BAL; +5 = 5/27 NYY; +5 = 6/1 BOS.
    assert result == [
        (date(2026, 5, 22), "BAL"),
        (date(2026, 5, 27), "NYY"),
        (date(2026, 6, 1), "BOS"),
    ]


def test_predict_uses_one_day_tolerance_to_match_team_schedule():
    """Predicted 5/24 with team game on 5/23 (±1 day) -> matches."""
    result = predict_rotation_starts(
        gamelog_dates=[date(2026, 5, 19), date(2026, 5, 14)],  # gap=5
        confirmed_dates=[],
        team_schedule=[(date(2026, 5, 23), "BAL")],  # one day before predicted 5/24
        week_start=date(2026, 5, 19),
        week_end=date(2026, 5, 28),
    )

    assert result == [(date(2026, 5, 23), "BAL")]


def test_fetch_week_probables_resolves_team_via_people_endpoint_fallback():
    """McClanahan bug: pitcher with no confirmed in-window start still gets rotation-gap fill."""
    week_start = date(2026, 5, 22)
    week_end = date(2026, 5, 25)
    # Schedule has TB games but NO probable listed -> can't resolve team via schedule walk.
    schedule_payload = {"dates": [{"date": "2026-05-24", "games": [
        {
            "gameDate": "2026-05-24T19:00:00Z",
            "teams": {
                "home": {"team": {"id": 139, "abbreviation": "TB"}},
                "away": {"team": {"id": 110, "abbreviation": "BAL"}},
            },
        },
    ]}]}
    # The /people fallback returns TB as currentTeam for McClanahan.
    people_payload = {"people": [{"id": 663556, "currentTeam": {"id": 139}}]}
    # Gamelog: last actual 5/19 -> gap=5 -> next=5/24 (matches TB home game).
    gamelog_payload = {"stats": [{"splits": [
        {"date": "2026-05-19", "stat": {"gamesStarted": "1"}},
        {"date": "2026-05-14", "stat": {"gamesStarted": "1"}},
    ]}]}

    result = fetch_week_probables(
        week_start=week_start, week_end=week_end,
        pitcher_ids=[663556],
        http_get=_make_http_get({
            "schedule?sportId=1": schedule_payload,
            "people/663556?hydrate": people_payload,
            "people/663556/stats": gamelog_payload,
        }),
    )

    assert result.starts == {(663556, date(2026, 5, 24)): "BAL"}


# ── Regression: UTC date-rollover + team-game uniqueness (issue #10) ──────────

def test_fetch_week_probables_uses_block_date_not_utc_instant():
    """A 9:38p ET first pitch has a NEXT-DAY UTC gameDate. The start must be
    recorded on its real ET game day, or a period's final-day starts fall
    outside the cap window entirely (#10)."""
    schedule_payload = {"dates": [{"date": "2026-05-24", "games": [
        {
            # 2026-05-24 21:38 ET == 2026-05-25 01:38 UTC
            "gameDate": "2026-05-25T01:38:00Z",
            "teams": {
                "home": {"team": {"id": 108, "abbreviation": "LAA"},
                          "probablePitcher": {"id": 672282, "fullName": "Reid Detmers"}},
                "away": {"team": {"id": 117, "abbreviation": "HOU"}},
            },
        },
    ]}]}
    result = fetch_week_probables(
        week_start=date(2026, 5, 24), week_end=date(2026, 5, 24),
        pitcher_ids=[672282],
        http_get=_make_http_get({
            "schedule?sportId=1": schedule_payload,
            "people/672282/stats": {"stats": [{"splits": []}]},
        }),
    )
    assert result.starts == {(672282, date(2026, 5, 24)): "HOU"}


def test_fetch_week_probables_never_predicts_two_starters_into_one_team_game():
    """A team plays one game; it has one starting pitcher. Two rostered
    same-team arms whose rotation gaps both land on that game must not both be
    predicted into it (#10) — that inflated a period past its physical maximum.
    """
    schedule_payload = {"dates": [{"date": "2026-05-24", "games": [
        {
            "gameDate": "2026-05-24T19:00:00Z",
            "teams": {
                "home": {"team": {"id": 117, "abbreviation": "HOU"}},
                "away": {"team": {"id": 110, "abbreviation": "BAL"}},
            },
        },
    ]}]}
    # Both HOU arms last started 5/19 on a clean 5-day cadence -> both predict 5/24.
    log = {"stats": [{"splits": [
        {"date": "2026-05-19", "stat": {"gamesStarted": "1"}},
        {"date": "2026-05-14", "stat": {"gamesStarted": "1"}},
        {"date": "2026-05-09", "stat": {"gamesStarted": "1"}},
    ]}]}
    result = fetch_week_probables(
        week_start=date(2026, 5, 24), week_end=date(2026, 5, 24),
        pitcher_ids=[686613, 592789],
        http_get=_make_http_get({
            "schedule?sportId=1": schedule_payload,
            "people/686613?hydrate": {"people": [{"id": 686613, "currentTeam": {"id": 117}}]},
            "people/592789?hydrate": {"people": [{"id": 592789, "currentTeam": {"id": 117}}]},
            "people/686613/stats": log,
            "people/592789/stats": log,
        }),
    )
    on_the_day = [k for k in result.starts if k[1] == date(2026, 5, 24)]
    assert len(on_the_day) == 1, f"one HOU game, one starter expected; got {on_the_day}"


def test_second_same_team_arm_slides_to_the_next_open_game_not_dropped():
    """The team-game uniqueness rule must RELOCATE the loser, not delete him.

    Canonical 2026-08-03: the owner owned two Rays starters (Jax, Rasmussen) and TB
    had three unannounced games (8/7-8/9). Both arms' gaps landed on 8/7; Jax
    won the slot and Rasmussen was dropped ENTIRELY, even though 8/8 and 8/9
    sat open. That cost a real start — the week read 9 of 10 cap when it was
    actually 10 of 10 — and every top optimizer move became "drop Rasmussen,
    he does not pitch this week."
    """
    games = [{"gameDate": f"2026-08-0{d}T23:00:00Z",
              "teams": {"home": {"team": {"id": 139, "abbreviation": "TB"}},
                        "away": {"team": {"id": 136, "abbreviation": "SEA"}}}}
             for d in (7, 8)]
    schedule_payload = {"dates": [
        {"date": "2026-08-07", "games": [games[0]]},
        {"date": "2026-08-08", "games": [games[1]]},
    ]}
    # Both arms last started 8/1 on a clean 6-day cadence -> both predict 8/7.
    log = {"stats": [{"splits": [
        {"date": "2026-08-01", "stat": {"gamesStarted": "1"}},
        {"date": "2026-07-26", "stat": {"gamesStarted": "1"}},
        {"date": "2026-07-20", "stat": {"gamesStarted": "1"}},
    ]}]}
    result = fetch_week_probables(
        week_start=date(2026, 8, 3), week_end=date(2026, 8, 9),
        pitcher_ids=[643377, 656876],
        http_get=_make_http_get({
            "schedule?sportId=1": schedule_payload,
            "people/643377?hydrate": {"people": [{"id": 643377, "currentTeam": {"id": 139}}]},
            "people/656876?hydrate": {"people": [{"id": 656876, "currentTeam": {"id": 139}}]},
            "people/643377/stats": log,
            "people/656876/stats": log,
        }),
    )
    assert len(result.starts) == 2, (
        f"both arms start once in a 2-game window; got {result.starts}")
    assert sorted(d for _, d in result.starts) == [date(2026, 8, 7), date(2026, 8, 8)], (
        f"one per team-game, no double-booking; got {result.starts}")


def test_rotation_gap_ignores_il_and_all_star_break_intervals():
    """Henderson's last three intervals were [5, 8, 48] — an ASG break and an IL
    stint. min() over that window returned 5 against a true cadence of 6, firing
    a phantom start a day early (#10). Non-rotation intervals must be dropped."""
    from plv_clone.mlb_stats import predict_rotation_starts
    gamelog = [date(2026, 7, 22), date(2026, 7, 17), date(2026, 7, 9),
               date(2026, 5, 22), date(2026, 5, 16), date(2026, 5, 10)]
    sched = [(date(2026, 8, 2), "LAA"), (date(2026, 8, 3), "PIT")]
    out = predict_rotation_starts(
        gamelog_dates=gamelog, confirmed_dates=[date(2026, 7, 28)],
        team_schedule=sched,
        week_start=date(2026, 7, 27), week_end=date(2026, 8, 2),
    )
    # gap 6 from the 7/28 confirmed anchor -> 8/3, outside the window -> no start.
    assert out == [], f"expected no in-window prediction, got {out}"


# ── predict_ids: bounding the per-pitcher HTTP fan-out (2026-08-29 hang) ─────

def test_fetch_week_probables_predict_ids_skips_per_pitcher_calls():
    """predict_ids bounds rotation-gap prediction to a subset: pitchers outside
    it must trigger NO /people or gameLog calls (the harness raises on any
    unrouted URL), while their MLB-confirmed probables still come through from
    the single schedule call. This is the seam that turned the optimizer's FA
    scan from ~2000 sequential HTTP calls into ~1."""
    week_start = date(2026, 5, 22)
    week_end = date(2026, 5, 25)
    schedule_payload = {"dates": [{"date": "2026-05-24", "games": [
        {
            "gameDate": "2026-05-24T19:00:00Z",
            "teams": {
                "home": {"team": {"id": 139, "abbreviation": "TB"},
                         "probablePitcher": {"id": 111111}},
                "away": {"team": {"id": 110, "abbreviation": "BAL"}},
            },
        },
    ]}]}

    # 111111 is confirmed via the schedule; 222222 has no confirmed start and
    # is NOT in predict_ids — any /people/222222 or gameLog fetch would hit the
    # harness's unexpected-URL assertion. Only the confirmed pitcher's gamelog
    # is routed (it IS in predict_ids, and prediction may extend his week).
    result = fetch_week_probables(
        week_start=week_start, week_end=week_end,
        pitcher_ids=[111111, 222222],
        predict_ids=[111111],
        http_get=_make_http_get({
            "schedule?sportId=1": schedule_payload,
            "people/111111/stats": {"stats": [{"splits": []}]},
        }),
    )

    assert result.starts == {(111111, date(2026, 5, 24)): "BAL"}
    assert (111111, date(2026, 5, 24)) in result.confirmed_keys


def test_fetch_week_probables_predict_ids_empty_is_confirmed_only():
    """predict_ids=[] -> zero per-pitcher calls for the whole pool; confirmed
    probables from the one schedule call are still returned."""
    schedule_payload = {"dates": [{"date": "2026-05-24", "games": [
        {
            "gameDate": "2026-05-24T19:00:00Z",
            "teams": {
                "home": {"team": {"id": 139, "abbreviation": "TB"},
                         "probablePitcher": {"id": 111111}},
                "away": {"team": {"id": 110, "abbreviation": "BAL"}},
            },
        },
    ]}]}
    result = fetch_week_probables(
        week_start=date(2026, 5, 22), week_end=date(2026, 5, 25),
        pitcher_ids=[111111, 222222], predict_ids=[],
        http_get=_make_http_get({"schedule?sportId=1": schedule_payload}),
    )
    assert result.starts == {(111111, date(2026, 5, 24)): "BAL"}


def _hou_vs_bal(day, hou_probable=None):
    home = {"team": {"id": 117, "abbreviation": "HOU"}}
    if hou_probable is not None:
        home["probablePitcher"] = {"id": hou_probable}
    return {"gameDate": f"2026-05-{day}T19:00:00Z",
            "teams": {"home": home,
                      "away": {"team": {"id": 110, "abbreviation": "BAL"}}}}


def _predict_one_hou_arm(dates):
    """Starts found for one HOU arm on a clean 5-day cadence (next turn 5/24)."""
    log = {"stats": [{"splits": [
        {"date": d, "stat": {"gamesStarted": "1"}}
        for d in ("2026-05-19", "2026-05-14", "2026-05-09")]}]}
    return fetch_week_probables(
        week_start=date(2026, 5, 24), week_end=date(2026, 5, 27),
        pitcher_ids=[686613],
        http_get=_make_http_get({
            "schedule?sportId=1": {"dates": dates},
            "people/686613?hydrate": {"people": [{"id": 686613, "currentTeam": {"id": 117}}]},
            "people/686613/stats": log,
        }),
    ).starts


def test_prediction_skips_game_assigned_to_a_starter_outside_the_pool():
    """MLB has announced a teammate nobody here owns for 5/24. The predicted
    turn moves to the next open game instead of double-booking that one (O12)."""
    starts = _predict_one_hou_arm([
        {"date": "2026-05-24", "games": [_hou_vs_bal(24, hou_probable=999999)]},
        {"date": "2026-05-25", "games": [_hou_vs_bal(25)]},
    ])
    assert starts == {(686613, date(2026, 5, 25)): "BAL"}


def test_prediction_dropped_when_every_reachable_game_is_assigned():
    starts = _predict_one_hou_arm([
        {"date": f"2026-05-{d}", "games": [_hou_vs_bal(d, hou_probable=999990 + d)]}
        for d in (24, 25, 26)
    ])
    assert starts == {}


def test_half_announced_doubleheader_still_has_an_open_start():
    starts = _predict_one_hou_arm([
        {"date": "2026-05-24",
         "games": [_hou_vs_bal(24, hou_probable=999999), _hou_vs_bal(24)]},
    ])
    assert starts == {(686613, date(2026, 5, 24)): "BAL"}


def test_bench_mc_predictor_skips_game_assigned_to_another_starter(monkeypatch):
    """Sibling predictor in sp_bench_mc: same rule."""
    from plv_clone.paths import ROOT
    monkeypatch.syspath_prepend(str(ROOT / "scripts" / "xfp"))
    import sp_bench_mc
    log = {"stats": [{"splits": [
        {"date": d, "stat": {"gamesStarted": 1}}
        for d in ("2026-05-19", "2026-05-14", "2026-05-09")]}]}
    monkeypatch.setattr(sp_bench_mc, "_fetch_json", lambda url: log)
    games = [{"date": "2026-05-24", "opp_team": "BAL", "my_probable_id": 999999},
             {"date": "2026-05-25", "opp_team": "SEA", "my_probable_id": None}]
    out = sp_bench_mc._predict_rotation_starts_robust(
        686613, 117, {117: games}, [], date(2026, 5, 24), date(2026, 5, 27))
    assert [(g["date"], g["opp_team"]) for g in out] == [("2026-05-25", "SEA")]


def _hou_week(assigned_days, open_days):
    return [{"date": f"2026-05-{d}",
             "games": [_hou_vs_bal(d, hou_probable=999999 if d in assigned_days else None)]}
            for d in sorted([*assigned_days, *open_days])]


def test_moved_start_pushes_the_next_turn_back_with_it():
    """The 5/24 turn moves to 5/26 because 5/24 and 5/25 are assigned. The next
    turn was projected for 5/29, which is now only three days later."""
    log = {"stats": [{"splits": [
        {"date": d, "stat": {"gamesStarted": "1"}}
        for d in ("2026-05-19", "2026-05-14", "2026-05-09")]}]}

    def starts(open_days):
        return fetch_week_probables(
            week_start=date(2026, 5, 24), week_end=date(2026, 5, 30),
            pitcher_ids=[686613],
            http_get=_make_http_get({
                "schedule?sportId=1": {"dates": _hou_week([24, 25], open_days)},
                "people/686613?hydrate": {"people": [{"id": 686613, "currentTeam": {"id": 117}}]},
                "people/686613/stats": log,
            }),
        ).starts
    assert sorted(d for _, d in starts([26, 27, 28, 29, 30])) == [
        date(2026, 5, 26), date(2026, 5, 30)]
    # Nothing far enough out: one start, not two on three days' spacing.
    assert sorted(d for _, d in starts([26, 27, 28, 29])) == [date(2026, 5, 26)]


def test_predictor_never_slides_a_start_under_the_minimum_spacing():
    """Four-day cadence, next turn 5/23, no game that day. 5/22 is only three
    days after the last start, so nothing fits."""
    assert predict_rotation_starts(
        gamelog_dates=[date(2026, 5, 19), date(2026, 5, 15), date(2026, 5, 11)],
        confirmed_dates=[],
        team_schedule=[(date(2026, 5, 22), "BAL")],
        week_start=date(2026, 5, 20), week_end=date(2026, 5, 24),
    ) == []


def test_bench_mc_next_turn_counts_from_the_moved_start(monkeypatch):
    from plv_clone.paths import ROOT
    monkeypatch.syspath_prepend(str(ROOT / "scripts" / "xfp"))
    import sp_bench_mc
    log = {"stats": [{"splits": [
        {"date": d, "stat": {"gamesStarted": 1}}
        for d in ("2026-05-19", "2026-05-14", "2026-05-09")]}]}
    monkeypatch.setattr(sp_bench_mc, "_fetch_json", lambda url: log)
    games = [{"date": f"2026-05-{d}", "opp_team": "BAL",
              "my_probable_id": 999999 if d < 26 else None} for d in range(24, 32)]
    out = sp_bench_mc._predict_rotation_starts_robust(
        686613, 117, {117: games}, [], date(2026, 5, 24), date(2026, 5, 31))
    assert [g["date"] for g in out] == ["2026-05-26", "2026-05-31"]


def test_early_turn_that_moves_twice_keeps_its_start():
    """Four-day cadence, due 5/24 (off-day), 5/25 assigned. The first turn ends
    up on 5/26, so the second moves from 5/29 to 5/30. Placing the second turn
    first used to delete the first one."""
    log = {"stats": [{"splits": [
        {"date": d, "stat": {"gamesStarted": "1"}}
        for d in ("2026-05-20", "2026-05-16", "2026-05-12")]}]}
    starts = fetch_week_probables(
        week_start=date(2026, 5, 24), week_end=date(2026, 5, 30),
        pitcher_ids=[686613],
        http_get=_make_http_get({
            "schedule?sportId=1": {"dates": _hou_week([25], [26, 27, 28, 29, 30])},
            "people/686613?hydrate": {"people": [{"id": 686613, "currentTeam": {"id": 117}}]},
            "people/686613/stats": log,
        }),
    ).starts
    assert sorted(d for _, d in starts) == [date(2026, 5, 26), date(2026, 5, 30)]
