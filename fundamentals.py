"""
Fundamentals from a Kite Screener export (Zerodha) — adds a Quality label.

HOW TO REFRESH (once per results season, ~5 min):
  Kite web -> Screener tab -> universe "All stocks" -> show the columns
  P/E Ratio, Return on Equity, Debt to Equity, Revenue Growth YoY (%),
  Profit Growth YoY (%), Free Cash Flow, Dividend Yield, Market Cap (Cr), Sector
  -> download -> drop the CSV into  fundamentals_drop/.
  The NEWEST .csv in that folder is used on every run. Nothing else to do.

DATA QUIRKS IN THE KITE EXPORT (handled here):
  * Missing values are exported as 0. For P/E, ROE, revenue growth, profit
    growth and FCF an exact 0 is treated as "unknown" (P/E 0 usually means
    loss-making). Debt/Equity 0 and Dividend Yield 0 are kept: debt-free and
    non-dividend companies are common and real.
  * Symbols carry a series suffix for non-EQ series (e.g. MONOMARK-BE); it is
    stripped. Renamed symbols can be mapped via config fundamentals.aliases.

QUALITY LABEL (growth + profitability + balance sheet; valuation is shown
but deliberately NOT scored — this is a momentum system and leaders are
rarely cheap):
  check                 pass                 red flag
  Profit growth YoY     >= 20%               < 0%
  Revenue growth YoY    >= 10%               < 0%
  ROE                   >= 15%               < 8%
  Debt / Equity         <= 1.0               > 2.0 or negative (neg. equity)
  Free cash flow        > 0                  —
  (Banks / NBFC / insurance / other lenders: D/E and FCF are not meaningful
   and are skipped.)

  STRONG  no red flags and passes >= all-but-one of the known checks (min 3)
  WEAK    2+ red flags
  OK      everything else
  N/A     fewer than 3 checks could be evaluated (data missing)
"""

import glob
import re
import logging
import os
from datetime import datetime

import numpy as np
import pandas as pd

logger = logging.getLogger(__name__)

HERE = os.path.dirname(os.path.abspath(__file__))

DEFAULTS = {
    'enabled': True,
    'drop_dir': 'fundamentals_drop',
    'stale_days': 120,               # warn if the export is older than this
    'profit_growth_pass': 20.0, 'profit_growth_red': 0.0,
    'revenue_growth_pass': 10.0, 'revenue_growth_red': 0.0,
    'roe_pass': 15.0, 'roe_red': 8.0,
    'de_pass': 1.0, 'de_red': 2.0,
    # Block BUY/ADD for WEAK quality (shows NO-BUY instead). Off by default:
    # the label is informational until you decide to make it a hard rule.
    'block_weak': False,
    'aliases': {},                   # {"OUR_TICKER": "KITE_SYMBOL"}
}

COLS = {
    'pe': 'P/E Ratio', 'roe': 'Return on Equity', 'de': 'Debt to Equity',
    'rev_g': 'Revenue Growth YoY (%)', 'prof_g': 'Profit Growth YoY (%)',
    'fcf': 'Free Cash Flow', 'div_y': 'Dividend Yield', 'mcap_cr': 'Market Cap (Cr)',
    'k_sector': 'Sector',
}
ZERO_IS_MISSING = ('pe', 'roe', 'rev_g', 'prof_g', 'fcf')
FIN_WORDS = ('bank', 'financ', 'insurance', 'nbfc', 'microfinance', 'lending', 'broking',
             'gold loan', 'asset management', 'depositor', 'fintech', 'rating', 'exchange', 'wealth')


def _cfg(config):
    c = dict(DEFAULTS)
    c.update((config or {}).get('fundamentals', {}) or {})
    return c


def export_date(path):
    """A checkout changes mtime. Prefer the date in a dated export filename."""
    match = re.search(r'(?<!\d)\d{4}-\d{2}-\d{2}(?!\d)', os.path.basename(path))
    if match:
        try:
            return datetime.strptime(match.group(), '%Y-%m-%d')
        except ValueError:
            pass
    return datetime.fromtimestamp(os.path.getmtime(path))


def latest_file(config=None):
    c = _cfg(config)
    d = c['drop_dir'] if os.path.isabs(c['drop_dir']) else os.path.join(HERE, c['drop_dir'])
    files = glob.glob(os.path.join(d, '*.csv'))
    return max(files, key=lambda p: (export_date(p).date(), os.path.getmtime(p), p)) if files else None


