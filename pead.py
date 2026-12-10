#!/usr/bin/env python3
"""
pead.py — Post-Earnings-Announcement Drift (PEAD) scanner. DETACHABLE MODULE.

PRINCIPLE
---------
Prices under-react to earnings news, so a stock that gaps up hard on a result
(on heavy volume) tends to keep drifting up for weeks/months; a hard negative
reaction drifts down. We measure the *market's reaction* (no analyst estimates
needed — NSE doesn't publish them) and layer Weinstein discipline on top.

SIGNAL (per stock, most recent result inside the drift window)
    EAR%        close-to-close return on the reaction day (close[t] / close[t-1])
    Vol x       reaction-day volume / mean volume of the prior 20 sessions
    Delivery %  reaction-day delivery share (real buying, not intraday churn)
    Drift %     return since the reaction-day close (is the move holding?)
    YoY profit  profit_growth_yoy if the pipeline fetched financials (bonus)

Reaction day: results filed after 15:30 IST react on the NEXT session.

STATUS
    PEAD LONG  fresh positive reaction, still holding, Stage 1/2  -> candidate
    FADED      positive reaction that has since given back the move -> ignore
    NEGATIVE   hard negative reaction on volume -> avoid / review holdings

HOW IT PLUGS IN (and how to remove it)
--------------------------------------
Only ONE hook exists, in excel_generator.generate_report():

    try:
        from pead import add_pead_sheet
        add_pead_sheet(wb, ticker_data_dict, self.config, self.ticker_metadata)
    except Exception: ...

To DETACH: delete that block (or set  "pead": {"enabled": false}  in config.json),
then delete this file, data_cache/pead_result_dates.json and the "pead" config
block. Nothing else imports this module; it never mutates ticker DataFrames.

CLI
---
    python3 pead.py                    # refresh result dates for tickers.txt (cached)
    python3 pead.py --scan             # + print top signals from data_cache
    python3 pead.py --scan --refresh   # force re-download of result dates
"""

import argparse
import json
import logging
import os
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta

import numpy as np
import pandas as pd

logger = logging.getLogger(__name__)

HERE = os.path.dirname(os.path.abspath(__file__))
DATES_CACHE = os.path.join(HERE, "data_cache", "pead_result_dates.json")
NSE_BASE = "https://www.nseindia.com"
NSE_HEADERS = {
    "User-Agent": ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
                   "(KHTML, like Gecko) Chrome/120.0 Safari/537.36"),
    "Accept": "*/*",
    "Accept-Language": "en-US,en;q=0.9",
}

# Every value can be overridden by the "pead" block in config.json.
DEFAULTS = {
    "enabled": True,
    "window_days": 60,             # drift window, trading days after the reaction day
    "fresh_days": 5,               # "EARLY" tag: reaction within this many sessions
    "min_ear_pct": 5.0,            # minimum |reaction-day return|
    "min_volume_x": 2.0,           # minimum reaction-day volume vs 20d mean
    "volume_lookback": 20,
    "fade_tolerance_pct": 3.0,     # long is "FADED" if below reaction close by more than this
    "max_gap_pct": 30.0,           # bigger moves are treated as corp-action artefacts
    "min_adv_crore": 3.0,
    "stages": ["Stage 1", "Stage 2", "Stage 2 (Pullback)"],
    "exclude_corp_action": True,
    "refresh_days": 7,             # re-download a ticker's result dates after this age
    "cutoff_hour_ist": 15.5,       # filings at/after 15:30 react next session
    "top_n": 60,
    "max_workers": 5,
}


def _cfg(config):
    out = dict(DEFAULTS)
    out.update((config or {}).get("pead", {}) or {})
    return out


# ═══════════════════════════════════════════════════════════════════
# 1. RESULT DATES (NSE corporate financial results feed, cached)
# ═══════════════════════════════════════════════════════════════════
def _load_dates_cache(path=DATES_CACHE):
    try:
        with open(path, encoding='utf-8') as f:
            return json.load(f)
    except Exception:
        return {}


def _save_dates_cache(cache, path=DATES_CACHE):
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        tmp = path + ".tmp"
        with open(tmp, "w") as f:
            json.dump(cache, f)
        os.replace(tmp, path)
    except Exception as e:
        logger.warning(f"PEAD: could not write result-date cache: {e}")


def _parse_bc(s):
    """'01-Feb-2025 19:38:25' (or without seconds / date only) -> datetime."""
    for fmt in ("%d-%b-%Y %H:%M:%S", "%d-%b-%Y %H:%M", "%d-%b-%Y"):
        try:
            return datetime.strptime(str(s).strip(), fmt)
        except ValueError:
            continue
    return None


