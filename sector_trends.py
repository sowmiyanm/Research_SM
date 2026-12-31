"""
Sector Trends — 52-week-high breadth + delivery accumulation by sector.

Purpose: spot which sectors are turning up RIGHT NOW (short-term sector
rotation), then pick the strongest stocks inside them.

Two sheets:

  "Sector Trends"   one row per sector (>= min_stocks names), ranked:
      breadth   % of stocks within 5% of their 52W high — today, 5d ago, 20d ago
      new highs % of stocks that printed a new 52W high in the last 5 / 20 days
      new lows  % that printed a new 52W low in the last 20 days
      accum     high-quality accumulation days per stock (delivery >= 60%,
                volume > average, price not down) — last 5d rate vs prior 20d
      trend     % in VC Stage 2, % with RS > 0 vs the benchmark, median RS
      returns   median stock return 1W / 1M / 3M minus the benchmark
      Signal    LEADING / EMERGING / FADING / LAGGING (rules below)
    plus a 20-day heat-map of "% near 52W high" so the trend is visible.

  "Sector 52W Highs"  stocks that made a new 52W high in the last 5 sessions,
      sector signal alongside, RS and VC action — the short-term play list.

Everything is computed from the daily data already in memory (adjusted
prices), so daily runs need no extra history storage: the 20-day trend is
recomputed from scratch every run.

Signal rules — BREADTH-based (transparent; tune in config "sector_trends").
Excess return vs the benchmark is shown and feeds the score, but does not set
the label: in a large-cap-led rally almost every mid/small sector's median
stock lags the index, which would mark everything FADING.
  FADING    near-high breadth down >= delta_pp vs 20d ago, OR a leading
            sector losing >= delta_pp in the last 5 days
  LEADING   >= leading_near_high_pct of the sector near 52W highs and breadth
            not falling vs 20d ago
  EMERGING  near-high breadth up >= delta_pp vs 20d ago, OR new-high breadth
            (5d) >= emerging_newhigh_pct
  LAGGING   everything else
"""

import logging
import numpy as np
import pandas as pd
from openpyxl.styles import PatternFill, Font, Alignment
from openpyxl.utils import get_column_letter
from openpyxl.formatting.rule import ColorScaleRule

logger = logging.getLogger(__name__)

DEFAULTS = {
    'enabled': True,
    'min_stocks': 5,              # sectors smaller than this are not ranked
    'near_high_pct': 5.0,         # "near 52W high" = close within this % of it
    'hq_delivery_pct': 60.0,      # high-quality accumulation day threshold
    'heatmap_days': 20,
    'leading_near_high_pct': 30.0,
    'emerging_delta_pp': 10.0,
    'emerging_newhigh_pct': 10.0,
    'highs_list_days': 5,
    'highs_min_adv_crore': 3,
    # "Top accumulated stocks to study": ranked by high-quality accumulation
    # days (delivery >= hq_delivery_pct, volume above average, price not down)
    # in the last accum_days sessions. Stage-4 names are left out.
    'accum_days': 20,
    'accum_min_days': 3,          # need at least this many HQ days to be listed
    'accum_top_n': 30,            # rows in the study list
    'accum_per_sector': 3,        # names shown per sector on Sector Trends
}

_B = Font(bold=True)
_BW = Font(bold=True, color='FFFFFF')
_HDR = PatternFill(start_color='CCCCCC', end_color='CCCCCC', fill_type='solid')
_SIG_FILL = {
    'LEADING': ('00B050', 'FFFFFF'), 'EMERGING': ('92D050', None),
    'FADING': ('F4B084', None), 'LAGGING': ('D9D9D9', None),
}
_C = Alignment(horizontal='center', vertical='center')


def _cfg(config):
    c = dict(DEFAULTS)
    c.update((config or {}).get('sector_trends', {}) or {})
    return c


def _fill(cell, hex_bg, font_color=None):
    cell.fill = PatternFill(start_color=hex_bg, end_color=hex_bg, fill_type='solid')
    cell.font = Font(bold=True, color=font_color) if font_color else _B


