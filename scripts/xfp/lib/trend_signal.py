"""Physical-trend engine: who is getting better/worse from fast-stabilizing
physical signals. HITTERS -> bat speed (validated early-warning detector,
see data/research/validation_runs/early_season_bat_speed_2026-06-16.md).
PITCHERS -> fastball velocity (validated + in rp3; induced bat speed was
REJECTED for pitchers, same file Part D).

DISPLAY/CONTEXT ONLY — never moves an rh3/rp3 projection. Bat speed/velo are
NECESSARY-NOT-SUFFICIENT: a rise flags the physical tool moving (breakout watch),
confirmed by the contact/results column as it stabilizes.

Computed from raw statcast_{year}.parquet via exact game_date split — no
leaderboard date-param ambiguity.
"""
from __future__ import annotations
from functools import lru_cache
import sys as _sys
import numpy as np
import pandas as pd
from pathlib import Path
from plv_clone.league_config import SEASON_YEAR  # single source of truth for the season


def _warn(section, exc):
    print(f"WARN trend_signal.{section}: {exc}", file=_sys.stderr)


ROOT = Path(__file__).resolve().parents[3]
C = ROOT / 'data' / 'research' / 'xfp_cache'
OUT = ROOT / 'data' / 'outputs'
PA_EVENTS = {'single','double','triple','home_run','strikeout','strikeout_double_play',
             'walk','intent_walk','hit_by_pitch','field_out','force_out',
             'grounded_into_double_play','double_play','triple_play','fielders_choice',
             'fielders_choice_out','field_error','sac_fly','sac_fly_double_play','sac_bunt','catcher_interf'}

# Min-sample gates. Provenance is deliberately explicit here — see
# plv_clone.stabilization and docs/stabilization_minimums.md.
#
# HIT_MIN_SW gates BAT SPEED, which the 2026-07-29 stabilization studies could
# NOT re-derive (no window-capable bat-speed store existed when they ran; that
# is workstream W3b). The ~20-swing figure behind these values is a LITERATURE
# number, carried in stabilization.LITERATURE_ONLY and labelled as such. Keeping
# 80/200 because they are conservative relative to that literature figure —
# do NOT relax them to the literature value; wait for the measured crossing.
HIT_MIN_SW_CUR, HIT_MIN_SW_BASE = 80, 200
# PIT_MIN_FB gates VELOCITY, which IS measured: forward r>=0.50 at 150 *total
# pitches* (r~=0.90 in the very first bucket — the fastest-stabilizing metric we
# have). These gates count FASTBALLS, a different denominator: ~150 total
# pitches is roughly 50-60 fastballs, so 50/100 is consistent with the measured
# crossing and is left as-is. Unit mismatch is the reason this is not a direct
# stabilization.minimum('velo','SP') substitution.
PIT_MIN_FB_CUR, PIT_MIN_FB_BASE = 50, 100
# 3-axis hitter physical profile (slice_frontier_2026-06-16): bat speed + attack
# angle (swing path) + fast-swing% (intent) — each adds OOS CV R2 over bat speed
# alone (0.495 -> 0.536), non-redundant. AA_OPT = population-optimal attack angle
# (~15-16deg argmax xwOBACON); attack angle is scored as movement TOWARD this band.
AA_OPT = 15.0
# 2023 SB rule change (bigger bases + pickoff/disengagement caps + pitch clock) jumped
# league SB rate ~+50% (0.013 -> 0.019 sb/PA). YoY SB deltas only mean something WITHIN a
# regime; a cur/base pair straddling this year shows a fake league-wide "+running" shift.
SB_RULE_YEAR = 2023


@lru_cache(maxsize=None)  # perf: statcast read+groupby; pure(y,min_sw); callers .copy() before mutate
def _hitter_season(y: int, min_sw: int) -> pd.DataFrame:
    df = pd.read_parquet(C / f'statcast_{y}.parquet',
                         columns=['batter', 'type', 'estimated_woba_using_speedangle', 'bat_speed', 'attack_angle'])
    sw = df[df['bat_speed'].notna() & (df['bat_speed'] > 10)].copy()
    sw['_fast'] = (sw['bat_speed'] >= 75).astype(float)
    g = sw.groupby('batter').agg(bat_speed=('bat_speed', 'mean'),
                                 attack_angle=('attack_angle', 'mean'),
                                 fast_swing=('_fast', 'mean'),
                                 n_sw=('bat_speed', 'size'))
    bip = df[df['type'] == 'X']
    g['xwobacon'] = bip.groupby('batter')['estimated_woba_using_speedangle'].mean()
    return g[g['n_sw'] >= min_sw]