def _events_from_api(rows):
    """One event per reporting period (toDate), earliest broadcast wins.
    Consolidated and standalone filings of the same quarter collapse to one."""
    by_period = {}
    for r in rows or []:
        bc = _parse_bc(r.get("broadCastDate") or r.get("filingDate"))
        if bc is None:
            continue
        key = r.get("toDate") or bc.date().isoformat()
        if key not in by_period or bc < by_period[key]:
            by_period[key] = bc
    return sorted(by_period.values())


def fetch_result_dates(tickers, cfg=None, force=False, cache_path=DATES_CACHE):
    """Return {ticker: [datetime, ...]} of result broadcast times. Only stale or
    missing tickers are fetched; failures fall back to whatever is cached."""
    cfg = cfg or DEFAULTS
    cache = _load_dates_cache(cache_path)
    now = datetime.now()
    max_age = timedelta(days=cfg["refresh_days"])

    def _is_fresh(t):
        ent = cache.get(t)
        if not ent or "fetched" not in ent:
            return False
        try:
            return now - datetime.fromisoformat(ent["fetched"]) < max_age
        except ValueError:
            return False

    todo = list(tickers) if force else [t for t in tickers if not _is_fresh(t)]
    if todo:
        _download(todo, cache, cfg)
        _save_dates_cache(cache, cache_path)

    out = {}
    for t in tickers:
        ent = cache.get(t) or {}
        evs = []
        for x in ent.get("events", []):
            try:
                evs.append(datetime.fromisoformat(x))   # cache stores ISO strings
            except ValueError:
                pass
        if evs:
            out[t] = evs
    return out


def _download(todo, cache, cfg):
    import requests
    logger.info(f"PEAD: fetching result dates for {len(todo)} tickers from NSE...")
    session = requests.Session()
    try:
        session.get(NSE_BASE, headers=NSE_HEADERS, timeout=10)
    except Exception as e:
        logger.warning(f"PEAD: NSE session failed ({e}); using cached result dates only")
        return

    failures = Counter()
    ok = 0

    def _one(sym):
        time.sleep(0.15)
        url = (f"{NSE_BASE}/api/corporates-financial-results"
               f"?index=equities&symbol={sym}&period=Quarterly")
        r = session.get(url, headers=NSE_HEADERS, timeout=15)
        if r.status_code != 200:
            failures[f"HTTP {r.status_code}"] += 1
            return sym, None
        data = r.json()
        if not isinstance(data, list):
            return sym, None
        return sym, _events_from_api(data)

    with ThreadPoolExecutor(max_workers=cfg["max_workers"]) as ex:
        futs = [ex.submit(_one, t) for t in todo]
        for f in as_completed(futs):
            try:
                sym, events = f.result()
            except Exception as e:
                failures[type(e).__name__] += 1
                continue
            if events is None:
                continue
            cache[sym] = {"fetched": datetime.now().isoformat(timespec="seconds"),
                          "events": [e.isoformat(timespec="seconds") for e in events]}
            ok += 1
    msg = f"PEAD: result dates refreshed for {ok}/{len(todo)} tickers"
    if failures:
        msg += f" (failures: {dict(failures)})"
    logger.info(msg)


# ═══════════════════════════════════════════════════════════════════
# 2. SIGNAL
# ═══════════════════════════════════════════════════════════════════
def _reaction_index(dates, bc, cutoff_hour):
    """Index into the sorted `dates` array of the session that first reacts."""
    day = pd.Timestamp(bc.date())
    if bc.hour + bc.minute / 60.0 >= cutoff_hour:
        day += pd.Timedelta(days=1)
    idx = int(dates.searchsorted(day))
    return idx if idx < len(dates) else None