def _stock_flags(df, c):
    """Per-day flags for one stock, indexed by normalised date."""
    d = df.copy()
    d['date'] = pd.to_datetime(d['date']).dt.normalize()
    d = d.set_index('date').sort_index()
    d = d[~d.index.duplicated(keep='last')]      # a duplicated day would crash reindex()
    hi = d['high'] if 'high' in d.columns else d['close']
    lo = d['low'] if 'low' in d.columns else d['close']
    # 52W window = 252 sessions; require ~a full year so IPOs don't spam highs
    hi52 = hi.rolling(252, min_periods=240).max()
    prior_hi = hi.shift(1).rolling(251, min_periods=239).max()
    prior_lo = lo.shift(1).rolling(251, min_periods=239).min()
    up = d['close'].diff().fillna(0) >= 0
    hv = d['is_high_vol'] == 'Yes' if 'is_high_vol' in d.columns else pd.Series(False, index=d.index)
    dl = d['delivery_pct'] if 'delivery_pct' in d.columns else pd.Series(np.nan, index=d.index)
    f = pd.DataFrame({
        'valid': hi52.notna(),
        'near_high': d['close'] >= hi52 * (1 - c['near_high_pct'] / 100.0),
        'new_high': prior_hi.notna() & (hi >= prior_hi),
        'new_low': prior_lo.notna() & (lo <= prior_lo),
        'hq_accum': (dl >= c['hq_delivery_pct']) & hv & up,
        'close': d['close'],
        'hi52': hi52,
    })
    return f