@lru_cache(maxsize=None)  # perf: statcast read+groupby; pure(y,min_fb); read-only downstream
def _pitcher_season(y: int, min_fb: int) -> pd.DataFrame:
    df = pd.read_parquet(C / f'statcast_{y}.parquet',
                         columns=['pitcher', 'pitch_type', 'release_speed', 'events', 'woba_value', 'woba_denom'])
    fb = df[df['pitch_type'].isin(['FF', 'SI'])]
    g = fb.groupby('pitcher').agg(velo=('release_speed', 'mean'), n_fb=('release_speed', 'size'))
    pa = df[df['events'].isin(PA_EVENTS)]
    o = pa.groupby('pitcher').agg(wd=('woba_denom', lambda s: s.fillna(0).sum()),
                                  wv=('woba_value', lambda s: s.fillna(0).sum()))
    g['xwoba_allow'] = o['wv'] / o['wd']
    return g[g['n_fb'] >= min_fb]


@lru_cache(maxsize=None)  # perf: pure(cur,base); joined fresh into hitter_trend_table
def hitter_sb_sprint_trend(cur: int = SEASON_YEAR, base: int = SEASON_YEAR - 1) -> pd.DataFrame:
    """SB/sprint trend (display CONTEXT, ORTHOGONAL to the validated 3 bat-tracking
    axes — NOT part of the CV-R² family; never a number-mover, CLAUDE.md #13).
    Two reads, both anchored on the fact that SB rate is a very STICKY skill (YoY
    r~0.79), so annual is the reliable level and only a ~monthly window is non-noise:
      (1) z_sb  — YoY SB-rate delta (cur sb_per_pa vs base), z-scored across the pool
                  ("running more/less than last year");
      (2) sb_recent — ROLLING L30d SB/game minus season-to-date SB/game (boxscore)
                  (catches a mid-season green-light / aggressiveness change the YoY
                  level lags — the one 'rolling' read that isn't count-noise: a
                  30-SB runner only steals ~1.5/week, so weekly would be noise).
    d_sprint (YoY sprint speed) is the underlying-wheels context. Index=batter."""
    m = pd.read_csv(C / 'hitters_multiyr_2015_2026.csv',
                    usecols=lambda col: col in ('batter', 'year', 'pa', 'sb_per_pa', 'sprint_speed'))
    cu = m[(m.year == cur) & (m.pa >= 50)].set_index('batter')
    ba = m[m.year == base].set_index('batter')
    t = cu[['sb_per_pa', 'sprint_speed', 'pa']].join(
        ba[['sb_per_pa', 'sprint_speed']], rsuffix='_base', how='left')
    t['d_sb_pa'] = t['sb_per_pa'] - t['sb_per_pa_base']
    t['d_sprint'] = t['sprint_speed'] - t['sprint_speed_base']
    t['z_sb'] = _centered_z(t['d_sb_pa'])
    # suppress the YoY SB delta when cur/base straddle the 2023 rule break (the level
    # jump would read as a fake league-wide "+running"). sb_recent (in-season L30d vs
    # 2026 season) is always same-regime, so it stays valid. sprint is unaffected.
    if (cur >= SB_RULE_YEAR) != (base >= SB_RULE_YEAR):
        t['z_sb'] = np.nan
        t['d_sb_pa'] = np.nan
    try:  # rolling in-season overlay from the per-game boxscore
        box = pd.read_parquet(C / 'boxscore_hitters.parquet',
                              columns=['mlbam_id', 'game_pk', 'game_date', 'sb'])
        box['game_date'] = pd.to_datetime(box['game_date'])
        last = box['game_date'].max()
        seas = box.groupby('mlbam_id').agg(sb=('sb', 'sum'), g=('game_pk', 'nunique'))
        seas['sb_g'] = seas['sb'] / seas['g'].clip(lower=1)
        l30 = (box[box['game_date'] >= last - pd.Timedelta(days=30)]
               .groupby('mlbam_id').agg(sb=('sb', 'sum'), g=('game_pk', 'nunique')))
        # require >=8 games in the L30d window so a part-timer's tiny sample isn't noise
        l30['sb_g_l30'] = np.where(l30['g'] >= 8, l30['sb'] / l30['g'].clip(lower=1), np.nan)
        t = t.join(seas['sb_g']).join(l30['sb_g_l30'])
        t['sb_recent'] = t['sb_g_l30'] - t['sb_g']
    except Exception as e:
        _warn('sb_recent_overlay', e)
        t['sb_g'] = np.nan
        t['sb_g_l30'] = np.nan
        t['sb_recent'] = np.nan
    return t