def compute_signal(df, result_dates, cfg=None):
    """PEAD metrics for one ticker from its calculated DataFrame, or None.

    Takes the MOST RECENT result whose reaction session lies in the cache; the
    caller decides status via `classify`. Pure function, never mutates df."""
    cfg = cfg or DEFAULTS
    if df is None or len(df) < cfg["volume_lookback"] + 2 or not result_dates:
        return None
    if not {"date", "close", "traded_quantity"}.issubset(df.columns):
        return None

    dates = pd.DatetimeIndex(pd.to_datetime(df["date"]))
    for bc in sorted(result_dates, reverse=True):
        idx = _reaction_index(dates, bc, cfg["cutoff_hour_ist"])
        if idx is None:
            continue                       # result is after the last cached session
        if idx < cfg["volume_lookback"] + 1:
            return None                    # not enough pre-result history
        break
    else:
        return None

    close = df["close"].to_numpy(dtype=float)
    vol = df["traded_quantity"].to_numpy(dtype=float)
    n = len(df)
    prev_close = close[idx - 1]
    if not prev_close > 0 or not close[idx] > 0:
        return None

    base_vol = np.nanmean(vol[idx - cfg["volume_lookback"]:idx])
    vol_x = vol[idx] / base_vol if base_vol and base_vol > 0 else np.nan

    deliv_pct = np.nan
    if "delivery_quantity" in df.columns and vol[idx] > 0:
        deliv_pct = float(df["delivery_quantity"].iloc[idx]) / vol[idx] * 100

    last = df.iloc[-1]
    return {
        "result_date": bc,
        "reaction_date": dates[idx],
        "days_since": n - 1 - idx,
        "ear_pct": (close[idx] / prev_close - 1) * 100,
        "vol_x": vol_x,
        "deliv_pct": deliv_pct,
        "drift_pct": (close[-1] / close[idx] - 1) * 100,
        "price": close[-1],
        # weekly VC stage (same as Signals) when the report set it; legacy otherwise
        "stage": last.get("vc_stage") if isinstance(last.get("vc_stage"), str) else last.get("stage", "N/A"),
        "rs_trend": last.get("rs_trend", "N/A"),
        "wma_slope": last.get("wma_slope", "N/A"),
        "profit_yoy": last.get("profit_growth_yoy", np.nan),
        "latest_quarter": last.get("latest_quarter", ""),
    }


def classify(sig, cfg=None):
    """(status, score) for a signal; status None => not a PEAD event."""
    cfg = cfg or DEFAULTS
    if sig is None or sig["days_since"] > cfg["window_days"]:
        return None, 0.0
    ear, vx = sig["ear_pct"], sig["vol_x"]
    if abs(ear) < cfg["min_ear_pct"] or not (vx >= cfg["min_volume_x"]):
        return None, 0.0

    if ear < 0:
        return "NEGATIVE", min(abs(ear), 20) * 2 + min(vx, 5) * 4

    if sig["drift_pct"] < -cfg["fade_tolerance_pct"]:
        return "FADED", 0.0
    if sig["stage"] not in cfg["stages"]:
        return None, 0.0

    score = min(ear, 20) * 2                    # reaction size      (max 40)
    score += min(vx, 5) * 4                     # volume conviction  (max 20)
    if pd.notna(sig["deliv_pct"]):
        score += 10 if sig["deliv_pct"] >= 50 else (5 if sig["deliv_pct"] >= 40 else 0)
    if sig["rs_trend"] == "Improving":
        score += 10
    if sig["stage"] == "Stage 2":
        score += 10
    elif sig["stage"] == "Stage 2 (Pullback)":
        score += 5
    yoy = sig["profit_yoy"]
    if pd.notna(yoy):
        score += 10 if yoy >= 20 else (5 if yoy > 0 else -10)
    return "PEAD LONG", score


def scan(ticker_data, config, result_dates):
    """Run the scanner over {ticker: df}. Returns a list of row dicts."""
    cfg = _cfg(config)
    cutoff = None
    last_dates = [df["date"].max() for df in ticker_data.values()
                  if df is not None and not df.empty]
    if last_dates:
        cutoff = pd.Timestamp(max(last_dates)) - pd.Timedelta(
            days=(config or {}).get("stale_days_threshold", 4))

    rows = []
    for ticker, df in ticker_data.items():
        if df is None or df.empty or ticker not in result_dates:
            continue
        if cutoff is not None and pd.Timestamp(df["date"].max()) < cutoff:
            continue                                   # stale / delisted
        if cfg["exclude_corp_action"]:
            col = ("corp_action_unresolved" if "corp_action_unresolved" in df.columns
                   else "corp_action_suspected")
            if col in df.columns and (df[col] == "Yes").any():
                continue
        sig = compute_signal(df, result_dates[ticker], cfg)
        if sig is None or abs(sig["ear_pct"]) > cfg["max_gap_pct"]:
            continue
        recent = df.iloc[-20:]
        adv = (recent["traded_quantity"] * recent["close"]).median() / 1e7
        if pd.isna(adv) or adv < cfg["min_adv_crore"]:
            continue
        status, score = classify(sig, cfg)
        if status is None:
            continue
        sig.update(ticker=ticker, status=status, score=score, adv_cr=adv,
                   early=sig["days_since"] <= cfg["fresh_days"])
        rows.append(sig)

    order = {"PEAD LONG": 2, "FADED": 1, "NEGATIVE": 0}
    rows.sort(key=lambda r: (order[r["status"]], r["score"]), reverse=True)
    return rows