def load(config=None):
    """Returns (data: {symbol: dict}, meta: dict). Empty dict if no export."""
    c = _cfg(config)
    meta = {'file': None, 'as_of': None, 'stale': False, 'n': 0}
    if not c['enabled']:
        return {}, meta
    path = latest_file(config)
    if not path:
        logger.info("Fundamentals: no export in fundamentals_drop/ — Quality column will be blank")
        return {}, meta
    try:
        df = pd.read_csv(path)
    except Exception as e:
        logger.warning(f"Fundamentals: could not read {path}: {e}")
        return {}, meta
    if 'Instrument' not in df.columns:
        logger.warning(f"Fundamentals: {os.path.basename(path)} has no 'Instrument' column — "
                       f"is this a Kite Screener export?")
        return {}, meta

    # Kite renames columns now and then. A silently-missing column would quietly change
    # the Quality labels (WEAK fell from 132 to 38 in a test), so match leniently and
    # refuse to grade at all if a column the grading depends on is gone.
    norm = {str(col).strip().lower(): col for col in df.columns}
    df = df.rename(columns={norm[v.strip().lower()]: v for v in COLS.values()
                            if v.strip().lower() in norm})
    core = [COLS[k] for k in ('pe', 'roe', 'de', 'rev_g', 'prof_g')]
    missing = [col for col in core if col not in df.columns]
    if missing:
        logger.warning(f"Fundamentals: {os.path.basename(path)} is missing column(s) {missing} — "
                       f"Kite may have renamed them. Quality labels are OFF this run (blank) rather "
                       f"than graded on partial data. Fix the names in fundamentals.COLS.")
        return {}, meta
    other = [col for col in COLS.values() if col not in df.columns and col not in core]
    if other:
        logger.warning(f"Fundamentals: column(s) {other} not found in {os.path.basename(path)} "
                       f"(renamed by Kite?) - those fields will be blank")
    df['symbol'] = (df['Instrument'].astype(str).str.strip().str.upper()
                    .str.replace(r'-(BE|BZ|SM|ST|EQ|IV|BL|GC|RR|SZ|B|E1|N\d)$', '', regex=True))
    out = {}
    for _, r in df.iterrows():
        rec = {}
        for k, col in COLS.items():
            v = r.get(col, np.nan)
            if k == 'k_sector':
                rec[k] = '' if pd.isna(v) else str(v)
                continue
            v = pd.to_numeric(v, errors='coerce')
            if k in ZERO_IS_MISSING and v == 0:
                v = np.nan
            rec[k] = float(v) if pd.notna(v) else np.nan
        # Kite writes 0 for "no data" too: a D/E of 0 on a row with no ROE and no P/E is missing,
        # not debt-free.
        if rec.get('de') == 0 and pd.isna(rec.get('roe')) and pd.isna(rec.get('pe')):
            rec['de'] = np.nan
        rec['is_fin'] = any(w in rec['k_sector'].lower() for w in FIN_WORDS)
        out[r['symbol']] = rec
    for ours, theirs in (c.get('aliases') or {}).items():
        if theirs.upper() in out:
            out[ours.upper()] = out[theirs.upper()]

    as_of = export_date(path)
    meta.update(file=os.path.basename(path), as_of=as_of, n=len(out),
                stale=(datetime.now() - as_of).days > c['stale_days'])
    logger.info(f"Fundamentals: {len(out)} symbols from {meta['file']} (as of {as_of:%d-%b-%Y})"
                + ("  ⚠ STALE — refresh the Kite export" if meta['stale'] else ""))
    return out, meta


def quality(rec, config=None):
    """(label, passes, known, flags_text) for one record (or None)."""
    if not rec:
        return 'N/A', 0, 0, 'no fundamentals'
    c = _cfg(config)
    passes, known, reds, notes = 0, 0, 0, []

    def check(val, ok, bad, bad_txt):
        nonlocal passes, known, reds
        if pd.isna(val):
            return
        known += 1
        if ok(val):
            passes += 1
        if bad(val):
            reds += 1
            notes.append(bad_txt)

    check(rec['prof_g'], lambda v: v >= c['profit_growth_pass'], lambda v: v < c['profit_growth_red'], 'profit falling')
    check(rec['rev_g'], lambda v: v >= c['revenue_growth_pass'], lambda v: v < c['revenue_growth_red'], 'revenue falling')
    check(rec['roe'], lambda v: v >= c['roe_pass'], lambda v: v < c['roe_red'], 'low ROE')
    if not rec['is_fin']:
        check(rec['de'], lambda v: 0 <= v <= c['de_pass'], lambda v: v > c['de_red'] or v < 0, 'high debt' if pd.notna(rec['de']) and rec['de'] >= 0 else 'negative equity')
        check(rec['fcf'], lambda v: v > 0, lambda v: False, '')

    if known < 3:
        return 'N/A', passes, known, 'too little data'
    if reds >= 2:
        label = 'WEAK'
    elif reds == 0 and passes >= max(3, known - 1):
        label = 'STRONG'
    else:
        label = 'OK'
    return label, passes, known, ', '.join(n for n in notes if n)


def fmt_line(rec):
    """Short human summary, e.g. 'PG +44% · RG +32% · ROE 46% · D/E 0.0 · PE 76'."""
    if not rec:
        return ''
    parts = []
    if pd.notna(rec['prof_g']):
        parts.append(f"PG {rec['prof_g']:+.0f}%")
    if pd.notna(rec['rev_g']):
        parts.append(f"RG {rec['rev_g']:+.0f}%")
    if pd.notna(rec['roe']):
        parts.append(f"ROE {rec['roe']:.0f}%")
    if pd.notna(rec['de']) and not rec['is_fin']:
        parts.append(f"D/E {rec['de']:.1f}")
    if pd.notna(rec['pe']):
        parts.append(f"PE {rec['pe']:.0f}")
    return ' · '.join(parts)