def _centered_z(s: pd.Series) -> pd.Series:
    """Pool z-score: subtract the mean, THEN scale.

    Scaling alone (the original `d / d.std()`) leaves a league-wide drift
    sitting in every player's score. That is invisible to any RANKING — a
    constant cannot reorder — but `trend_tag` compares the composite to the
    absolute +/-1.0 sigma cutoffs, and there the whole pool walks across the
    boundary together.

    Measured 2026-08-03 on the live 2026-vs-2025 table (365 hitters): every
    axis had drifted up (bat speed +0.207 sigma, fast-swing +0.185,
    attack-angle +0.112), offsetting z_comp by +0.168 and mislabelling 33
    players — 20 phantom "breakout watch" and 13 missed "decline watch".
    Spearman against the uncentered score is exactly 1.000, which is what
    makes this a calibration fix and not a change to the validated signal.

    The question the lens is asked is "is this tool improving relative to the
    field", not "did the number go up in a year when everyone's did".
    """
    sd = s.std()
    if not sd or not np.isfinite(sd) or sd <= 0:
        return pd.Series(0.0, index=s.index)
    return (s - s.mean()) / sd


@lru_cache(maxsize=None)  # perf: built once per process, not per-player; callers read tbl.loc[id]
def hitter_trend_table(cur: int = SEASON_YEAR, base: int = SEASON_YEAR - 1) -> pd.DataFrame:
    """3-axis physical-trend table: bat speed (how hard) + attack angle (swing
    path, scored toward the AA_OPT band) + fast-swing% (intent). Each z-scored;
    z_comp is the equal-weight composite. SB/sprint columns (d_sb_pa, z_sb,
    d_sprint, sb_recent) are LEFT-joined as an orthogonal display axis (#13)."""
    c, b = _hitter_season(cur, HIT_MIN_SW_CUR), _hitter_season(base, HIT_MIN_SW_BASE)
    t = c.join(b[['bat_speed', 'attack_angle', 'fast_swing', 'xwobacon']], rsuffix='_base', how='inner')
    t['d_bat_speed'] = t['bat_speed'] - t['bat_speed_base']
    t['d_fast_swing'] = t['fast_swing'] - t['fast_swing_base']
    t['d_attack_angle'] = t['attack_angle'] - t['attack_angle_base']
    # direction-aware: positive = swing path moved TOWARD the productive band
    t['aa_toward'] = (t['attack_angle_base'] - AA_OPT).abs() - (t['attack_angle'] - AA_OPT).abs()
    t['d_xwobacon'] = t['xwobacon'] - t['xwobacon_base']
    t['z_bs'] = _centered_z(t['d_bat_speed'])
    t['z_fast'] = _centered_z(t['d_fast_swing'])
    t['z_aa'] = _centered_z(t['aa_toward'])
    t['z_comp'] = t[['z_bs', 'z_fast', 'z_aa']].mean(axis=1)
    t['z'] = t['z_bs']  # back-compat
    # orthogonal SB/sprint axis (display context #13; left-join keeps all bat-track rows)
    sb = hitter_sb_sprint_trend(cur, base)
    t = t.join(sb[['d_sb_pa', 'z_sb', 'd_sprint', 'sb_recent', 'sb_g', 'sb_g_l30']], how='left')
    return t


@lru_cache(maxsize=None)  # perf: pure(cur,min_sw); already .copy()s _hitter_season before mutate
def hitter_level_table(cur: int = SEASON_YEAR, min_sw: int = HIT_MIN_SW_CUR) -> pd.DataFrame:
    """Single-year LEVEL read (no YoY baseline) for rookies / no-prior-year hitters
    the change-detector can't read. Population percentiles of the SAME three
    fast-stabilizing axes: bat speed (how hard), swing-path closeness to the
    ~15deg productive band, and fast-swing% (intent). Needs only the current
    sample (>= min_sw swings), so it surfaces players like Bryce Eldridge whose
    2025 baseline is too thin for hitter_trend_table()'s inner join.
    DISPLAY/CONTEXT only — a level, NOT a trend, and never moves a projection
    (Rule 13). Parallels the SP /shadow-scout pattern."""
    g = _hitter_season(cur, min_sw).copy()
    g['aa_band_dist'] = (g['attack_angle'] - AA_OPT).abs()
    g['bs_pctl'] = (g['bat_speed'].rank(pct=True) * 100).round()
    g['fast_pctl'] = (g['fast_swing'].rank(pct=True) * 100).round()
    # closer to the band = better, so percentile on NEGATIVE distance
    g['aa_pctl'] = ((-g['aa_band_dist']).rank(pct=True) * 100).round()
    return g


