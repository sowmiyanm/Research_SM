"""
Corporate actions from NSE's own list: splits, bonuses, consolidations, rights and demergers.

NSE price files are raw. A 1:1 bonus halves the price overnight, and without a
correction every indicator reads that as a 50% crash. This module reads the
corporate actions YOU download from NSE and turns each one into a price factor,
so the history before the ex-date can be rescaled (calculations.py does that, in
memory only; the cache keeps the raw NSE prices).

No guessing from the size of a fall: if NSE lists an action, it is applied; if a
big move has no action listed and the date is covered by your file, it is a REAL
move and is left alone.

HOW TO FEED IT
  1. nseindia.com > Market Data / Companies > Corporate Filings > Corporate Actions
     > Equity > choose a date range > Download (.csv). File name looks like
     CF-CA-equities-01-08-2024-to-10-12-2026.csv
  2. Put it in the folder  corporate_actions/  (keep older files too; duplicates
     are merged). Refresh it about once a month (with the monthly run).
  3. Optional: corporate_actions/manual.csv  for anything NSE's file lacks:
         symbol,ex_date,factor,note
         XYZ,2026-05-04,0.5,bonus 1:1 (missing from NSE file)
         ABC,2026-07-01,,demerger         (blank factor = take it from the ex-date price)
         DEF,2026-03-02,1,not a corporate action (real fall)
     config.json "corp_action_overrides" {"XYZ": {"2026-05-04": 0.5}} works the same
     way and wins over everything (0 or 1 = no adjustment).

FACTOR = new price / old price on the ex-date (prices before it are multiplied by it)
  Bonus a:b (a new for every b held) ........ b / (a + b)      1:1 -> 0.5, 1:2 -> 0.667
  Split from FV x to FV y ................... y / x            10 -> 2 : 0.2
  Consolidation from FV x to FV y ........... y / x            1 -> 10 : 10
  Rights a:b at issue price S (FV + premium)  TERP / P, TERP = (b*P + a*S) / (a + b),
                                              P = close before the ex-date (no effect if S >= P)
  Demerger / scheme / capital reduction ..... no ratio in NSE's file: taken from the
                                              ex-date move (close / previous close) when
                                              the price fell more than 3%, else none
Dividends, AGMs, buy-backs and interest payments are ignored.
"""

import glob
import logging
import os
import re
import threading
from datetime import datetime

import numpy as np
import pandas as pd

logger = logging.getLogger(__name__)
HERE = os.path.dirname(os.path.abspath(__file__))
FOLDER = os.path.join(HERE, "corporate_actions")

_CACHE = {"key": None, "data": None}
_LOCK = threading.Lock()          # stocks are processed on worker threads


def _num(s):
    try:
        return float(str(s).replace(",", "").strip())
    except (TypeError, ValueError):
        return None


def parse_purpose(text, face_value=None):
    """NSE 'PURPOSE' text -> event dict (kind, factor / rights terms) or None if irrelevant."""
    t = " ".join(str(text).split())
    low = t.lower()
    m = re.search(r"\bbonus\s+(\d+)\s*:\s*(\d+)", low)
    if m and "ncrps" not in low and "preference" not in low:
        a, b = float(m.group(1)), float(m.group(2))
        return {"kind": "bonus", "factor": b / (a + b)} if a > 0 and b > 0 else None
    if "split" in low or "sub-division" in low or "subdivision" in low or "consolidation" in low:
        m = re.search(r"from\s+r[es]\.?\s*([\d.]+).*?to\s+r[es]\.?\s*([\d.]+)", low)
        if m:
            x, y = float(m.group(1)), float(m.group(2))
            if x > 0 and y > 0 and x != y:
                return {"kind": "consolidation" if y > x else "split", "factor": y / x}
        return {"kind": "other", "factor": None, "note": "split/consolidation ratio not readable"}
    m = re.match(r"rights\s+(\d+)\s*:\s*(\d+)", low)
    if m:
        a, b = float(m.group(1)), float(m.group(2))
        prem = re.search(r"premium\s+r[es]\.?\s*([\d.]+)", low)
        fv = _num(face_value)
        if a > 0 and b > 0 and fv is not None:
            return {"kind": "rights", "factor": None,
                    "rights": (a, b, fv + (float(prem.group(1)) if prem else 0.0))}
        return None
    if "demerger" in low or "scheme of arrangement" in low or "capital reduction" in low \
            or "spin" in low:
        return {"kind": "demerger" if "demerger" in low else "other", "factor": None}
    return None


def _coverage_from_name(path):
    m = re.search(r"(\d{2}-\d{2}-\d{4})-to-(\d{2}-\d{2}-\d{4})", os.path.basename(path))
    if not m:
        return None
    try:
        return (pd.Timestamp(datetime.strptime(m.group(1), "%d-%m-%Y")),
                pd.Timestamp(datetime.strptime(m.group(2), "%d-%m-%Y")))
    except ValueError:
        return None


def load(config=None):
    with _LOCK:
        return _load(config)


