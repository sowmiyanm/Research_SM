#!/usr/bin/env python3
"""
doctor.py — one command that checks everything and tells you how to fix it.

    .venv/bin/python3 doctor.py            # offline checks (~10-20 s)
    .venv/bin/python3 doctor.py --online   # also checks NSE / Yahoo are reachable

Each line is   PASS / WARN / FAIL   followed by what to do. Nothing is changed.
Run it whenever a report looks wrong, after a long break, or before asking for help
(paste its output — it is the fastest way for anyone to see what's going on).
"""

import argparse
import glob
import logging
import json
import os
import sys
from datetime import datetime, timedelta

logging.disable(logging.WARNING)   # keep the checklist readable
HERE = os.path.dirname(os.path.abspath(__file__))
os.chdir(HERE)
sys.path.insert(0, HERE)

RESULTS = []


def report(status, area, msg, fix=""):
    RESULTS.append(status)
    icon = {"PASS": "✅", "WARN": "⚠️ ", "FAIL": "❌", "INFO": "ℹ️ "}[status]
    print(f"{icon} {status:4s} {area:22s} {msg}")
    if fix and status in ("WARN", "FAIL"):
        print(f"{'':30s}→ {fix}")


def check(fn):
    """Run one check; a crash inside a check is itself reported, never fatal."""
    try:
        fn()
    except Exception as e:
        report("FAIL", fn.__name__.replace("check_", ""), f"check crashed: {type(e).__name__}: {e}",
               "Paste this output when asking for help.")


# ───────────────────────────── checks ─────────────────────────────

def check_python():
    v = sys.version_info
    if v < (3, 10):
        report("FAIL", "python", f"Python {v.major}.{v.minor}", "Install Python 3.10+ and re-run setup.")
    else:
        report("PASS", "python", f"Python {v.major}.{v.minor}.{v.micro}")
    missing = []
    for mod in ("pandas", "numpy", "requests", "openpyxl"):
        try:
            __import__(mod)
        except ImportError:
            missing.append(mod)
    if missing:
        report("FAIL", "packages", f"missing: {', '.join(missing)}", "Run: .venv/bin/pip install -r requirements.txt")
        return
    import pandas as pd
    major = int(pd.__version__.split(".")[0])
    if major < 3:
        report("WARN", "pandas", f"pandas {pd.__version__}",
               "Works, but cache files saved by pandas 3 load from their slower Excel copies. "
               "Run the monthly rebuild once on this machine to re-save them.")
    else:
        report("PASS", "packages", f"pandas {pd.__version__}, requests, openpyxl, numpy")


def check_config():
    with open("config.json", encoding="utf-8") as f:
        cfg = json.load(f)
    report("PASS", "config.json", f"valid JSON, {len(cfg)} sections")
    sa = cfg.get("stage_analysis", {})
    report("INFO", "rules", f"RS rule {'ON' if sa.get('require_rs_positive', True) else 'OFF'} · "
                            f"block_weak {'ON' if cfg.get('fundamentals', {}).get('block_weak') else 'OFF'} · "
                            f"benchmark {sa.get('benchmark_name', 'Nifty 500')} · RS timeframe {sa.get('rs_timeframe', 'W')}")


def _tickers():
    with open("tickers.txt", encoding="utf-8") as f:
        return [l.strip().upper() for l in f if l.strip() and not l.startswith("#")]


def check_universe():
    t = _tickers()
    dup = sorted({x for x in t if t.count(x) > 1})
    if dup:
        report("WARN", "tickers.txt", f"{len(t)} lines, duplicates: {dup[:10]}", "Remove duplicate lines.")
    else:
        report("PASS", "tickers.txt", f"{len(t)} tickers")