def level_tag_hitter(row) -> str:
    """One-line LEVEL read for a no-baseline hitter."""
    return (f"\U0001f9ed LEVEL (no YoY baseline) — bat speed {row['bat_speed']:.1f}mph "
            f"({int(row['bs_pctl'])}th pct), swing-path {row['attack_angle']:.1f}° "
            f"({int(row['aa_pctl'])}th toward-band), intent {int(row['fast_pctl'])}th "
            f"[n={int(row['n_sw'])} sw]")


def level_for_mlbam(mlbam: int, lvl_tbl=None):
    """Return (level_tag, row_dict) for a resolved batter MLBAM id, or (None, None).
    Use as the fallback when trend_for_mlbam returns None for a hitter (no 2025
    baseline). Pass lvl_tbl for batch use to avoid recomputing the table."""
    tbl = lvl_tbl if lvl_tbl is not None else hitter_level_table()
    if mlbam not in tbl.index:
        return None, None
    return level_tag_hitter(tbl.loc[mlbam]), tbl.loc[mlbam].to_dict()


@lru_cache(maxsize=None)  # perf: built once per process, not per-player; callers read tbl.loc[id]
def pitcher_trend_table(cur: int = SEASON_YEAR, base: int = SEASON_YEAR - 1) -> pd.DataFrame:
    c, b = _pitcher_season(cur, PIT_MIN_FB_CUR), _pitcher_season(base, PIT_MIN_FB_BASE)
    t = c.join(b[['velo', 'xwoba_allow']], rsuffix='_base', how='inner')
    t['d_velo'] = t['velo'] - t['velo_base']
    t['d_xwoba_allow'] = t['xwoba_allow'] - t['xwoba_allow_base']
    t['z'] = _centered_z(t['d_velo'])
    return t


def _watch_files() -> list[Path]:
    """Named by season, so last year's copies can never pass as this year's."""
    return [OUT / f'trend_watch_{kind}_{SEASON_YEAR}.csv' for kind in ('hitters', 'pitchers', 'levels')]


def save_watch_tables() -> None:
    """Write the three tables trend_line reads, for builds with no statcast
    cache (the hourly cloud matchup page has only committed files)."""
    tables = hitter_trend_table(), pitcher_trend_table(), hitter_level_table()
    for table, path in zip(tables, _watch_files()):
        table.to_csv(path, index_label='mlbam_id')


def watch_tables() -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """(hitter trends, pitcher trends, hitter levels): computed from the
    statcast cache, or the saved copies when this machine has no cache."""
    try:
        return hitter_trend_table(), pitcher_trend_table(), hitter_level_table()
    except FileNotFoundError:
        files = _watch_files()
        if not all(path.exists() for path in files):
            raise
        return tuple(pd.read_csv(path, index_col='mlbam_id') for path in files)


def _confirm_phrase(prim: int, conf_good: int, metric: str) -> str:
    """Sign-aware confirmation. prim = +1 riser / -1 decliner. conf_good = +1 if
    the confirmation metric moved the GOOD way, -1 the bad way, 0 flat."""
    if conf_good == 0:
        return f"{metric} not yet"
    if conf_good == prim:
        return f"{metric} confirming"
    return f"{metric} diverging (tool moved, {metric} hasn't)"


def tag_hitter(row) -> str:
    """3-axis composite tag. Lists whichever axes are driving the move (|z|>=1.0)."""
    zc, dx = row['z_comp'], row['d_xwobacon']
    parts = []
    if abs(row['z_bs']) >= 1.0:
        parts.append(f"bat speed {row['d_bat_speed']:+.1f}mph")
    if abs(row['z_fast']) >= 1.0:
        parts.append(f"intent {row['z_fast']:+.1f}σ")
    if abs(row['z_aa']) >= 1.0:
        parts.append(f"swing-path {'toward' if row['z_aa'] > 0 else 'off'}-band {row['z_aa']:+.1f}σ")
    drivers = ', '.join(parts) if parts else f"bat speed {row['d_bat_speed']:+.1f}mph"
    conf_good = 1 if dx > 0.02 else (-1 if dx < -0.02 else 0)   # contact up = good
    sb_clause = _sb_speed_clause(row)
    if zc >= 1.0:
        return f"\U0001f53a breakout watch (phys {zc:+.1f}σ) — {drivers}; {_confirm_phrase(1, conf_good, 'contact')}{sb_clause}"
    if zc <= -1.0:
        return f"\U0001f53b decline watch (phys {zc:+.1f}σ) — {drivers}; {_confirm_phrase(-1, conf_good, 'contact')}{sb_clause}"
    return f"• stable (phys {zc:+.1f}σ) — bat speed {row['d_bat_speed']:+.1f}mph{sb_clause}"


