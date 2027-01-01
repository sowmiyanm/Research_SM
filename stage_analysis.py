"""
VC Stage Analysis — weekly Weinstein stages + buy/sell triggers.

Port of the "Virtuclass - Stage Analysis" TradingView indicator, extended
into a trigger engine:

  Pine logic reproduced exactly
  -----------------------------
    weeklySMA = ta.sma(close, 30) on WEEKLY bars          (simple, not weighted)
    res       = (close / close[30]) / (bench / bench[30]) - 1
    smaRS     = ta.sma(res, 10)
    benchmark = Nifty 500 (NSE:CNX500)

  RS timeframe: Pine computes `res` on the chart's timeframe. A 30-week SMA
  indicator is normally read on a weekly chart, so the default here is
  rs_timeframe='W' (30 weeks). Set "rs_timeframe": "D" in config to get the
  daily-chart reading (30 trading days). Both are always computed; the
  config only picks which one drives the triggers.

  What this module adds on top of the indicator
  ---------------------------------------------
  1. Signals use COMPLETED weekly bars only. The current, still-forming week
     is evaluated separately and shown as a *provisional* signal, so a
     Wednesday cross above the SMA that reverses by Friday never shows up as
     a firm BUY. (The legacy Report sheet fires on partial weeks.)
  2. Stage has MEMORY. A flat SMA is Stage 1 if the stock came out of a
     Stage 4 decline and Stage 3 if it came out of a Stage 2 advance. The
     legacy classifier decides from the current bar alone, so it cannot tell
     a base from a top.
  3. Market regime: the benchmark is run through the same engine. A BUY
     while Nifty 500 is in Stage 4 is flagged.

Everything is vectorised over weekly bars; the per-ticker cost is a few ms.
Self-contained: the only coupling to the rest of the codebase is the
`analyze_universe()` call in excel_generator.generate_report.
"""

import logging
import numpy as np
import pandas as pd

logger = logging.getLogger(__name__)

DEFAULTS = {
    'enabled': True,
    'benchmark_name': 'Nifty 500',
    'sma_weeks': 30,           # Pine: maLength
    'rs_length': 30,           # Pine: lengthRS
    'rs_ma_length': 10,        # Pine: lengthRSMA
    'rs_timeframe': 'W',       # 'W' = weekly chart reading, 'D' = daily chart
    'slope_weeks': 4,          # SMA slope measured over this many weeks
    'slope_flat_pct': 1.0,     # |slope| below this = flat (~25% of stock-weeks)
    'vol_avg_weeks': 10,       # breakout volume compared with this many prior weeks
    'vol_confirm_x': 2.0,      # Weinstein: breakout week volume >= 2x average
    'max_entry_ext_pct': 8.0,  # BUY only if close <= SMA * (1 + this)
    'trail_buffer_pct': 2.0,   # trailing stop = 30W SMA less this buffer
    'min_adv_crore': 3,
    'top_n': 300,
    # Core rule: only play stocks outperforming the benchmark. When true, a
    # stock with RS <= 0 (or RS unavailable) can never be BUY/ADD — it shows as
    # NO-BUY — and the Shortlist / Turnaround buy tiers fail closed on RS.
    'require_rs_positive': True,
    # Push Pine RS into the legacy rs_ratio/rs_trend/rs_signal columns so every
    # sheet (Report, Shortlist, Turnaround, PEAD) uses the same RS vs benchmark.
    'replace_legacy_rs': True,
}

STAGE_NAMES = {1: 'Stage 1', 2: 'Stage 2', 3: 'Stage 3', 4: 'Stage 4', 0: 'N/A'}


def _cfg(config):
    c = dict(DEFAULTS)
    c.update((config or {}).get('stage_analysis', {}) or {})
    return c


# ─────────────────────────────────────────────────────────────────────────
#  Weekly bars
# ─────────────────────────────────────────────────────────────────────────