def check_cache():
    import pandas as pd
    files = [p for p in glob.glob("data_cache/*.pkl") if not p.endswith("NIFTY_50.pkl")]
    if not files:
        report("FAIL", "price cache", "no data_cache/*.pkl", "Run: .venv/bin/python3 main.py --mode monthly")
        return
    last, bad, counts = {}, [], {}
    for p in files:
        try:
            d = pd.read_pickle(p)
            dt = pd.to_datetime(d["date"]).dt.normalize()
            last[os.path.basename(p)[:-4]] = dt.max()
            for x in set(dt):
                counts[x] = counts.get(x, 0) + 1
        except Exception:
            bad.append(os.path.basename(p))
    if not last:
        report("WARN", "price cache", f"none of {len(files)} .pkl files readable with this pandas",
               "Normal after moving to a new computer: main.py falls back to the Excel copies in "
               "data_cache/excel/. Run the monthly rebuild once to re-save them for this machine.")
        return
    newest = max(last.values())
    behind = {t: d for t, d in last.items() if (newest - d).days > 4}
    age = (datetime.now() - newest.to_pydatetime()).days
    msg = f"{len(last)} tickers, newest {newest:%d-%b-%Y} ({age} days ago)"
    if age > 4:
        report("WARN", "price cache", msg, "Run the daily update: .venv/bin/python3 main.py")
    else:
        report("PASS", "price cache", msg)
    if bad:
        report("WARN", "price cache", f"{len(bad)} .pkl files unreadable with this pandas: {bad[:8]}",
               "Usually a pandas version mismatch: the run falls back to the Excel copies. "
               "A monthly rebuild re-saves them for this machine.")
    if behind:
        names = ", ".join(sorted(behind)[:12])
        report("WARN", "stale tickers", f"{len(behind)} tickers >4 days behind: {names}",
               "Usually renamed/delisted/suspended — check on nseindia.com, then fix tickers.txt "
               "(README: 'Adding / renaming stocks').")
    # Calendar integrity: bars on NSE holidays (copied "phantom" days) or real trading
    # days missing for most stocks. main.py repairs both automatically on its next run.
    try:
        from nse_data_fetcher import NSEDataFetcher
        f = NSEDataFetcher()
        hol = {pd.Timestamp(h) for h in f.trading_holidays}
        on_hol = sorted(d for d in counts if d in hol or d.weekday() >= 5)
        start = pd.Series(sorted(counts)).iloc[0]
        holes = [pd.Timestamp(d) for d in f._get_trading_dates(start.to_pydatetime(), newest.to_pydatetime())
                 if counts.get(pd.Timestamp(d), 0) < 0.5 * len(last)]
        if on_hol or holes:
            report("WARN", "trading calendar",
                   f"{len(on_hol)} holiday/weekend date(s) with bars, {len(holes)} trading day(s) missing"
                   + (f" (e.g. {', '.join(f'{d:%d-%b-%Y}' for d in (on_hol + holes)[:4])})" if on_hol or holes else ""),
                   "Run main.py: it repairs the cache once (removes holiday bars, downloads missing days).")
        else:
            report("PASS", "trading calendar", "no holiday bars, no missing trading days")
    except Exception as e:
        report("WARN", "trading calendar", f"check skipped ({e})")
    missing = sorted(set(_tickers()) - set(last))
    if missing:
        report("WARN", "missing tickers", f"{len(missing)} in tickers.txt but not cached: {missing[:10]}",
               "Run main.py; if they stay missing they are probably not valid NSE EQ symbols.")


def check_benchmark():
    import pandas as pd
    p = "data_cache/index_closes.csv"
    if not os.path.exists(p):
        report("WARN", "Nifty 500", "data_cache/index_closes.csv not found",
               "It is created by the first main.py run. Without it RS vs Nifty 500 is N/A and nothing can be a BUY.")
        return
    d = pd.read_csv(p, parse_dates=["date"])
    n5 = d[d["index"].str.lower() == "nifty 500"]
    if n5.empty:
        report("FAIL", "Nifty 500", "no 'Nifty 500' rows in index_closes.csv",
               "NSE may have renamed the index. Check the 'Index Name' column of an ind_close_all file.")
        return
    age = (datetime.now() - n5["date"].max().to_pydatetime()).days
    msg = f"{len(n5)} days, latest {n5['date'].max():%d-%b-%Y}"
    report("WARN" if age > 5 else "PASS", "Nifty 500", msg, "Run main.py to update.")


def check_holidays():
    from nse_data_fetcher import NSEDataFetcher
    yrs = NSEDataFetcher()._holiday_calendar_years
    y = datetime.now().year
    need = {y} | ({y + 1} if datetime.now().month == 12 else set())
    gap = sorted(need - yrs)
    if gap:
        report("WARN", "NSE holidays", f"no holiday list for {gap}",
               "Add them to nse_holidays.json (copy the format; dates from nseindia.com → Holidays).")
    else:
        report("PASS", "NSE holidays", f"calendar covers {sorted(yrs)}")