def _sb_speed_clause(row) -> str:
    """Orthogonal SB/sprint context clause (display #13). Fires only when the YoY SB
    rate moved >=1σ, the L30d running rate shifted, or sprint moved meaningfully.
    NaN-safe via row.get(), BUT the SB columns only exist on hitter_trend_table rows
    (left-joined there). Only tag_hitter (which runs on those rows) should call this;
    do NOT route hitter_level_table (no-baseline rookie) rows through tag_hitter."""
    bits = []
    z_sb = row.get('z_sb'); d_sb = row.get('d_sb_pa')
    sb_recent = row.get('sb_recent'); d_sprint = row.get('d_sprint')
    if pd.notna(z_sb) and abs(z_sb) >= 1.0 and pd.notna(d_sb):
        bits.append(f"SB rate {d_sb:+.3f}/PA ({z_sb:+.1f}σ vs last season)")
    if pd.notna(sb_recent) and abs(sb_recent) >= 0.15:
        bits.append(f"L30 {'running more' if sb_recent > 0 else 'cooling'} ({sb_recent:+.2f} SB/g)")
    if pd.notna(d_sprint) and abs(d_sprint) >= 0.5:
        bits.append(f"sprint {d_sprint:+.1f}ft/s")
    return ('  \U0001f3c3 ' + '; '.join(bits)) if bits else ''


def tag_pitcher(row) -> str:
    z, d, dx = row['z'], row['d_velo'], row['d_xwoba_allow']
    conf_good = 1 if dx < -0.02 else (-1 if dx > 0.02 else 0)   # xwOBA-allowed down = good
    if z >= 1.5:
        return f"\U0001f53a FB velo {d:+.1f} mph ({z:+.1f}σ) — stuff-up watch, {_confirm_phrase(1, conf_good, 'results')}"
    if z <= -1.5:
        return f"\U0001f53b FB velo {d:+.1f} mph ({z:+.1f}σ) — velo decline/health watch, {_confirm_phrase(-1, conf_good, 'results')}"
    return f"• FB velo {d:+.1f} mph ({z:+.1f}σ) — stable"


def trend_for_mlbam(mlbam: int, role: str, hit_tbl=None, pit_tbl=None):
    """Return (tag_str, row_dict) for a resolved MLBAM id, or (None, None)."""
    is_p = str(role).upper() in {'SP', 'RP', 'P'}
    tbl = (pit_tbl if pit_tbl is not None else pitcher_trend_table()) if is_p else \
          (hit_tbl if hit_tbl is not None else hitter_trend_table())
    if mlbam not in tbl.index:
        return None, None
    row = tbl.loc[mlbam]
    return (tag_pitcher(row) if is_p else tag_hitter(row)), row.to_dict()


def trend_line(name, *, team=None, position=None, role=None, hit_tbl=None, pit_tbl=None, lvl_tbl=None):
    """Convenience for OTHER skills: resolve a player by name (+team/position
    hints, collision-safe) and return the one-line physical-trend tag, or None if
    unresolved / no qualifying 2026 sample. Pass hit_tbl/pit_tbl for batch use to
    avoid recomputing the tables per call. DISPLAY/CONTEXT only — never moves a
    projection (Rule 13). Routing all skills through this keeps a player's trend
    read identical everywhere (Rule 12 — no cross-skill flip-flops)."""
    from plv_clone.utils.name_match import resolve_batter_id, resolve_pitcher_id
    is_p = (str(role).upper() in {'SP', 'RP', 'P'}) or (str(position).upper() in {'SP', 'RP', 'P'})
    try:
        if is_p:
            r = role or ('SP' if str(position).upper() == 'SP' else 'RP')
            pid = resolve_pitcher_id(name, team=team, role=r)
        else:
            pid = resolve_batter_id(name, team=team, position=position)
    except Exception as e:
        _warn(f'resolve_id({name})', e)
        return None
    if pid is None:
        return None
    tag, _ = trend_for_mlbam(pid, 'SP' if is_p else 'H', hit_tbl=hit_tbl, pit_tbl=pit_tbl)
    if tag is None and not is_p:
        # no YoY baseline (rookie / thin prior year) — fall back to a level read
        tag, _ = level_for_mlbam(pid, lvl_tbl=lvl_tbl)
    return tag


if __name__ == '__main__':
    save_watch_tables()