def to_weekly(df, newest_date=None, holidays=None):
    """Daily -> weekly (week ending Friday).

    Returns a frame indexed by week-end Friday with columns
    close, high, low, volume, last_date, complete.

    A week is COMPLETE when its Friday is on/before the newest date in the
    universe, or a later week exists, or the remaining weekdays after its last
    bar are all NSE holidays. Using the universe's newest date (not today's
    clock) keeps a stale cache from marking a Mon-Wed week as finished.
    """
    d = df[['date', 'close']].copy()
    d['date'] = pd.to_datetime(d['date'])
    d['high'] = df['high'] if 'high' in df.columns else df['close']
    d['low'] = df['low'] if 'low' in df.columns else df['close']
    d['volume'] = df['traded_quantity'] if 'traded_quantity' in df.columns else np.nan
    d = d.dropna(subset=['close']).set_index('date').sort_index()
    if d.empty:
        return pd.DataFrame()

    w = d.resample('W-FRI').agg({'close': 'last', 'high': 'max', 'low': 'min', 'volume': 'sum'})
    w['last_date'] = d['close'].resample('W-FRI').apply(lambda s: s.index.max() if len(s) else pd.NaT)
    w = w.dropna(subset=['close'])

    newest = pd.Timestamp(newest_date) if newest_date is not None else d.index.max()
    hol = {pd.Timestamp(h).normalize() for h in (holidays or [])}
    complete = []
    for i, (fri, row) in enumerate(w.iterrows()):
        if i < len(w) - 1:
            complete.append(True)
            continue
        if fri <= newest:
            # The universe has data up to/after this Friday. If THIS series stops earlier
            # inside the same week (a failed download, or a lagging index file), its last
            # bar is not the week's close: keep it provisional instead of firing a trigger
            # on, say, Wednesday's close. A series that stopped weeks ago is handled by STALE.
            complete.append(not (row['last_date'] < newest and newest <= fri + pd.Timedelta(days=2)))
            continue
        # Last week in the frame and its Friday is after the newest data date:
        # complete only if every weekday between last bar and Friday is a holiday.
        gap = pd.bdate_range(row['last_date'] + pd.Timedelta(days=1), fri)
        complete.append(len(gap) > 0 and all(g.normalize() in hol for g in gap))
    w['complete'] = complete
    return w


def benchmark_weekly(bench_df, newest_date=None, holidays=None):
    if bench_df is None or len(bench_df) == 0:
        return None
    return to_weekly(bench_df, newest_date, holidays)


# ─────────────────────────────────────────────────────────────────────────
#  Core engine on one weekly series
# ─────────────────────────────────────────────────────────────────────────