# ═══════════════════════════════════════════════════════════════════
# 3. EXCEL SHEET (self-contained styling; no excel_generator imports)
# ═══════════════════════════════════════════════════════════════════
def _fill(hex_):
    from openpyxl.styles import PatternFill
    return PatternFill(start_color=hex_, end_color=hex_, fill_type="solid")


def add_pead_sheet(wb, ticker_data, config, ticker_metadata=None, sheet_name="PEAD"):
    """Create the PEAD sheet in `wb`. Safe no-op when disabled. Returns row list."""
    from openpyxl.styles import Alignment, Font

    cfg = _cfg(config)
    if not cfg["enabled"]:
        return []
    ticker_metadata = ticker_metadata or {}

    # Result dates. NSE's corporates-financial-results feed (used by
    # fetch_result_dates) froze at the Dec-2024 quarter, so by default we only
    # read its cache and take current dates from quarterly_results.py
    # (Integrated Filing - Financials). Set pead.legacy_nse_dates=true to also
    # hit the old feed.
    tickers = list(ticker_data.keys())
    if cfg.get("legacy_nse_dates", False):
        result_dates = fetch_result_dates(tickers, cfg)
    else:
        cache = _load_dates_cache()
        result_dates = {}
        for t in tickers:
            evs = []
            for x in (cache.get(t) or {}).get("events", []):
                try:
                    evs.append(datetime.fromisoformat(x))
                except ValueError:
                    pass
            if evs:
                result_dates[t] = evs
    try:
        from quarterly_results import result_events
        for t, evs in result_events(set(tickers)).items():
            merged = sorted(set(result_dates.get(t, [])) | set(evs))
            result_dates[t] = merged
    except Exception as e:
        logger.warning(f"PEAD: quarterly_results dates unavailable ({e})")
    rows = scan(ticker_data, config, result_dates)
    longs = [r for r in rows if r["status"] == "PEAD LONG"]
    shown = longs[:cfg["top_n"]] + [r for r in rows if r["status"] != "PEAD LONG"]

    ws = wb.create_sheet(sheet_name)
    center = Alignment(horizontal="center")
    n_early = sum(1 for r in longs if r["early"])
    n_neg = sum(1 for r in rows if r["status"] == "NEGATIVE")
    n_fade = sum(1 for r in rows if r["status"] == "FADED")
    title = (f"PEAD — Post-Earnings Drift: {len(longs)} long ({n_early} early), "
             f"{n_fade} faded, {n_neg} negative  "
             f"[reaction ≥{cfg['min_ear_pct']:g}% on ≥{cfg['min_volume_x']:g}x volume, "
             f"within {cfg['window_days']} sessions, ADV≥{cfg['min_adv_crore']:g}cr]")
    ws.cell(row=1, column=1, value=title).font = Font(bold=True, size=14)
    ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=15)
    note = ("Prices under-react to earnings; a big, volume-backed positive reaction tends to keep "
            "drifting for weeks. EAR% = reaction-day close-to-close return (results filed after "
            "15:30 react next session). Drift% = move since that close. EARLY = reaction within "
            f"{cfg['fresh_days']} sessions. FADED = gave back the move; NEGATIVE = avoid / review "
            "holdings. Weinstein filter applied: only Stage 1/2 names qualify as longs. "
            "Reaction measured on close-to-close (no open price in cache), so gaps that fill "
            "intraday are understated.")
    ws.cell(row=2, column=1, value=note).font = Font(italic=True, size=11)
    ws.merge_cells(start_row=2, start_column=1, end_row=2, end_column=15)

    if not shown:
        ws.cell(row=4, column=1, value="No PEAD events in the window this run.")
        ws.column_dimensions["A"].width = 50
        return rows

    headers = ["Rank", "STOCK", "MCAP", "Sector", "Status", "Score", "Result Date",
               "Sessions Ago", "EAR %", "Vol x", "Dlv % (day)", "Drift %", "Stage",
               "RS Trend", "YoY Profit %", "ADV cr", "Timing"]
    for i, h in enumerate(headers, start=1):
        c = ws.cell(row=3, column=i, value=h)
        c.font = Font(bold=True)
        c.fill = _fill("CCCCCC")
        c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)

    status_style = {"PEAD LONG": ("00B050", True), "FADED": ("FFD93D", False),
                    "NEGATIVE": ("FF6B6B", False)}
    for rank, r in enumerate(shown, start=1):
        row = 3 + rank
        meta = ticker_metadata.get(r["ticker"], {})
        vals = [rank, r["ticker"], meta.get("mcap", ""), meta.get("department", ""),
                r["status"], round(r["score"]), r["result_date"].strftime("%d-%m-%Y"),
                r["days_since"], r["ear_pct"] / 100, r["vol_x"],
                (r["deliv_pct"] / 100) if pd.notna(r["deliv_pct"]) else None,
                r["drift_pct"] / 100, r["stage"], r["rs_trend"],
                (r["profit_yoy"] / 100) if pd.notna(r["profit_yoy"]) else None,
                r["adv_cr"], "EARLY" if r["early"] else "DRIFTING"]
        for col, v in enumerate(vals, start=1):
            c = ws.cell(row=row, column=col, value=v)
            c.alignment = center
        ws.cell(row=row, column=2).font = Font(bold=True)
        fill_hex, white = status_style[r["status"]]
        st = ws.cell(row=row, column=5)
        st.fill = _fill(fill_hex)
        st.font = Font(bold=True, color="FFFFFF" if white else "000000")
        ws.cell(row=row, column=9).number_format = "+0.0%;-0.0%"
        ws.cell(row=row, column=10).number_format = "0.0"
        ws.cell(row=row, column=11).number_format = "0%"
        ws.cell(row=row, column=12).number_format = "+0.0%;-0.0%"
        ws.cell(row=row, column=15).number_format = "+0%;-0%"
        ws.cell(row=row, column=16).number_format = "0.0"
        if r["early"] and r["status"] == "PEAD LONG":
            ws.cell(row=row, column=17).fill = _fill("C6E0B4")

    widths = [6, 14, 9, 22, 12, 8, 12, 9, 9, 8, 10, 9, 18, 11, 11, 9, 11]
    for i, w in enumerate(widths, start=1):
        ws.column_dimensions[chr(64 + i)].width = w
    ws.freeze_panes = "C4"
    logger.info(f"PEAD sheet: {len(longs)} long, {n_fade} faded, {n_neg} negative")
    return rows