def check_corporate_actions():
    import corp_actions
    data = corp_actions.load({})
    if not data["files"]:
        report("FAIL", "corporate actions", "no NSE corporate-actions file in corporate_actions/",
               "nseindia.com > Corporate Filings > Corporate Actions > Equity > last 2 years > Download CSV, "
               "save it in corporate_actions/. Without it splits/bonuses are not corrected.")
        return
    cov = data["coverage"]
    age = (datetime.now() - cov[1].to_pydatetime()).days if cov else None
    msg = (f"{sum(len(v) for v in data['events'].values())} actions, covers "
           f"{cov[0]:%d-%b-%Y} to {cov[1]:%d-%b-%Y}" if cov else "coverage unknown")
    if age is not None and age > 35:
        report("WARN", "corporate actions", msg + f" ({age} days old)",
               "Download a fresh NSE corporate-actions CSV (new splits/bonuses since then are "
               "unexplained and kept off the buy lists until you do).")
    else:
        report("PASS", "corporate actions", msg)


def check_holdings():
    if not os.path.exists("holdings.csv"):
        report("INFO", "holdings.csv", "not present (Holdings sheet hidden)")
        return
    from stage_analysis import load_holdings
    h = load_holdings("holdings.csv")
    t = set(_tickers())
    unknown = [s for s in h if s not in t]
    noprice = [s for s, v in h.items() if not str(v.get("buy_price", "")).strip()
               or str(v.get("buy_price")) == "nan"]
    if unknown:
        report("WARN", "holdings.csv", f"not in tickers.txt: {unknown}",
               "Add them to tickers.txt (one per line) or fix the symbol spelling.")
    else:
        report("PASS", "holdings.csv", f"{len(h)} positions, all in tickers.txt")
    if noprice:
        report("WARN", "holdings.csv", f"no buy_price for {noprice}", "Fill in Avg. cost from Kite → Holdings.")


def check_fundamentals():
    import fundamentals as fm
    path = fm.latest_file()
    if not path:
        report("WARN", "Kite fundamentals", "no CSV in fundamentals_drop/",
               "Kite web → Screener → All stocks → download → put the CSV in fundamentals_drop/.")
        return
    age = (datetime.now() - datetime.fromtimestamp(os.path.getmtime(path))).days
    data, _ = fm.load({})
    cover = sum(1 for t in _tickers() if t in data)
    msg = f"{os.path.basename(path)} ({age} days old), covers {cover}/{len(_tickers())} tickers"
    report("WARN" if age > 120 else "PASS", "Kite fundamentals", msg,
           "Download a fresh Kite Screener export after results season.")


def check_results():
    import quarterly_results as qr
    if not os.path.exists(qr.CACHE_PATH):
        report("WARN", "quarterly results", "no cache yet",
               "Run once: .venv/bin/python3 quarterly_results.py --backfill")
        return
    t = _tickers()
    s = qr.summarize(set(t))
    full = sum(1 for m in s.values() if m["verdict"] != "N/A")
    labels = {}
    for m in s.values():
        labels[m["label"]] = labels.get(m["label"], 0) + 1
    top = ", ".join(f"{k}: {v}" for k, v in sorted(labels.items(), key=lambda kv: -kv[1])[:3])
    msg = f"{full}/{len(t)} with full comparison · latest quarters {top}"
    if full < 0.9 * len(t):
        report("WARN", "quarterly results", msg,
               "Run: quarterly_results.py --repair, then --missing to see why the rest fail.")
    else:
        report("PASS", "quarterly results", msg)
    newest = max((m["result_dt"] for m in s.values()), default=None)
    if newest and (datetime.now() - newest).days > 75:
        report("WARN", "quarterly results", f"newest result is from {newest:%d-%b-%Y}",
               "If results season is underway, NSE may have changed its feed — run probe_nse_api.py.")