def _load(config=None):
    """Returns {'events': {SYMBOL: [event, ...]}, 'coverage': (start, end) or None,
    'files': [...]} . Re-read only when a file in the folder changes."""
    files = sorted(glob.glob(os.path.join(FOLDER, "*.csv")))
    ov = (config or {}).get("corp_action_overrides") or {}
    key = (tuple((f, os.path.getmtime(f)) for f in files), repr(sorted(ov.items())))
    if _CACHE["key"] == key:
        return _CACHE["data"]

    events, cov, used = {}, [], []

    def add(sym, d, ev, source, text):
        ev = dict(ev, date=pd.Timestamp(d).normalize(), source=source, text=text)
        lst = events.setdefault(sym.strip().upper(), [])
        if not any(e["date"] == ev["date"] and e.get("text") == text for e in lst):
            lst.append(ev)

    for f in files:
        if os.path.basename(f).lower() == "manual.csv":
            continue
        try:
            df = pd.read_csv(f, dtype=str, encoding="utf-8-sig")
        except Exception as e:
            logger.warning(f"Corporate actions: cannot read {os.path.basename(f)} ({e})")
            continue
        df.columns = [str(c).strip().upper() for c in df.columns]
        need = {"SYMBOL", "PURPOSE", "EX-DATE"}
        if not need <= set(df.columns):
            logger.warning(f"Corporate actions: {os.path.basename(f)} is not an NSE corporate-actions "
                           f"export (needs columns {sorted(need)}), skipped")
            continue
        n = 0
        dates = pd.to_datetime(df["EX-DATE"].str.strip(), format="%d-%b-%Y", errors="coerce")
        for i, r in df.iterrows():
            if pd.isna(dates[i]):
                continue
            ev = parse_purpose(r["PURPOSE"], r.get("FACE VALUE"))
            if ev:
                add(r["SYMBOL"], dates[i], ev, "NSE", str(r["PURPOSE"]).strip())
                n += 1
        c = _coverage_from_name(f) or ((dates.min(), dates.max()) if dates.notna().any() else None)
        if c:
            cov.append(c)
        used.append(f"{os.path.basename(f)} ({n} actions)")

    man = os.path.join(FOLDER, "manual.csv")
    if os.path.exists(man):
        try:
            m = pd.read_csv(man, dtype=str, comment="#").fillna("")
            m.columns = [c.strip().lower() for c in m.columns]
            for _, r in m.iterrows():
                d = pd.to_datetime(r.get("ex_date", ""), errors="coerce")
                if not r.get("symbol") or pd.isna(d):
                    continue
                fct = _num(r.get("factor"))
                if fct == 1:
                    ev = {"kind": "none", "factor": 1.0}          # "real move, don't adjust"
                elif fct:
                    ev = {"kind": "manual", "factor": fct}
                else:
                    ev = {"kind": "demerger", "factor": None}
                add(r["symbol"], d, ev, "manual", r.get("note", "") or "manual.csv")
            used.append("manual.csv")
        except Exception as e:
            logger.warning(f"Corporate actions: manual.csv unreadable ({e})")

    # config overrides: replace whatever is listed for that date
    for sym, dmap in ov.items():
        for ds, fct in (dmap or {}).items():
            d = pd.to_datetime(ds, errors="coerce")
            if pd.isna(d):
                continue
            lst = [e for e in events.get(sym.upper(), []) if e["date"] != d.normalize()]
            fct = _num(fct)
            if fct is not None and fct > 0 and fct != 1:
                lst.append({"kind": "manual", "factor": fct, "date": d.normalize(),
                            "source": "config", "text": "corp_action_overrides"})
            else:
                lst.append({"kind": "none", "factor": 1.0, "date": d.normalize(),
                            "source": "config", "text": "corp_action_overrides: real move"})
            events[sym.upper()] = lst

    coverage = (min(c[0] for c in cov), max(c[1] for c in cov)) if cov else None
    data = {"events": events, "coverage": coverage, "files": used}
    if used:
        logger.info(f"Corporate actions: {sum(len(v) for v in events.values())} actions for "
                    f"{len(events)} symbols from {', '.join(used)}"
                    + (f"; NSE list covers {coverage[0]:%d-%b-%Y} to {coverage[1]:%d-%b-%Y}"
                       if coverage else ""))
    else:
        logger.warning("Corporate actions: no file in corporate_actions/ - splits/bonuses cannot be "
                       "corrected and any big one-day move is treated as unexplained (kept off the "
                       "buy lists). Download the NSE corporate-actions CSV (see corp_actions.py).")
    _CACHE.update(key=key, data=data)
    return data


def row_factors(df, events):
    """For one stock's daily frame: list of (row_index, factor, event) for each action
    whose ex-date falls inside the price history. Prices BEFORE row_index get × factor."""
    if not events or df is None or len(df) < 2:
        return []
    dates = pd.to_datetime(df["date"]).dt.normalize().values
    close = df["close"].values
    by_row = {}
    for ev in sorted(events, key=lambda e: e["date"]):
        i = int(np.searchsorted(dates, np.datetime64(ev["date"]), side="left"))
        if 0 < i < len(df):              # else: before the history starts, or not traded yet
            by_row.setdefault(i, []).append(ev)
    out = []
    for i, evs in sorted(by_row.items()):
        p, c = float(close[i - 1]), float(close[i])
        if not (p > 0 and c > 0):
            continue
        fixed = 1.0
        for ev in evs:                   # bonus / split / consolidation / manual / rights
            f = ev.get("factor")
            if ev["kind"] == "rights":
                a, b, s = ev["rights"]
                f = ((b * p + a * s) / (a + b)) / p if s < p else 1.0
            if f is not None and f > 0 and abs(f - 1.0) > 1e-9:
                out.append((i, float(f), ev))
                fixed *= f
        # Demerger / scheme / capital reduction: no ratio in NSE's list, so the part of
        # the ex-date fall not already explained above is taken as the factor (once per day).
        derived = [ev for ev in evs if ev.get("factor") is None and ev["kind"] != "rights"]
        if derived:
            f = (c / p) / fixed
            if f < 0.97:
                out.append((i, float(f), derived[0]))
    return out