def _classify(w, c):
    """Add sma, slope, stage (with memory), crosses and signals to weekly frame `w`.
    Operates on whatever rows are passed (caller decides completed vs provisional)."""
    n = c['sma_weeks']
    w = w.copy()
    w['sma'] = w['close'].rolling(n, min_periods=n).mean()
    prev = w['sma'].shift(c['slope_weeks'])
    w['sma_slope_pct'] = (w['sma'] / prev - 1.0) * 100.0
    flat = c['slope_flat_pct']
    slope = np.where(w['sma_slope_pct'] > flat, 1, np.where(w['sma_slope_pct'] < -flat, -1, 0))
    slope = np.where(w['sma_slope_pct'].isna(), np.nan, slope)
    w['slope_dir'] = slope
    w['price_vs_sma_pct'] = (w['close'] / w['sma'] - 1.0) * 100.0

    # Stage with memory
    stages, sub = [], []
    last_trend = 0        # last established trend stage: 2 or 4
    # Seed for the first classified week: was the prior half-year an advance or a decline?
    # (The SMA-vs-SMA[26] version needed 56 weeks and was always NaN at the first classified
    # week, so every history silently started as "after a decline".) Uses the SMA when it
    # reaches back far enough, else the price 26 weeks earlier.
    seed = (w['sma'] / w['sma'].shift(26) - 1.0).fillna(w['close'] / w['close'].shift(26) - 1.0)
    for i in range(len(w)):
        s_dir = w['slope_dir'].iat[i]
        pv = w['price_vs_sma_pct'].iat[i]
        if pd.isna(s_dir) or pd.isna(pv):
            stages.append(0); sub.append('')
            continue
        above = pv >= 0
        if last_trend == 0:
            sd = seed.iat[i]
            last_trend = 2 if (pd.notna(sd) and sd > 0) else 4
        if above and s_dir == 1:
            st, tag = 2, ''
            last_trend = 2
        elif (not above) and s_dir == -1:
            st, tag = 4, ''
            last_trend = 4
        elif last_trend == 2:
            if (not above) and s_dir == 1:
                st, tag = 2, 'Pullback'       # dip below a still-rising SMA
            else:
                st, tag = 3, ''               # SMA flattening after an advance = top
        else:
            st, tag = 1, ''                   # SMA flattening after a decline = base
        stages.append(st); sub.append(tag)
    w['stage'] = stages
    w['stage_tag'] = sub

    # Weeks in current stage
    grp = (w['stage'] != w['stage'].shift()).cumsum()
    w['weeks_in_stage'] = w.groupby(grp).cumcount() + 1

    # Crosses of the 30W SMA on weekly closes
    above = w['close'] > w['sma']
    above_prev = above.shift(1, fill_value=False)
    valid = w['sma'].notna() & w['sma'].shift(1).notna()
    w['cross_up'] = valid & above & ~above_prev
    w['cross_dn'] = valid & ~above & above_prev

    # Breakout volume vs prior N weeks
    vavg = w['volume'].shift(1).rolling(c['vol_avg_weeks'], min_periods=max(3, c['vol_avg_weeks'] // 2)).mean()
    w['vol_x'] = np.where(vavg > 0, w['volume'] / vavg, np.nan)
    return w


def aligned_history(w, benchmark, c):
    """Require a continuous window of matching weekly closes for new entries."""
    if benchmark is None or benchmark.empty:
        return pd.Series(False, index=w.index)
    aligned = w.last_date.eq(benchmark.last_date.reindex(w.index))
    aligned &= w.index.to_series().diff().eq(pd.Timedelta(weeks=1))
    lookback = max(c['sma_weeks'] + c['slope_weeks'], c['rs_length'])
    return aligned.rolling(lookback).sum().eq(lookback)


def _rs(w, bw, length, ma_len):
    """Pine: res = base/base[len] / (comp/comp[len]) - 1 ; smaRS = sma(res, ma_len).
    `bw` is aligned to `w` by week, with missing weeks excluded from RS."""
    if bw is None or bw.empty:
        return pd.Series(np.nan, index=w.index), pd.Series(np.nan, index=w.index)
    comp = bw['close'].reindex(w.index)  # a missing weekly benchmark must not look flat
    base = w['close']
    b0, c0 = base.shift(length), comp.shift(length)
    ok = b0.notna() & c0.notna() & (c0 != 0)
    res = pd.Series(np.where(ok, (base / b0) / (comp / c0) - 1.0, np.nan), index=w.index)
    return res, res.rolling(ma_len, min_periods=ma_len).mean()


def _rs_daily_series(df, bench_df, length, ma_len):
    """Pine RS on daily bars, one value per row of df (NaN where unavailable)."""
    if bench_df is None or len(bench_df) == 0:
        nan = pd.Series(np.nan, index=df.index)
        return nan, nan
    s = pd.DataFrame({'date': pd.to_datetime(df['date']).dt.normalize().values,
                      'close': df['close'].values})
    b = bench_df[['date', 'close']].copy()
    b['date'] = pd.to_datetime(b['date']).dt.normalize()
    m = s.merge(b.rename(columns={'close': 'bc'}), on='date', how='left')
    res = (m['close'] / m['close'].shift(length)) / (m['bc'] / m['bc'].shift(length)) - 1.0
    ma = res.rolling(ma_len, min_periods=ma_len).mean()
    return pd.Series(res.values, index=df.index), pd.Series(ma.values, index=df.index)


def _weekly_to_daily(df, weekly_vals, wc):
    """Map completed-week values onto daily rows WITHOUT look-ahead: each day
    carries the value of the most recent completed week whose last bar is on or
    before that day (Mon-Thu rows of a week see the PREVIOUS week's value)."""
    wk = pd.DataFrame({'last_date': pd.to_datetime(wc['last_date']).values,
                       'v': np.asarray(weekly_vals, dtype=float)}).dropna(subset=['last_date'])
    wk = wk.sort_values('last_date')
    d = pd.DataFrame({'date': pd.to_datetime(df['date']).values, '_i': np.arange(len(df))})
    d = d.sort_values('date')
    m = pd.merge_asof(d, wk, left_on='date', right_on='last_date', direction='backward')
    return pd.Series(m.sort_values('_i')['v'].values, index=df.index)


def _rs_daily(df, bench_df, length, ma_len):
    rs, avg = _rs_daily_series(df, bench_df, length, ma_len)
    return rs.iloc[-1], avg.iloc[-1]


def entry_limit(sma, max_extension):
    """Completed weekly average, with the same rupee precision as the workbook."""
    from decimal import Decimal, ROUND_DOWN
    return float((Decimal(str(sma)) * (1 + Decimal(str(max_extension)) / 100))
                 .quantize(Decimal("0.01"), rounding=ROUND_DOWN))


def block_entries(result, reason):
    """Keep historical events and exits. Only suppress new entry decisions."""
    result['entry_block'] = reason
    for key in ('action', 'provisional'):
        if result.get(key) in ('BUY', 'ADD', 'BUY-EXT', 'BUY?', 'ADD?'):
            result[key] = 'NO-BUY'
            result['reason' if key == 'action' else 'provisional_reason'] = reason


def _signal_row(row, prev, c, rs, rs_ma):
    """Turn one weekly bar (and the one before it) into a trigger string."""
    st, pst = row['stage'], prev['stage'] if prev is not None else 0
    tag, ptag = row['stage_tag'], prev['stage_tag'] if prev is not None else ''
    pv = row['price_vs_sma_pct']
    vol_ok = pd.notna(row['vol_x']) and row['vol_x'] >= c['vol_confirm_x']
    rs_ok = pd.notna(rs) and rs > 0
    rs_up = pd.notna(rs) and pd.notna(rs_ma) and rs > rs_ma

    # ── SELL side first: capital protection beats entries ──
    if row['cross_dn'] and pst == 2 and tag != 'Pullback':
        return 'SELL', 'Weekly close below 30W SMA after Stage 2'
    if st == 4 and pst in (2, 3):
        return 'SELL', 'Entered Stage 4 (below falling 30W SMA)'
    if st == 3 and pst == 2 and pd.notna(pv) and pv < 0:
        # Slow breakdown: it slipped below the line during a Stage-2 pullback (WARN) and the
        # line has now stopped rising. Without this it would only ever say TIGHTEN.
        return 'SELL', 'Weekly close below a 30W SMA that has stopped rising (uptrend over)'
    if st == 3 and pst == 2:
        return 'TIGHTEN', 'Stage 2 → 3: SMA flattening, trail stop to 30W SMA'
    if st == 2 and tag == 'Pullback' and ptag != 'Pullback':
        return 'WARN', 'Closed below rising 30W SMA (Stage 2 pullback)'

    # ── BUY side ──
    strict = c.get('require_rs_positive', True)
    rs_txt = 'RS unavailable' if pd.isna(rs) else f'RS {rs * 100:+.1f}% ≤ 0'
    # pst 0 = the week before had no stage yet (not enough history): that is the first
    # computable week, not a breakout, so it must not fire BUY / BUY-EXT.
    if st == 2 and tag == '' and pst in (1, 3, 4):
        if strict and not rs_ok:
            return 'NO-BUY', f'Stage 2 breakout but lagging benchmark ({rs_txt})'
        if pd.notna(pv) and pv > c['max_entry_ext_pct'] + 1e-10:
            return 'BUY-EXT', f'Stage {pst}→2 breakout but {pv:.0f}% above SMA — wait for pullback'
        if not rs_ok:
            return 'BUY?', 'Stage 2 breakout but RS vs benchmark ≤ 0'
        return ('BUY', 'Stage 2 breakout, RS>0' + (f", volume ≥{c['vol_confirm_x']:g}x" if vol_ok else ', volume NOT confirmed'))
    if st == 2 and tag == '' and ptag == 'Pullback' and row['cross_up']:
        if rs_ok:
            return 'ADD', 'Reclaimed rising 30W SMA after pullback, RS>0'
        if strict:
            return 'NO-BUY', f'Reclaimed rising 30W SMA but lagging benchmark ({rs_txt})'
        return 'ADD?', 'Reclaimed rising 30W SMA but RS ≤ 0'
    if row['cross_up'] and st == 1:
        return 'WATCH', 'Crossed above flat 30W SMA in Stage 1 — needs SMA to turn up'

    # ── No fresh trigger: state-based stance ──
    if st == 2 and tag == '':
        if rs_ok:
            return 'HOLD', 'Stage 2, RS>0' + ('' if rs_up else ' (RS below its 10-period SMA)')
        return 'HOLD-WEAK', 'Stage 2 but lagging the benchmark'
    if st == 2:
        return 'HOLD-WATCH', 'Stage 2 pullback below rising SMA'
    if st == 3:
        return 'EXIT-ZONE', 'Stage 3 top: no new buys; holders keep tight stops'
    if st == 4:
        return 'AVOID', 'Stage 4 decline'
    if st == 1:
        if rs_up and pd.notna(pv) and pv > -5:
            return 'WATCH', 'Stage 1 base near SMA with RS improving'
        return 'BASE', 'Stage 1 base'
    return '-', ''


def analyze_ticker(df, bench_w, bench_df, c, newest_date=None, holidays=None):
    """Full analysis for one ticker's processed daily frame. Returns a dict or None."""
    w = to_weekly(df, newest_date, holidays)
    if w.empty or len(w) < c['sma_weeks'] + c['slope_weeks'] + 1:
        return None

    done = w[w['complete']]
    if len(done) < c['sma_weeks'] + c['slope_weeks'] + 1:
        return None
    wc = _classify(done, c)
    wall = _classify(w, c)          # includes the forming week (provisional view)

    closed_bench = bench_w[bench_w['complete']] if bench_w is not None and not bench_w.empty else None
    res_w, rsma_w = _rs(wc, closed_bench, c['rs_length'], c['rs_ma_length'])
    weekly_rs = res_w.iloc[-1]
    res_wall, rsma_wall = _rs(wall, bench_w, c['rs_length'], c['rs_ma_length'])
    daily_rs, daily_avg = _rs_daily_series(df, bench_df, c['rs_length'], c['rs_ma_length'])
    res_d, rsma_d = daily_rs.iloc[-1], daily_avg.iloc[-1]

    use_daily = str(c['rs_timeframe']).upper().startswith('D')

    # Per-daily-row RS history on the same basis that drives the triggers,
    # used to replace the legacy rs_ratio column (see apply_rs_to_frames).
    if use_daily:
        rs_series, rs_ma_series = daily_rs, daily_avg
        # Freeze confirmed triggers at the daily reading on each completed close.
        positions = pd.DatetimeIndex(df['date']).get_indexer(wc['last_date'])
        res_w, rsma_w = rs_series.iloc[positions], rs_ma_series.iloc[positions]
    else:
        rs_series = _weekly_to_daily(df, res_w.values, wc)
        rs_ma_series = _weekly_to_daily(df, rsma_w.values, wc)
    rs, rs_ma = res_w.iloc[-1], rsma_w.iloc[-1]
    rs_p, rs_ma_p = (res_d, rsma_d) if use_daily else (res_wall.iloc[-1], rsma_wall.iloc[-1])

    last, prev = wc.iloc[-1], (wc.iloc[-2] if len(wc) > 1 else None)
    action, reason = _signal_row(last, prev, c, rs, rs_ma)

    # Most recent firm trigger (any of the actionable ones) in completed history
    last_sig, last_sig_date = '', None
    for i in range(len(wc) - 1, max(0, len(wc) - 27), -1):
        a, _ = _signal_row(wc.iloc[i], wc.iloc[i - 1] if i > 0 else None, c,
                           res_w.iloc[i], rsma_w.iloc[i])
        if a in ('BUY', 'BUY?', 'BUY-EXT', 'ADD', 'ADD?', 'SELL', 'TIGHTEN', 'WARN'):
            last_sig, last_sig_date = a, wc.index[i]
            break

    # Provisional: the forming week, judged as if it closed at today's price
    prov, prov_reason = '', ''
    forming = not bool(w['complete'].iloc[-1])
    if forming and len(wall) > 1:
        prov, prov_reason = _signal_row(wall.iloc[-1], wall.iloc[-2], c, rs_p, rs_ma_p)

    # A big price move nobody has explained (after the corporate-actions file's end, or
    # no file): the history may be on two price bases, so no new buy can be trusted.
    why = ''
    if 'corp_action_unresolved' in df.columns and (df['corp_action_unresolved'] == 'Yes').any():
        why = 'Unexplained big price move (refresh corporate_actions/ file) — no new buys'
        if action in ('BUY', 'ADD', 'BUY-EXT', 'BUY?', 'ADD?'):
            action, reason = 'NO-BUY', why
        if prov in ('BUY', 'ADD', 'BUY-EXT', 'BUY?', 'ADD?'):
            prov, prov_reason = 'NO-BUY', why

    close = float(df['close'].iloc[-1])
    sma = float(last['sma'])
    trail = sma * (1 - c['trail_buffer_pct'] / 100.0)

    tail = df.iloc[-20:]
    adv_cr = np.nan
    if 'traded_quantity' in df.columns and len(tail) == 20:
        turnover = tail['close'] * tail['traded_quantity']
        if np.isfinite(turnover).all():
            adv_cr = float(turnover.median() / 1e7)

    return {
        'history_aligned': bool(aligned_history(wc, closed_bench, c).iat[-1]),
        'entry_block': why,
        'max_entry_ext_pct': c['max_entry_ext_pct'],
        'close': close,
        # close of the last COMPLETED week: stops/SELLs are judged on this, not on a mid-week day
        'week_close': float(last['close']),
        'week_close_date': pd.Timestamp(last['last_date']),
        # 30W SMA including the still-forming week (what Friday's close will be measured against)
        'sma30w_forming': float(wall['sma'].iloc[-1]) if forming and pd.notna(wall['sma'].iloc[-1]) else sma,
        'as_of': pd.Timestamp(df['date'].iloc[-1]),
        'week_end': wc.index[-1],
        'forming_week': forming,
        'stage': int(last['stage']),
        'stage_tag': last['stage_tag'],
        'weeks_in_stage': int(last['weeks_in_stage']),
        'sma30w': sma,
        'sma_slope_pct': float(last['sma_slope_pct']),
        'price_vs_sma_pct': (close / sma - 1) * 100 if sma else np.nan,
        'vol_x': float(last['vol_x']) if pd.notna(last['vol_x']) else np.nan,
        'rs': rs, 'rs_ma': rs_ma,
        'rs_w': weekly_rs, 'rs_d': res_d,
        '_rs_series': rs_series, '_rs_ma_series': rs_ma_series,
        'action': action, 'reason': reason,
        'last_signal': last_sig, 'last_signal_week': last_sig_date,
        'provisional': prov, 'provisional_reason': prov_reason,
        'trail_stop': trail,
        'adv_cr': adv_cr,
        'base_stop': df['stop_level'].iloc[-1] if 'stop_level' in df.columns else np.nan,
        'pivot': df['pivot_price'].iloc[-1] if 'pivot_price' in df.columns else np.nan,
    }


def analyze_universe(ticker_data, bench_df, config, holidays=None):
    """Run the engine on every ticker and on the benchmark itself.

    Returns (results: dict ticker -> dict, regime: dict or None)."""
    c = _cfg(config)
    newest = None
    for df in ticker_data.values():
        if df is not None and not df.empty:
            d = pd.to_datetime(df['date']).max()
            newest = d if newest is None or d > newest else newest

    if bench_df is not None and newest is not None:
        # Never let a more recent index supply a future close to a stale stock run.
        bench_df = bench_df.loc[pd.to_datetime(bench_df['date']) <= newest].copy()
        bench_df = bench_df.loc[np.isfinite(bench_df['close']) & (bench_df['close'] > 0)]
    bench_w = benchmark_weekly(bench_df, newest, holidays)
    regime = None
    b_last = None
    if bench_df is not None and len(bench_df) > 0:
        bdf = bench_df.copy()
        regime = analyze_ticker(bdf, None, None, c, newest, holidays)
        # Check the actual last index session independently of stage availability.
        b_last = pd.to_datetime(bdf['date']).max()
        if regime is not None:
            regime['bench_last'], regime['data_last'] = b_last, newest
        if newest is not None and b_last < newest:
            logger.warning(f"{c['benchmark_name']} data ends {b_last:%d-%b-%Y} but prices run to "
                           f"{newest:%d-%b-%Y}: RS and the market regime use the older index close. "
                           f"Re-run later to pick up the missing index day(s).")

    out = {}
    for t, df in ticker_data.items():
        if df is None or df.empty or 'close' not in df.columns:
            continue
        try:
            r = analyze_ticker(df, bench_w, bench_df, c, newest, holidays)
        except Exception as e:  # never lose the report over one ticker
            logger.debug(f"stage_analysis {t}: {e}")
            r = None
        if r:
            out[t] = r
    # Even a short index series can generate RS before its stage is available.
    # Never rely on the existence of a regime object to detect stale data.
    reason = ''
    if b_last is None or regime is None:
        reason = f"{c['benchmark_name']} history missing or too short for a market stage"
    if b_last is not None and newest is not None and b_last < newest:
        reason = f"{c['benchmark_name']} data ends {b_last:%d-%b}: RS not current"
    for r in out.values():
        if reason:
            block_entries(r, reason)
        elif r['as_of'] < newest:
            block_entries(r, 'Missing latest stock close')
        elif not r['history_aligned']:
            block_entries(r, 'Gaps in weekly stock or benchmark closes')
        elif pd.isna(r['adv_cr']) or r['adv_cr'] < c['min_adv_crore']:
            block_entries(r, 'Insufficient or missing traded value')
        elif c['require_rs_positive'] and not (pd.notna(r['rs']) and r['rs'] > 0):
            # A provisional preview has its own RS reading.
            r['entry_block'] = r['entry_block'] or 'Relative strength missing or non-positive'
    logger.info(f"VC Stage Analysis: {len(out)}/{len(ticker_data)} tickers analysed; "
                f"benchmark={'yes' if bench_w is not None else 'MISSING'}")
    return out, regime


def apply_rs_to_frames(ticker_data, results, config):
    """Overwrite the legacy RS columns with Pine RS vs the benchmark so the
    Report, Shortlist, Turnaround and PEAD sheets all read ONE definition.

      rs_ratio  = Pine RS in percent (e.g. +9.1), full history, no look-ahead
      rs_trend  = Improving / Weakening (RS above / below its 10-period SMA)
      rs_signal = Outperform (RS > 0) / Underperform / N/A

    A ticker the engine could not analyse (too little history) or a run with no
    benchmark gets NaN / 'N/A' — downstream filters then fail CLOSED.
    Returns a new dict; the input frames are not mutated.
    """
    out = {}
    for t, df in ticker_data.items():
        if df is None or df.empty:
            out[t] = df
            continue
        df = df.copy()
        r = results.get(t)
        if r is not None:
            rs = r['_rs_series'] * 100.0
            rsm = r['_rs_ma_series'] * 100.0
        else:
            rs = pd.Series(np.nan, index=df.index)
            rsm = rs
        df['rs_ratio'] = rs.values
        df['rs_trend'] = np.where(rs.isna() | rsm.isna(), 'N/A',
                                  np.where(rs > rsm, 'Improving', 'Weakening'))
        df['rs_signal'] = np.where(rs.isna(), 'N/A',
                                   np.where(rs > 0, 'Outperform', 'Underperform'))
        out[t] = df
    return out


class UnavailableHoldings(dict):
    """Empty for display, but cannot be treated as confirmation of zero positions."""
    available = False


def load_holdings(path='holdings.csv'):
    """Optional. CSV with columns: symbol, buy_price[, qty, buy_date]."""
    import os
    if not os.path.exists(path):
        return UnavailableHoldings()
    try:
        h = pd.read_csv(path, keep_default_na=False)
        h.columns = [x.strip().lower() for x in h.columns]
        if "symbol" not in h:
            return UnavailableHoldings()
        out = {}
        for _, r in h.iterrows():
            sym = str(r.get('symbol', '')).strip().upper()
            if not sym and any(str(v).strip() for v in r):
                raise ValueError("Missing holding symbol")
            if sym and not sym.startswith('#'):
                if pd.to_numeric(r.get("qty"), errors="coerce") == 0:
                    continue
                out[sym] = {k: r[k] for k in h.columns if k != 'symbol'}
        return out
    except Exception as e:
        logger.warning(f"Could not read {path}: {e}")
        return UnavailableHoldings()