# ═══════════════════════════════════════════════════════════════════
# CLI
# ═══════════════════════════════════════════════════════════════════
def _main():
    ap = argparse.ArgumentParser(description="PEAD scanner (standalone)")
    ap.add_argument("--scan", action="store_true", help="print top signals from data_cache")
    ap.add_argument("--refresh", action="store_true", help="force re-download of result dates")
    ap.add_argument("--tickers", default=os.path.join(HERE, "tickers.txt"))
    args = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(message)s")

    with open(os.path.join(HERE, "config.json"), encoding='utf-8') as f:
        config = json.load(f)
    cfg = _cfg(config)
    with open(args.tickers, encoding='utf-8') as f:
        tickers = [t.strip() for t in f if t.strip() and not t.startswith("#")]

    dates = fetch_result_dates(tickers, cfg, force=args.refresh)
    print(f"Result dates available for {len(dates)}/{len(tickers)} tickers")
    if not args.scan:
        return

    # Standalone scan uses raw cache only (no stage/RS) -> run through calculations
    # so the Weinstein filter matches the report.
    from data_cache import DataCache
    from calculations import StockCalculator
    cache, calc = DataCache(), StockCalculator(config)
    nifty = cache.load_ticker_data('NIFTY_50', required_columns=['date', 'close'])
    nifty = None if nifty is None or nifty.empty else nifty
    data = {}
    for t in dates:
        raw = cache.load_ticker_data(t)
        if raw is None or raw.empty:
            continue
        try:
            data[t] = calc.process_ticker_data(raw.copy(), nifty_df=nifty, ticker=t)
        except Exception:
            continue
    rows = scan(data, config, dates)
    print(f"\n{'STOCK':<14}{'STATUS':<11}{'SCORE':>6}{'RESULT':>12}{'AGO':>5}"
          f"{'EAR%':>8}{'VOLx':>6}{'DRIFT%':>8}  STAGE")
    for r in rows[:40]:
        print(f"{r['ticker']:<14}{r['status']:<11}{r['score']:>6.0f}"
              f"{r['result_date'].strftime('%d-%m-%Y'):>12}{r['days_since']:>5}"
              f"{r['ear_pct']:>8.1f}{r['vol_x']:>6.1f}{r['drift_pct']:>8.1f}  {r['stage']}")


if __name__ == "__main__":
    _main()
