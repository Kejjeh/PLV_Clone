"""Regression tests for issue #61: an SP whose rate can't be resolved was
silently projected at 0.0 FP, which sorts him LAST in cap_excess_starts and so
makes him the first start benched — a wrong answer pointing in the worst
possible direction, with nothing to distinguish it from a real zero.

The first half of the fix (2026-08-27): accept an MLBAM-keyed rp3
(RosterPitcher carries the id; the lookup used to ignore it — CLAUDE.md
don't-do #10), and flag the filler zero via SPStart.rate_resolved /
unresolved_starts().

The second half (decided 2026-08-28): an unresolved start must not carry its
filler into BENCH-RANKING at all. impute_unresolved_fps() ranks it at the
MEDIAN of the same week's resolved starts — neutral: never benched purely for
being unknown (the Eury Pérez name-match miss read an elite arm as the week's
worst start), never auto-started either — and every consumer surfaces it
loudly (UNRESOLVED_IMPUTE_NOTE). cap_excess_starts stays pure and ranks what
it is given, so the check lives at each consumer's fp-list build site; the
discovery test at the bottom walks every call site to hold that (don't-do #18).
"""
import ast
import json
import sys
import types
from datetime import date
from pathlib import Path

import pandas as pd
import pytest

from plv_clone.cap_math import (
    UNRESOLVED_IMPUTE_NOTE,
    RosterPitcher,
    WeekProbables,
    cap_excess_starts,
    impute_unresolved_fps,
    unresolved_starts,
    weekly_sp_projection,
)

MON = date(2026, 4, 6)
SUN = date(2026, 4, 12)

REAL = RosterPitcher(name="Real Arm", mlbam_id=111, injury_status="ACTIVE", position="SP")
GHOST = RosterPitcher(name="Ghost", mlbam_id=222, injury_status="ACTIVE", position="SP")

PROBABLES = WeekProbables(
    starts={(111, date(2026, 4, 7)): "NYY", (222, date(2026, 4, 8)): "BOS"}
)


def _project(rp3):
    return weekly_sp_projection(
        roster=[REAL, GHOST],
        week_start=MON,
        week_end=SUN,
        rp3=rp3,
        probables=PROBABLES,
    )


@pytest.mark.parametrize(
    "rp3",
    [
        pytest.param({"Real Arm": 14.0}, id="name-keyed"),
        pytest.param({111: 14.0}, id="mlbam-keyed"),
    ],
)
def test_both_key_forms_resolve_and_an_unmatched_arm_is_flagged(rp3):
    """Name- and MLBAM-keyed rp3 dicts both work, and the miss is visible."""
    starts = _project(rp3)
    by_name = {s.pitcher_name: s for s in starts}

    assert by_name["Real Arm"].projected_fp == pytest.approx(14.0)
    assert by_name["Real Arm"].rate_resolved is True

    # The filler zero survives (callers depending on a float still get one)...
    assert by_name["Ghost"].projected_fp == 0.0
    # ...but is no longer indistinguishable from a genuine zero projection.
    assert by_name["Ghost"].rate_resolved is False
    assert [s.pitcher_name for s in unresolved_starts(starts)] == ["Ghost"]


def test_a_genuine_zero_is_not_reported_as_unresolved():
    """A pitcher actually projected at 0.0 is resolved — that IS his number."""
    starts = _project({"Real Arm": 14.0, "Ghost": 0.0})
    by_name = {s.pitcher_name: s for s in starts}

    assert by_name["Ghost"].projected_fp == 0.0
    assert by_name["Ghost"].rate_resolved is True
    assert unresolved_starts(starts) == []


def test_mlbam_wins_over_a_colliding_name():
    """Identity beats name when rp3 carries both (CLAUDE.md don't-do #10)."""
    starts = _project({111: 14.0, "Real Arm": 99.0, 222: 5.0})
    by_name = {s.pitcher_name: s for s in starts}
    assert by_name["Real Arm"].projected_fp == pytest.approx(14.0)
    assert by_name["Ghost"].projected_fp == pytest.approx(5.0)
    assert unresolved_starts(starts) == []