def check_report():
    files = sorted(glob.glob("Delivery_Report_*.xlsx"))
    if not files:
        report("WARN", "report", "no Delivery_Report_*.xlsx yet", "Run: .venv/bin/python3 main.py")
        return
    last = files[-1]
    age = (datetime.now() - datetime.fromtimestamp(os.path.getmtime(last))).days
    report("WARN" if age > 3 else "PASS", "report", f"latest {last} ({age} days old)",
           "Run: .venv/bin/python3 main.py")
    try:
        import openpyxl
        wb = openpyxl.load_workbook(last, read_only=True)
        want = ["Action Plan", "Signals", "Holdings", "Sector Trends", "Sector 52W Highs", "Results",
                "Shortlist", "Guide"]
        miss = [w for w in want if w not in wb.sheetnames]
        if miss:
            report("WARN", "report sheets", f"missing {miss}",
                   "A sheet is skipped when its step fails — search stock_screener.log for 'skipped'.")
        else:
            banner = wb["Action Plan"]["A3"].value or ""
            report("PASS", "report sheets", f"{len(wb.sheetnames)} sheets · {banner[:80]}")
    except Exception as e:
        report("WARN", "report sheets", f"could not open latest report ({e})")


def check_log():
    if not os.path.exists("stock_screener.log"):
        return
    with open("stock_screener.log", errors="ignore") as f:
        tail = f.readlines()[-400:]
    errs = [l.strip() for l in tail if " - ERROR - " in l]
    skipped = [l.strip() for l in tail if "skipped" in l.lower() and "WARNING" in l]
    if errs or skipped:
        report("WARN", "last run log", f"{len(errs)} errors, {len(skipped)} skipped steps in the last run",
               "Look at the end of stock_screener.log. First lines: "
               + " | ".join((errs + skipped)[:2])[:200])
    else:
        report("PASS", "last run log", "no errors in the last run")


def check_online():
    import requests
    H = {"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
                       "(KHTML, like Gecko) Chrome/131.0 Safari/537.36"}
    d = datetime.now()
    for _ in range(7):
        d -= timedelta(days=1)
        if d.weekday() < 5:
            break
    tests = [
        ("bhav copy", f"https://archives.nseindia.com/products/content/sec_bhavdata_full_{d:%d%m%Y}.csv"),
        ("index closes", f"https://nsearchives.nseindia.com/content/indices/ind_close_all_{d:%d%m%Y}.csv"),
        ("results page", "https://www.nseindia.com/companies-listing/corporate-integrated-filing"),
    ]
    for name, url in tests:
        try:
            r = requests.get(url, headers=H, timeout=15)
            ok = r.status_code == 200
            report("PASS" if ok else "WARN", f"NSE {name}", f"HTTP {r.status_code} ({d:%d-%b} file)" if "csv" in url
                   else f"HTTP {r.status_code}",
                   "A 404 for a holiday is normal. 403 = NSE is blocking this network; try later or another network.")
        except Exception as e:
            report("FAIL", f"NSE {name}", f"{type(e).__name__}", "Check your internet connection / VPN.")
    try:
        import quarterly_results as qr
        nse = qr._NSE(0.2)
        rows = qr._list_filings(nse, "RELIANCE")
        latest = max((r["qe"] for r in rows), default=None)
        report("PASS" if rows else "WARN", "NSE results API", f"RELIANCE latest quarter {latest}",
               "Results API changed? Run probe_nse_api.py and compare with HANDOVER.md §6.")
    except Exception as e:
        report("FAIL", "NSE results API", str(e)[:100], "Run probe_nse_api.py to investigate.")


def main():
    for _s in (sys.stdout, sys.stderr):          # Windows-safe output (₹, ✓, →)
        try:
            _s.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    ap = argparse.ArgumentParser()
    ap.add_argument("--online", action="store_true", help="also test NSE connectivity")
    a = ap.parse_args()
    print(f"Research_SM doctor — {datetime.now():%d-%b-%Y %H:%M}\n")
    for fn in (check_python, check_config, check_universe, check_holidays, check_cache, check_corporate_actions, check_benchmark,
               check_holdings, check_fundamentals, check_results, check_report, check_log):
        check(fn)
    if a.online:
        check(check_online)
    n_fail, n_warn = RESULTS.count("FAIL"), RESULTS.count("WARN")
    print(f"\n{n_fail} FAIL · {n_warn} WARN · {RESULTS.count('PASS')} PASS")
    if not n_fail and not n_warn:
        print("Everything looks healthy.")
    sys.exit(1 if n_fail else 0)


if __name__ == "__main__":
    main()