def compute(ticker_data, results, benchmark_df, metadata, config, stale=(), strict_rs=True):
    """Returns (sector_table: DataFrame, heat: DataFrame, highs: DataFrame, dates)."""
    c = _cfg(config)
    stale = set(stale or ())

    # Universe trading calendar = union of dates; last 66 + buffer sessions
    all_dates = set()
    for df in ticker_data.values():
        if df is not None and not df.empty:
            all_dates.update(pd.to_datetime(df['date']).dt.normalize().tolist())
    cal = sorted(all_dates)
    if len(cal) < 70:
        return None
    # "Today" = the latest date that at least half the stocks have. Using the absolute
    # newest date let ONE ticker that is a day ahead make every other stock look invalid
    # (whole sectors vanished from the ranking).
    last_dates = [pd.to_datetime(df['date']).max().normalize() for df in ticker_data.values()
                  if df is not None and not df.empty]
    need = 0.5 * len(last_dates)
    T_ok = [d for d in cal if sum(ld >= d for ld in last_dates) >= need]
    cal = pd.DatetimeIndex([d for d in cal if d <= (max(T_ok) if T_ok else cal[-1])])
    T = cal[-1]
    look = cal[-c['heatmap_days']:]                  # heat-map window
    d5, d20, d22, d66 = cal[-6], cal[-21], cal[-23], cal[-67]

    bench_ret = {}
    if benchmark_df is not None and len(benchmark_df):
        b = benchmark_df.copy()
        b['date'] = pd.to_datetime(b['date']).dt.normalize()
        bs = b.set_index('date')['close'].sort_index().reindex(cal).ffill()
        for k, d0 in (('1W', d5), ('1M', d22), ('3M', d66)):
            bench_ret[k] = (bs[T] / bs[d0] - 1) * 100 if pd.notna(bs[d0]) and bs[d0] else np.nan

    per_stock = []
    for t, df in ticker_data.items():
        if df is None or df.empty or t in stale:
            continue
        if 'corp_action_unresolved' in df.columns and (df['corp_action_unresolved'] == 'Yes').any():
            continue      # broken price series fakes highs/lows
        sector = metadata.get(t, {}).get('department', 'Unknown') or 'Unknown'
        f = _stock_flags(df, c).reindex(cal)
        for col in ('valid', 'near_high', 'new_high', 'new_low', 'hq_accum'):
            f[col] = f[col].astype('boolean').fillna(False).astype(bool)
        cl = f['close'].ffill()
        rets = {k: ((cl[T] / cl[d0] - 1) * 100 if pd.notna(cl[d0]) and cl[d0] else np.nan)
                for k, d0 in (('1W', d5), ('1M', d22), ('3M', d66))}
        r = results.get(t, {}) if results else {}
        ad = c['accum_days']
        last = df.iloc[-1]
        tail = df.iloc[-20:]
        adv = float((tail['close'] * tail['traded_quantity']).median() / 1e7) \
            if 'traded_quantity' in df.columns else np.nan
        per_stock.append({
            'ticker': t, 'sector': sector, 'flags': f, 'rets': rets, 'adv': adv,
            'stage2': r.get('stage') == 2, 'rs': r.get('rs', np.nan),
            'blocked': bool(r.get('entry_block')), 'action': r.get('action', ''), 'has_vc': bool(r), 'vc_stage': r.get('stage', 0),
            'hq_n': int(f.loc[cal[-ad:], 'hq_accum'].sum()),
            'hq5_n': int(f.loc[cal[-5:], 'hq_accum'].sum()),
            'dl10': last.get('deliv_avg_10d', np.nan), 'dl30': last.get('deliv_avg_30d', np.nan),
        })

    # ── Sector aggregation ──
    rows, heat = [], {}
    sectors = {}
    for s in per_stock:
        sectors.setdefault(s['sector'], []).append(s)

    for sec, members in sectors.items():
        valid_T = [m for m in members if m['flags'].at[T, 'valid']]
        n = len(valid_T)
        if n == 0:
            continue

        def pct_at(day, col):
            v = [m for m in members if m['flags'].at[day, 'valid']]
            return 100.0 * sum(bool(m['flags'].at[day, col]) for m in v) / len(v) if v else np.nan

        def pct_any(col, days):
            win = cal[-days:]
            return 100.0 * sum(bool(m['flags'].loc[win, col].any()) for m in valid_T) / n

        hq5 = np.mean([m['flags'].loc[cal[-5:], 'hq_accum'].sum() / 5.0 for m in members])
        hq20 = np.mean([m['flags'].loc[cal[-25:-5], 'hq_accum'].sum() / 20.0 for m in members])
        vc = [m for m in members if m['has_vc']]
        rs_vals = [m['rs'] for m in vc if pd.notna(m['rs'])]
        ex = {k: np.nanmedian([m['rets'][k] for m in members]) - bench_ret.get(k, np.nan)
              if bench_ret else np.nan for k in ('1W', '1M', '3M')}
        row = {
            'sector': sec, 'n': len(members), 'n52': n,
            'near_now': pct_at(T, 'near_high'),
            'near_5d': pct_at(d5, 'near_high'),
            'near_20d': pct_at(d20, 'near_high'),
            'newhi_5d': pct_any('new_high', 5),
            'newhi_20d': pct_any('new_high', 20),
            'newlo_20d': pct_any('new_low', 20),
            'hq5': hq5, 'hq20': hq20,
            'accum_ratio': (hq5 / hq20) if hq20 > 0 else (np.inf if hq5 > 0 else np.nan),
            'stage2_pct': 100.0 * sum(m['stage2'] for m in vc) / len(vc) if vc else np.nan,
            'rs_pos_pct': 100.0 * sum(1 for v in rs_vals if v > 0) / len(rs_vals) if rs_vals else np.nan,
            'rs_med': float(np.median(rs_vals)) if rs_vals else np.nan,
            'ex1w': ex['1W'], 'ex1m': ex['1M'], 'ex3m': ex['3M'],
            'ranked': len(members) >= c['min_stocks'],
        }
        cand = [m for m in members if m['hq_n'] >= c['accum_min_days'] and m['vc_stage'] != 4
                and not (pd.notna(m['adv']) and m['adv'] < c['highs_min_adv_crore'])]
        if strict_rs:
            cand = [m for m in cand if pd.notna(m['rs']) and m['rs'] > 0]
        cand.sort(key=lambda m: (m['hq_n'], m['hq5_n'], m['dl10'] if pd.notna(m['dl10']) else 0),
                  reverse=True)
        row['top_accum'] = ', '.join(f"{m['ticker']}({m['hq_n']})" for m in cand[:c['accum_per_sector']])
        row['d_near_20'] = row['near_now'] - row['near_20d']
        row['d_near_5'] = row['near_now'] - row['near_5d']

        # Signal (breadth-based; see module docstring)
        dpp = c['emerging_delta_pp']
        lead = row['near_now'] >= c['leading_near_high_pct']
        if row['d_near_20'] <= -dpp or (lead and row['d_near_5'] <= -dpp):
            sig = 'FADING'
        elif lead and row['d_near_20'] >= 0:
            sig = 'LEADING'
        elif row['d_near_20'] >= dpp or row['newhi_5d'] >= c['emerging_newhigh_pct']:
            sig = 'EMERGING'
        else:
            sig = 'LAGGING'
        row['signal'] = sig
        rows.append(row)

        heat[sec] = [pct_at(d, 'near_high') for d in look]

    tab = pd.DataFrame(rows)
    if tab.empty:
        return None

    # Composite score: percentile ranks, so units don't matter
    def pr(col, asc=True):
        return tab[col].rank(pct=True, ascending=asc).fillna(0.5) * 100
    tab['score'] = (0.25 * pr('near_now') + 0.20 * pr('d_near_20') + 0.15 * pr('newhi_20d')
                    + 0.10 * pr('stage2_pct') + 0.10 * pr('rs_pos_pct')
                    + 0.10 * pr('accum_ratio') + 0.10 * pr('ex1m'))
    order = {'LEADING': 0, 'EMERGING': 1, 'LAGGING': 2, 'FADING': 3}
    tab['_o'] = tab['signal'].map(order)
    tab = tab.sort_values(['ranked', '_o', 'score'], ascending=[False, True, False]).drop(columns='_o')

    heat_df = pd.DataFrame(heat, index=look).T.reindex(tab['sector'])

    # ── New-high stock list ──
    sig_of = dict(zip(tab['sector'], tab['signal']))
    win = cal[-c['highs_list_days']:]
    highs = []
    for s in per_stock:
        f = s['flags']
        if not f.loc[win, 'new_high'].any():
            continue
        if pd.notna(s['adv']) and s['adv'] < c['highs_min_adv_crore']:
            continue
        last_hi = f.loc[win][f.loc[win, 'new_high']].index.max()
        highs.append({
            'ticker': s['ticker'], 'sector': s['sector'], 'sector_signal': sig_of.get(s['sector'], ''),
            'close': f.at[T, 'close'], 'hi52': f.at[T, 'hi52'],
            'off_high': (f.at[T, 'close'] / f.at[T, 'hi52'] - 1) * 100 if pd.notna(f.at[T, 'hi52']) else np.nan,
            'last_new_high': last_hi,
            'blocked': s['blocked'], 'n_new_high_20d': int(f.loc[cal[-20:], 'new_high'].sum()),
            'ret1m': s['rets']['1M'], 'rs': s['rs'], 'action': s['action'], 'adv': s['adv'],
            'hq_n': s['hq_n'],
        })
    highs_df = pd.DataFrame(highs)
    if not highs_df.empty:
        highs_df['_o'] = highs_df['sector_signal'].map(order).fillna(9)
        highs_df = highs_df.sort_values(['_o', 'sector', 'rs'], ascending=[True, True, False]).drop(columns='_o')

    # ── Top accumulated stocks to study (whole universe) ──
    acc = []
    for s in per_stock:
        if s['hq_n'] < c['accum_min_days'] or s['vc_stage'] == 4:
            continue
        if pd.notna(s['adv']) and s['adv'] < c['highs_min_adv_crore']:
            continue
        f = s['flags']
        acc.append({
            'ticker': s['ticker'], 'sector': s['sector'], 'sector_signal': sig_of.get(s['sector'], ''),
            'hq_n': s['hq_n'], 'hq5_n': s['hq5_n'], 'dl10': s['dl10'], 'dl30': s['dl30'],
            'off_high': (f.at[T, 'close'] / f.at[T, 'hi52'] - 1) * 100 if pd.notna(f.at[T, 'hi52']) else np.nan,
            'ret1m': s['rets']['1M'], 'rs': s['rs'], 'action': s['action'], 'adv': s['adv'],
            'vc_stage': s['vc_stage'],
            'playable': not s['blocked'] and ((pd.notna(s['rs']) and s['rs'] > 0) or not strict_rs),
        })
    acc_df = pd.DataFrame(acc)
    if not acc_df.empty:
        acc_df['_dl'] = acc_df['dl10'].fillna(0)
        acc_df = (acc_df.sort_values(['playable', 'hq_n', 'hq5_n', '_dl'], ascending=False)
                  .drop(columns='_dl').head(c['accum_top_n']))
    return tab, heat_df, highs_df, cal, bench_ret, acc_df