# ── impute_unresolved_fps: the decided bench-ranking fix (2026-08-28) ─────────


def test_imputation_replaces_the_filler_with_the_resolved_median():
    fps = [18.0, 14.0, 6.0, 0.0]
    resolved = [True, True, True, False]
    ranked, imputed_at = impute_unresolved_fps(fps, resolved)
    assert imputed_at == pytest.approx(14.0)          # median of 18/14/6
    assert ranked == [18.0, 14.0, 6.0, 14.0]
    assert fps == [18.0, 14.0, 6.0, 0.0]              # input not mutated


def test_an_unresolved_start_is_never_benched_purely_for_being_unresolved():
    """THE pin. Four starts, cap 3: an unresolved filler-0.0 start plus a
    resolved start BELOW the week median. Raw ranking benches the unresolved
    (the Eury Pérez failure — an unknown elite arm reads as the week's worst
    start); the decided ranking benches the genuinely-lowest RESOLVED start."""
    fps = [0.0, 18.0, 14.0, 6.0]          # index 0 = the unresolved filler
    resolved = [False, True, True, True]

    # the bug being pinned: fed raw, the filler sorts last and is benched
    assert cap_excess_starts(fps, cap=3) == {0}

    ranked, imputed_at = impute_unresolved_fps(fps, resolved)
    excess = cap_excess_starts(ranked, cap=3)
    assert 0 not in excess                # never benched for being unknown
    assert excess == {3}                  # the resolved 6.0 start sits out
    assert imputed_at == pytest.approx(14.0)


def test_neutral_placement_can_still_be_benched_on_merit():
    """Median imputation is neutral, not a free START: when `cap` resolved
    starts genuinely rank at-or-above the median, the unresolved start sits
    out — benched on merit, not for being unknown."""
    fps = [24.0, 22.0, 20.0, 10.0, 2.0, 0.0]   # index 5 unresolved
    resolved = [True] * 5 + [False]
    ranked, imputed_at = impute_unresolved_fps(fps, resolved)
    assert imputed_at == pytest.approx(20.0)   # median of the five resolved
    # top-3 by fp, stable ties: 24, 22, then the RESOLVED 20 (earlier index)
    assert cap_excess_starts(ranked, cap=3) == {3, 4, 5}


def test_imputation_edge_cases():
    # nothing unresolved -> unchanged, nothing imputed
    assert impute_unresolved_fps([5.0, 3.0], [True, True]) == ([5.0, 3.0], None)
    # EVERY start unresolved -> no median to anchor on: unchanged, None (the
    # caller falls back on its own, still loudly)
    assert impute_unresolved_fps([0.0, 0.0], [False, False]) == ([0.0, 0.0], None)
    # empty week
    assert impute_unresolved_fps([], []) == ([], None)
    # parallel-list contract
    with pytest.raises(ValueError):
        impute_unresolved_fps([1.0], [True, False])


# ── consumer: build_matchup_dashboard.apply_sp_cap ────────────────────────────


def test_apply_sp_cap_ranks_an_unresolved_start_at_the_week_median(capsys):
    """The matchup dashboard's cap must not auto-bench a rate_unresolved start
    (its fp is the conservative FALLBACK filler), and must say so loudly."""
    from scripts.xfp import build_matchup_dashboard as bmd

    def one_sp(fp, unresolved=False):
        b = {'type': 'start', 'fp': fp}
        if unresolved:
            b['rate_unresolved'] = True
        return {'fp': fp, 'sigma2': 30.25, 'breakdown': [b]}

    proj = {
        'Ace': one_sp(18.0),
        'Mid': one_sp(14.0),
        'Low': one_sp(9.0),
        # fp is the conservative FALLBACK filler (8.0) — the lowest of the
        # week, so pre-fix the cap auto-benched this unknown arm. Ranked at
        # the resolved median (14.0) he stays in and Low sits out instead.
        'Eury Pérez': one_sp(8.0, unresolved=True),
    }
    removed = bmd.apply_sp_cap(proj, cap=3)

    # The resolved 9.0 start is the one benched — not the unresolved arm.
    assert proj['Low']['breakdown'][0].get('fp_capped') is True
    assert not proj['Eury Pérez']['breakdown'][0].get('fp_capped')
    assert removed == pytest.approx(9.0)
    # The projected mean keeps the conservative fallback (ranking-only imputation).
    assert proj['Eury Pérez']['fp'] == pytest.approx(8.0)

    out = capsys.readouterr().out
    assert UNRESOLVED_IMPUTE_NOTE in out
    assert 'Eury Pérez' in out
    assert proj['Eury Pérez']['breakdown'][0]['rank_note'] == (
        f'{UNRESOLVED_IMPUTE_NOTE} (ranked at 14.0 FP)')