def build_sheets(wb, ticker_data, results, benchmark_df, metadata, config, stale=(),
                 bench_name='Nifty 500', strict_rs=True, insert_at=None, quality_fn=None):
    c = _cfg(config)
    if not c['enabled']:
        return
    out = compute(ticker_data, results, benchmark_df, metadata, config, stale, strict_rs)
    if out is None:
        logger.warning("Sector Trends: not enough data")
        return
    tab, heat, highs, cal, bench_ret, acc = out
    T = cal[-1]

    # ═════════ Sheet 1: Sector Trends ═════════
    ws = wb.create_sheet("Sector Trends", insert_at) if insert_at is not None else wb.create_sheet("Sector Trends")
    counts = tab[tab['ranked']]['signal'].value_counts().to_dict()
    ws.cell(row=1, column=1, value=(
        f"SECTOR TRENDS — 52W-high breadth + accumulation, as of {T:%d-%b-%Y}   |   "
        + '  '.join(f"{k}: {counts.get(k, 0)}" for k in ('LEADING', 'EMERGING', 'LAGGING', 'FADING'))
        + (f"   |   {bench_name} 1W {bench_ret.get('1W', np.nan):+.1f}%  1M {bench_ret.get('1M', np.nan):+.1f}%"
           f"  3M {bench_ret.get('3M', np.nan):+.1f}%" if bench_ret else f"   |   ⚠ {bench_name} unavailable — excess returns N/A")
    )).font = Font(bold=True, size=14)
    ws.cell(row=2, column=1, value=(
        f"Near High = close within {c['near_high_pct']:.0f}% of 52W high. New High/Low = printed a new 52W extreme in the window. "
        f"HQ Accum = days with delivery ≥{c['hq_delivery_pct']:.0f}%, volume above average, price not down (per stock per day); "
        "Accum x = last-5d rate ÷ prior-20d rate (>1 = accumulation accelerating). "
        f"Excess = median stock return − {bench_name}. "
        f"LEADING: ≥{c['leading_near_high_pct']:.0f}% near highs, breadth not falling vs 20d.  "
        f"EMERGING: near-high breadth +{c['emerging_delta_pp']:.0f}pp vs 20d ago or ≥{c['emerging_newhigh_pct']:.0f}% new highs in 5d.  "
        f"FADING: breadth −{c['emerging_delta_pp']:.0f}pp vs 20d (or vs 5d for a leading sector).  "
        "Score (ranking within signal) also weighs Stage 2 %, RS>0 %, accumulation and 1M excess return.  "
        f"Sectors with < {c['min_stocks']} stocks are listed last, unranked."
    )).font = Font(italic=True, size=10)

    headers = ['Rank', 'Sector', 'Signal', 'Score', 'Stocks',
               'Near High %', 'Δ 5d (pp)', 'Δ 20d (pp)', 'New High 5d %', 'New High 20d %',
               'New Low 20d %', 'HQ Accum 5d', 'HQ Accum 20d', 'Accum x',
               'Stage 2 %', f'RS>0 vs {bench_name} %', 'Median RS %',
               'Excess 1W %', 'Excess 1M %', 'Excess 3M %',
               f"Top Accumulated (HQ days / {c['accum_days']}d)"]
    hdr = 4
    for i, h in enumerate(headers, 1):
        cell = ws.cell(row=hdr, column=i, value=h)
        cell.font = _B; cell.fill = _HDR
        cell.alignment = Alignment(horizontal='center', vertical='center', wrap_text=True)

    def put(r, col, v, fmt=None):
        if isinstance(v, (float, np.floating)) and not np.isfinite(v):
            v = None
        cell = ws.cell(row=r, column=col, value=v)
        if fmt and v is not None:
            cell.number_format = fmt
        cell.alignment = _C
        return cell

    rank = 0
    for i, (_, r) in enumerate(tab.iterrows()):
        ri = hdr + 1 + i
        if r['ranked']:
            rank += 1
            put(ri, 1, rank)
        ws.cell(row=ri, column=2, value=r['sector']).font = _B
        sc = put(ri, 3, r['signal'] if r['ranked'] else f"({r['signal']})")
        if r['ranked'] and r['signal'] in _SIG_FILL:
            _fill(sc, *_SIG_FILL[r['signal']])
        put(ri, 4, round(r['score']), '0')
        put(ri, 5, int(r['n']), '0')
        put(ri, 6, r['near_now'] / 100, '0%')
        for col, k in ((7, 'd_near_5'), (8, 'd_near_20')):
            cell = put(ri, col, r[k], '+0;-0;0')
            if pd.notna(r[k]) and abs(r[k]) >= c['emerging_delta_pp']:
                _fill(cell, 'C6E0B4' if r[k] > 0 else 'F8CBAD')
        put(ri, 9, r['newhi_5d'] / 100, '0%')
        put(ri, 10, r['newhi_20d'] / 100, '0%')
        put(ri, 11, r['newlo_20d'] / 100, '0%')
        put(ri, 12, r['hq5'], '0.00')
        put(ri, 13, r['hq20'], '0.00')
        ax = r['accum_ratio']
        cell = put(ri, 14, None if (pd.isna(ax) or np.isinf(ax)) else ax, '0.0')
        if np.isinf(ax) if pd.notna(ax) else False:
            cell.value = 'new'
        if pd.notna(ax) and (np.isinf(ax) or ax >= 1.5):
            _fill(cell, 'C6E0B4')
        put(ri, 15, r['stage2_pct'] / 100 if pd.notna(r['stage2_pct']) else None, '0%')
        put(ri, 16, r['rs_pos_pct'] / 100 if pd.notna(r['rs_pos_pct']) else None, '0%')
        put(ri, 17, r['rs_med'] if pd.notna(r['rs_med']) else None, '+0.0%;-0.0%')
        for col, k in ((18, 'ex1w'), (19, 'ex1m'), (20, 'ex3m')):
            cell = put(ri, col, r[k] / 100 if pd.notna(r[k]) else None, '+0.0%;-0.0%')
            if pd.notna(r[k]):
                _fill(cell, 'E2EFDA' if r[k] > 0 else 'FCE4EC')
                cell.font = Font(bold=False)
        ws.cell(row=ri, column=21, value=r.get('top_accum') or None).font = _B
    last = hdr + len(tab)

    # Colour scales on the breadth columns
    for col in ('F', 'I', 'J', 'O', 'P'):
        ws.conditional_formatting.add(f"{col}{hdr + 1}:{col}{last}", ColorScaleRule(
            start_type='num', start_value=0, start_color='FFFFFF',
            end_type='max', end_color='63BE7B'))
    ws.conditional_formatting.add(f"K{hdr + 1}:K{last}", ColorScaleRule(
        start_type='num', start_value=0, start_color='FFFFFF', end_type='max', end_color='F8696B'))
    ws.auto_filter.ref = f"A{hdr}:{get_column_letter(len(headers))}{last}"
    ws.freeze_panes = f"C{hdr + 1}"
    for i, w in enumerate([5, 28, 11, 6, 6, 8, 7, 7, 8, 8, 8, 8, 8, 7, 7, 9, 8, 8, 8, 8, 46], 1):
        ws.column_dimensions[get_column_letter(i)].width = w

    # ── Heat-map: % near 52W high, last N sessions ──
    hm = last + 3
    ws.cell(row=hm, column=1, value=f"TREND — % of sector within {c['near_high_pct']:.0f}% of its 52W high, "
                                    f"last {len(heat.columns)} sessions (rising colour = sector breaking out)").font = Font(bold=True, size=12)
    ws.cell(row=hm + 1, column=2, value='Sector').font = _B
    for j, d in enumerate(heat.columns):
        cell = ws.cell(row=hm + 1, column=3 + j, value=d.strftime('%d-%b'))
        cell.font = _B; cell.alignment = Alignment(horizontal='center', text_rotation=90)
    for i, (sec, vals) in enumerate(heat.iterrows()):
        ri = hm + 2 + i
        ws.cell(row=ri, column=2, value=sec)
        for j, v in enumerate(vals):
            cell = ws.cell(row=ri, column=3 + j, value=None if pd.isna(v) else round(v / 100, 3))
            cell.number_format = '0%'
            cell.alignment = _C
    if len(heat):
        rng = f"C{hm + 2}:{get_column_letter(2 + len(heat.columns))}{hm + 1 + len(heat)}"
        ws.conditional_formatting.add(rng, ColorScaleRule(
            start_type='num', start_value=0, start_color='F8696B',
            mid_type='num', mid_value=0.2, mid_color='FFEB84',
            end_type='num', end_value=0.6, end_color='63BE7B'))

    # ═════════ Sheet 2: Sector 52W Highs ═════════
    pos = (wb.sheetnames.index("Sector Trends") + 1) if "Sector Trends" in wb.sheetnames else None
    wh = wb.create_sheet("Sector 52W Highs", pos) if pos is not None else wb.create_sheet("Sector 52W Highs")
    n_h = 0 if highs is None else len(highs)
    wh.cell(row=1, column=1, value=(
        f"NEW 52-WEEK HIGHS — last {c['highs_list_days']} sessions, ADV ≥ {c['highs_min_adv_crore']} cr "
        f"({n_h} stocks), grouped by sector signal")).font = Font(bold=True, size=14)
    wh.cell(row=2, column=1, value=(
        "Short-term play: favour names in LEADING / EMERGING sectors. "
        + (f"Strict RS rule: only RS > 0 vs {bench_name} is playable — RS ≤ 0 rows are greyed. " if strict_rs else "")
        + "'VC Action' is the weekly Stage-Analysis stance from the Signals sheet (BUY/HOLD etc.); "
          "a new high in a Stage 3/4 name is a bounce, not a trend.")).font = Font(italic=True, size=10)
    h2 = ['STOCK', 'Sector', 'Sector Signal', 'Close', '52W High', 'Off High %', 'Last New High',
          'New Highs (20d)', 'Return 1M %', f'RS {bench_name} %', 'VC Action', 'ADV cr',
          'Quality', 'Fundamentals', f"HQ Accum ({c['accum_days']}d)"]
    for i, h in enumerate(h2, 1):
        cell = wh.cell(row=4, column=i, value=h)
        cell.font = _B; cell.fill = _HDR
        cell.alignment = Alignment(horizontal='center', vertical='center', wrap_text=True)
    grey = PatternFill(start_color='EDEDED', end_color='EDEDED', fill_type='solid')
    if highs is not None and len(highs):
        for i, (_, r) in enumerate(highs.iterrows()):
            ri = 5 + i
            vals = [r['ticker'], r['sector'], r['sector_signal'], r['close'], r['hi52'],
                    r['off_high'] / 100 if pd.notna(r['off_high']) else None,
                    r['last_new_high'].strftime('%d-%b') if pd.notna(r['last_new_high']) else None,
                    r['n_new_high_20d'],
                    r['ret1m'] / 100 if pd.notna(r['ret1m']) else None,
                    r['rs'] if pd.notna(r['rs']) else None, r['action'], r['adv']]
            fmts = [None, None, None, '0.00', '0.00', '+0.0%;-0.0%', None, '0', '+0.0%;-0.0%',
                    '+0.0%;-0.0%', None, '0.0']
            playable = not r['blocked'] and ((pd.notna(r['rs']) and r['rs'] > 0) or not strict_rs)
            for j, (v, f) in enumerate(zip(vals, fmts), 1):
                if isinstance(v, (float, np.floating)) and not np.isfinite(v):
                    v = None
                cell = wh.cell(row=ri, column=j, value=v)
                if f and v is not None:
                    cell.number_format = f
                cell.alignment = _C
                if not playable:
                    cell.fill = grey
            wh.cell(row=ri, column=1).font = _B
            if quality_fn:
                q, line, _ = quality_fn(r['ticker'])
                if q:
                    qc = wh.cell(row=ri, column=13, value=q)
                    qc.alignment = _C
                    spec = {'STRONG': ('00B050', 'FFFFFF'), 'OK': ('E2EFDA', None),
                            'WEAK': ('FF6B6B', 'FFFFFF')}.get(q)
                    if spec and playable:
                        _fill(qc, *spec)
                    elif not playable:
                        qc.fill = grey
                    lc = wh.cell(row=ri, column=14, value=line or None)
                    if not playable:
                        lc.fill = grey
            hc = wh.cell(row=ri, column=15, value=int(r['hq_n']))
            hc.alignment = _C
            if not playable:
                hc.fill = grey
            elif r['hq_n'] >= c['accum_min_days']:
                _fill(hc, 'C6E0B4')
            if playable and r['sector_signal'] in _SIG_FILL:
                _fill(wh.cell(row=ri, column=3), *_SIG_FILL[r['sector_signal']])
        wh.auto_filter.ref = f"A4:{get_column_letter(len(h2))}{4 + len(highs)}"
    wh.freeze_panes = 'B5'

    # ── Top accumulated stocks to study (below the new-highs table) ──
    start = 4 + n_h + 4
    n_a = 0 if acc is None else len(acc)
    wh.cell(row=3, column=1, value=(
        f"▼ TOP {n_a} ACCUMULATED STOCKS TO STUDY start at row {start}")).font = Font(bold=True, color='1F4E79')
    wh.cell(row=start - 1, column=1, value=(
        f"TOP ACCUMULATED STOCKS TO STUDY — most high-quality accumulation days in the last "
        f"{c['accum_days']} sessions (delivery ≥ {c['hq_delivery_pct']:.0f}%, volume above average, "
        f"price not down). Stage-4 names excluded; ADV ≥ {c['highs_min_adv_crore']} cr."
        + (f" Grey = RS ≤ 0 vs {bench_name} (not playable)." if strict_rs else "")
        + " These are research leads — institutions may be building positions; wait for a "
          "Signals BUY/ADD before acting.")).font = Font(bold=True, size=12)
    h3 = ['STOCK', 'Sector', 'Sector Signal', f"HQ days ({c['accum_days']}d)", 'HQ days (5d)',
          'Dlv 10d %', 'Dlv 30d %', 'Off High %', 'Return 1M %', f'RS {bench_name} %', 'VC Action',
          'ADV cr', 'Quality', 'Fundamentals']
    for i, h in enumerate(h3, 1):
        cell = wh.cell(row=start, column=i, value=h)
        cell.font = _B; cell.fill = _HDR
        cell.alignment = Alignment(horizontal='center', vertical='center', wrap_text=True)
    if acc is not None and n_a:
        for i, (_, r) in enumerate(acc.iterrows()):
            ri = start + 1 + i
            vals = [r['ticker'], r['sector'], r['sector_signal'], int(r['hq_n']), int(r['hq5_n']),
                    r['dl10'] / 100 if pd.notna(r['dl10']) else None,
                    r['dl30'] / 100 if pd.notna(r['dl30']) else None,
                    r['off_high'] / 100 if pd.notna(r['off_high']) else None,
                    r['ret1m'] / 100 if pd.notna(r['ret1m']) else None,
                    r['rs'] if pd.notna(r['rs']) else None, r['action'], r['adv']]
            fmts = [None, None, None, '0', '0', '0%', '0%', '+0.0%;-0.0%', '+0.0%;-0.0%',
                    '+0.0%;-0.0%', None, '0.0']
            for j, (v, f) in enumerate(zip(vals, fmts), 1):
                if isinstance(v, (float, np.floating)) and not np.isfinite(v):
                    v = None
                cell = wh.cell(row=ri, column=j, value=v)
                if f and v is not None:
                    cell.number_format = f
                cell.alignment = _C
                if not r['playable']:
                    cell.fill = grey
            wh.cell(row=ri, column=1).font = _B
            if r['playable']:
                _fill(wh.cell(row=ri, column=4), 'C6E0B4')
                if r['sector_signal'] in _SIG_FILL:
                    _fill(wh.cell(row=ri, column=3), *_SIG_FILL[r['sector_signal']])
            if quality_fn:
                q, line, _ = quality_fn(r['ticker'])
                if q:
                    qc = wh.cell(row=ri, column=13, value=q)
                    qc.alignment = _C
                    spec = {'STRONG': ('00B050', 'FFFFFF'), 'OK': ('E2EFDA', None),
                            'WEAK': ('FF6B6B', 'FFFFFF')}.get(q)
                    if spec and r['playable']:
                        _fill(qc, *spec)
                    lc = wh.cell(row=ri, column=14, value=line or None)
                    if not r['playable']:
                        qc.fill = grey; lc.fill = grey
    else:
        wh.cell(row=start + 1, column=1, value="No stocks met the accumulation threshold this run.")

    for i, w in enumerate([13, 24, 11, 10, 10, 8, 9, 8, 9, 10, 11, 7, 9, 44, 9], 1):
        wh.column_dimensions[get_column_letter(i)].width = w
    logger.info(f"Sector Trends: {int(tab['ranked'].sum())} ranked sectors, {n_h} new-high stocks")
    return {"sectors": tab, "highs": highs, "accumulated": acc}