def test_apply_sp_cap_does_not_claim_a_median_when_there_is_none():
    from scripts.xfp import build_matchup_dashboard as bmd
    proj = {'Arm': {'fp': 8.0, 'sigma2': 30.25, 'breakdown': [
        {'type': 'start', 'fp': 8.0, 'rate_unresolved': True}]}}
    assert bmd.apply_sp_cap(proj, cap=3) == 0
    assert 'median' not in proj['Arm']['breakdown'][0]['rank_note']


# ── consumer: run_matchup_leverage's bench advice ─────────────────────────────


def test_leverage_never_lists_a_start_without_a_projection_as_a_bench_move(monkeypatch):
    from scripts.xfp import run_matchup_leverage as rml

    def event(name, per_start):
        return {'event': {'name': name, 'mlbam': None, 'date': '2026-06-01',
                          'opp': 'NYM', 'confirmed': True, 'per_start': per_start,
                          'model_fp': per_start or 8.0}}

    monkeypatch.setattr(rml, 'assemble', lambda *a, **k: (0.0, None))
    monkeypatch.setattr(rml, 'pwin', lambda my, opp: 0.55)
    monkeypatch.setattr(rml, 'emp_series', lambda *a: [])
    draws = {'my_sp': [event('Unknown Arm', None), event('Known Arm', 9.0)]}
    rows = rml.sp_bench_scenarios({}, draws, 0.50, 0.0)
    assert {r['name']: r['rate_unresolved'] for r in rows} == {
        'Unknown Arm': True, 'Known Arm': False}
    assert [m['move'] for m in rml.bench_moves(rows)] == [
        'CAP-BENCH Known Arm 2026-06-01 vs NYM']


# ── discovery guard: every cap_excess_starts call site handles resolution ─────


def test_every_cap_excess_starts_call_site_handles_rate_resolution():
    """cap_excess_starts stays pure; the decided fix lives at each consumer's
    fp-list build site. DISCOVER the consumers instead of naming them
    (don't-do #18): any module under scripts/ that CALLS cap_excess_starts
    must reference impute_unresolved_fps in the same file — otherwise it is
    feeding raw fillers to the ranking and re-opening issue #61."""
    root = Path(__file__).resolve().parent.parent
    call_sites, offenders = [], []
    for path in sorted((root / 'scripts').rglob('*.py')):
        src = path.read_text(encoding='utf-8')
        if 'cap_excess_starts' not in src:
            continue
        tree = ast.parse(src, filename=str(path))
        calls = [
            n for n in ast.walk(tree)
            if isinstance(n, ast.Call) and (
                (isinstance(n.func, ast.Name) and n.func.id == 'cap_excess_starts')
                or (isinstance(n.func, ast.Attribute)
                    and n.func.attr == 'cap_excess_starts'))
        ]
        if not calls:
            continue          # an import/re-export with no call site
        rel = str(path.relative_to(root))
        call_sites.append(rel)
        if 'impute_unresolved_fps' not in src:
            offenders.append(rel)
    # sanity on the discovery itself: the two known consumers must be found,
    # or every assertion below is vacuous
    assert len(call_sites) >= 2, f"discovery broke — found only {call_sites}"
    assert not offenders, (
        f"{offenders} call cap_excess_starts without an impute_unresolved_fps "
        f"rate-resolution step — unresolved starts will be auto-benched "
        f"(issue #61). Build the ranking list via "
        f"cap_math.impute_unresolved_fps and surface "
        f"UNRESOLVED_IMPUTE_NOTE in the output."
    )


# ── consumer: lineup_optimizer, run whole on a made-up week ───────────────────


def _run_optimizer(monkeypatch, tmp_path, rates):
    """main() on a roster with one start per pitcher; None = no projection."""
    from scripts.xfp import lineup_optimizer as lo

    names = [f"Arm {chr(ord('A') + i) * 3}" for i in range(len(rates))]
    teams = pd.DataFrame({"team_name": lo.MY_TEAM_NAME, "player_name": names,
                          "pro_team": "NYM", "position": "SP"})
    league_state = types.ModuleType("plv_clone.league_state")
    league_state.LeagueState = lambda: types.SimpleNamespace(all_teams=lambda: teams)
    monkeypatch.setitem(sys.modules, "plv_clone.league_state", league_state)
    monkeypatch.setattr(lo, "fetch_week_schedule", lambda days_ahead=7: pd.DataFrame([
        {"date": f"2026-06-{i + 1:02d}", "gamePk": i, "home_abbr": "NYM",
         "away_abbr": "PHI", "home_probable_name": n, "away_probable_name": None}
        for i, n in enumerate(names)]))
    known = [(n, r) for n, r in zip(names, rates) if r is not None]
    rp3 = pd.DataFrame({
        "pitcher": range(len(known)), "player_name": [n for n, _ in known],
        "xfp_rp3_per_start": [r for _, r in known], "schedule_factor": 1.0,
        "xfp_rp3_per_start_sched": [r for _, r in known]},
        columns=["pitcher", "player_name", "xfp_rp3_per_start", "schedule_factor",
                 "xfp_rp3_per_start_sched"])
    rp3["player_name"] = rp3["player_name"].astype(object)
    monkeypatch.setattr(lo, "PROJECTIONS", types.SimpleNamespace(rp3=lambda: rp3))
    monkeypatch.setattr(lo, "OUT", tmp_path)
    lo.main()
    payload = json.loads((tmp_path / "lineup_optimizer.json").read_text(encoding="utf-8"))
    return names, payload


def test_lineup_optimizer_does_not_bench_a_start_for_having_no_projection(
        monkeypatch, tmp_path, capsys):
    # 11 starts for 10 places. The unknown arm used to get a flat 10.0, below
    # every real projection here, and was the one benched.
    rates = [None, 21.0, 20.0, 19.0, 18.0, 17.0, 16.0, 15.0, 14.0, 13.0, 12.0]
    names, out = _run_optimizer(monkeypatch, tmp_path, rates)
    benched = [r["pitcher"] for r in out["starts"] if r["decision"] != "START"]
    assert benched == [names[-1]]                       # the lowest REAL projection
    assert out["unresolved_rates"] == [names[0]]
    row = next(r for r in out["starts"] if r["pitcher"] == names[0])
    assert row["xfp_per_start_sched"] == pytest.approx(16.5)
    assert row["rate_note"] == UNRESOLVED_IMPUTE_NOTE
    assert UNRESOLVED_IMPUTE_NOTE in capsys.readouterr().out


def test_lineup_optimizer_is_unchanged_when_every_rate_is_known(monkeypatch, tmp_path):
    rates = [float(r) for r in range(22, 11, -1)]
    names, out = _run_optimizer(monkeypatch, tmp_path, rates)
    assert [r["pitcher"] for r in out["starts"] if r["decision"] != "START"] == [names[-1]]
    assert out["unresolved_rates"] == []
    assert out["expected_counting_fp"] == pytest.approx(sum(rates[:10]))


def test_lineup_optimizer_falls_back_when_no_rate_is_known(monkeypatch, tmp_path):
    names, out = _run_optimizer(monkeypatch, tmp_path, [None, None])
    assert [r["xfp_per_start_sched"] for r in out["starts"]] == [10.0, 10.0]
    assert out["unresolved_rates"] == names
    assert {r["rate_note"] for r in out["starts"]} == {
        "UNRESOLVED — no projections this week, league average used"}
