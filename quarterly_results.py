#!/usr/bin/env python3
"""
quarterly_results.py — latest quarterly results for every ticker, from NSE.

SOURCE (verified 09-Dec-2026; re-check with probe_nse_api.py)
  NSE moved results for the quarter ended March 2025 onwards to
  "Integrated Filing - Financials". The older feeds (corporates-financial-results,
  results-comparision) are frozen at the Dec-2024 quarter.

    list   : /api/integrated-filing-results?index=equities&symbol=X
             &type=Integrated Filing- Financials        (note: no space before '-')
    filing : the record's `xbrl` link (nsearchives.nseindia.in/.../*.xml)

  Session: NSE's homepage returns 403 to scripts, but the integrated-filing page
  sets the cookies the API needs, so we warm up there.

WHAT WE KEEP (per filing, current-quarter figures only, ₹ crore)
  revenue, total income, other income, PBT, PAT, basic EPS, finance cost, D&A.
  Operating profit ≈ PBT + finance cost + D&A − other income  →  OPM %.

CACHE  data_cache/quarterly_results.json
  Each XBRL is downloaded ONCE, ever. A ticker's filing list is re-checked only
  when its next result is due (≥ ~1 week after the next quarter ends) and not
  checked in the last `recheck_days`, plus a monthly sweep for revisions. So a
  daily run makes a handful of requests off-season and a few hundred in season.

FIRST RUN  ~4 small downloads per ticker. Run once, ideally:
      .venv/bin/python3 quarterly_results.py --backfill        (~15–30 min)
  Daily runs (main.py) also backfill, capped at `max_tickers_per_run`, so it
  completes on its own over a few days if you skip this.

CLI
  python3 quarterly_results.py --backfill            # all tickers in tickers.txt
  python3 quarterly_results.py EMCURE TIMKEN         # just these, then print them
  python3 quarterly_results.py --show EMCURE         # print cached figures only
"""

import argparse
import json
import logging
import os
import sys
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta

logger = logging.getLogger(__name__)

HERE = os.path.dirname(os.path.abspath(__file__))
CACHE_PATH = os.path.join(HERE, "data_cache", "quarterly_results.json")
BASE = "https://www.nseindia.com"
WARM_URL = f"{BASE}/companies-listing/corporate-integrated-filing"
LIST_URL = f"{BASE}/api/integrated-filing-results"
FIN_TYPE = "Integrated Filing- Financials"

HEADERS = {
    "User-Agent": ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
                   "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"),
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "en-US,en;q=0.9",
    "Accept-Encoding": "gzip, deflate",
    "Connection": "keep-alive",
}

DEFAULTS = {
    "enabled": True,
    "max_tickers_per_run": 400,     # daily-run cap (backfill CLI has no cap)
    "recheck_days": 2,              # while a result is due, re-check this often
    "sweep_days": 30,               # re-check everyone this often (revisions)
    "due_after_qe_days": 98,        # next result 'due' ~1 week after next quarter end
    "max_workers": 3,
    "delay_s": 0.3,
    "strong_rev_yoy": 10.0, "strong_pat_yoy": 20.0,
    "weak_pat_yoy": -20.0,          # profit down more than this = WEAK whatever revenue did
    "accel_pp": 5.0,
    "history_quarters": 3,          # YoY history kept per company (Compounders sheet uses it)
}

# XBRL element names, tried in order (Ind-AS corporates first, then banks/NBFC variants)
TAGS = {
    "revenue": ["RevenueFromOperations", "TotalRevenueFromOperations", "InterestEarned",
                "RevenueFromOperationsGross",
                "NetPremiumIncome", "NetPremium", "GrossPremiumIncome",           # life insurers
                "NetPremiumWritten", "PremiumEarned", "GrossPremiumsWritten"],    # general insurers
    "income": ["Income", "TotalIncome"],
    "other_income": ["OtherIncome"],
    "pbt": ["ProfitBeforeTax", "ProfitLossBeforeTax", "ProfitLossFromOrdinaryActivitiesBeforeTax",
            "ProfitOrLossBeforeTax"],
    "pat": ["ProfitLossForPeriod", "ProfitLossForThePeriod", "NetProfitLossForThePeriod",
            "ProfitLossFromOrdinaryActivitiesAfterTax",
            "ProfitLossAfterTaxAndExtraordinaryItems",                             # insurers
            "ProfitLossAfterTaxBeforeExtraordinaryItems",
            "ProfitLossAfterTax"],                                                # general insurers
    "pbt_pre_exc": ["ProfitBeforeExceptionalItemsAndTax"],
    "eps": ["BasicEarningsLossPerShareFromContinuingAndDiscontinuedOperations",
            "BasicEarningsLossPerShareFromContinuingOperations",
            "BasicEarningsPerShareAfterExtraordinaryItems", "BasicEarningsLossPerShare",
            "BasicAndDilutedEarningsPerShareNotToBeAnnualized"],                  # insurers
    "fin_cost": ["FinanceCosts"],
    "dep": ["DepreciationDepletionAndAmortisationExpense", "DepreciationAndAmortisationExpense"],
}
# Bump when parse_xbrl changes what a figure means; older cached figures are then
# re-downloaded so year-on-year comparisons stay like-for-like.
PARSER_V = 2   # v2: owners' PAT, pre-exceptional PBT, YTD start date, insurer tags

RUPEE_FIELDS = ("revenue", "income", "other_income", "pbt", "pbt_pre_exc", "pat", "fin_cost", "dep")
# Consolidated profit attributable to the company's own shareholders (excludes minority
# interest). Used for PAT when tagged and non-zero; some filers tag it as 0.
OWNERS_PAT = ("ProfitOrLossAttributableToOwnersOfParent"                      # corporates
              "|ProfitLossAfterTaxesMinorityInterestAndShareOfProfitLossOfAssociates")  # banks


def _cfg(config):
    c = dict(DEFAULTS)
    c.update((config or {}).get("quarterly_results", {}) or {})
    return c


# ═════════════════════════════ cache ═════════════════════════════

def load_cache(path=CACHE_PATH):
    try:
        with open(path, encoding='utf-8') as f:
            c = json.load(f)
        c.setdefault("tickers", {}); c.setdefault("figures", {})
        return c
    except Exception:
        return {"tickers": {}, "figures": {}}


def save_cache(cache, path=CACHE_PATH):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        json.dump(cache, f)
    os.replace(tmp, path)


# ═════════════════════════════ dates ═════════════════════════════

def _d(s):
    for fmt in ("%d-%b-%Y %H:%M:%S", "%d-%b-%Y %H:%M", "%d-%b-%Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(str(s).strip().title() if fmt.startswith("%d-%b") else str(s).strip(), fmt)
        except ValueError:
            continue
    return None


def _shift_q(qe, n):
    """Quarter-end date n quarters away (n may be negative)."""
    m = qe.month + 3 * n
    y = qe.year + (m - 1) // 12
    m = (m - 1) % 12 + 1
    last = {3: 31, 6: 30, 9: 30, 12: 31}[m]
    return datetime(y, m, last)


def _fy_q(qe):
    """Quarter number within the Indian FY (Apr-Mar): Jun=1, Sep=2, Dec=3, Mar=4."""
    return {6: 1, 9: 2, 12: 3, 3: 4}[qe.month]


DERIVABLE = ("revenue", "income", "other_income", "pbt", "pbt_pre_exc", "pat", "eps", "fin_cost", "dep")


def fy_label(qe, fy_start=4):
    """Quarter label in the company's own financial year, named by the year it ENDS.
    Apr-Mar (most): Sep-2026 -> 'Q2 FY27'. Jan-Dec (ABB, Siemens): Sep-2026 -> 'Q3 FY26'."""
    q = ((qe.month - fy_start) % 12) // 3 + 1
    end_month = (fy_start - 2) % 12 + 1
    fy = qe.year if qe.month <= end_month else qe.year + 1
    return f"Q{q} FY{fy % 100:02d}"


# ═════════════════════════════ network ═════════════════════════════

class _NSE:
    """Per-thread sessions sharing the warm-up cookies."""

    def __init__(self, delay):
        import requests
        self.requests = requests
        self.delay = delay
        self.local = threading.local()
        self.lock = threading.Lock()
        self.cookies = None
        self.warm()

    def warm(self):
        s = self.requests.Session()
        s.headers.update(HEADERS)
        r = s.get(WARM_URL, timeout=20)
        if r.status_code != 200 or not s.cookies:
            raise RuntimeError(f"NSE warm-up failed (HTTP {r.status_code}, cookies={list(s.cookies.keys())})")
        with self.lock:
            self.cookies = s.cookies.copy()
        self.local.s = s

    def session(self):
        s = getattr(self.local, "s", None)
        if s is None:
            s = self.requests.Session()
            s.headers.update(HEADERS)
            with self.lock:
                s.cookies.update(self.cookies)
            self.local.s = s
        return s

    def get(self, url, params=None, referer=WARM_URL, timeout=30):
        for attempt in (1, 2):
            time.sleep(self.delay)
            r = self.session().get(url, params=params, headers={"Referer": referer}, timeout=timeout)
            if r.status_code in (401, 403) and attempt == 1:
                try:            # cookies expired mid-run: re-warm once and retry
                    self.warm()
                except Exception:
                    pass
                continue
            return r
        return r


def _list_filings(nse, sym):
    r = nse.get(LIST_URL, params={"index": "equities", "symbol": sym, "type": FIN_TYPE,
                                  "page": 1, "size": 40},
                referer=f"{WARM_URL}?symbol={sym}")
    if r.status_code != 200:
        raise RuntimeError(f"HTTP {r.status_code}")
    data = r.json()
    rows = data if isinstance(data, list) else (data.get("data") or [])
    out = []
    for x in rows:
        if x.get("type") != FIN_TYPE or not x.get("xbrl") or x.get("xbrl") in ("-", "None"):
            continue
        qe, bc = _d(x.get("qe_Date")), _d(x.get("broadcast_Date"))
        if qe is None or bc is None:
            continue
        basis = "C" if str(x.get("consolidated", "")).lower().startswith("consol") else "S"
        out.append({"qe": qe.strftime("%Y-%m-%d"), "basis": basis,
                    "bc": bc.isoformat(timespec="seconds"), "xbrl": x["xbrl"],
                    "audited": x.get("audited", ""), "sub": x.get("type_Sub", "")})
    return out


# ═════════════════════════════ XBRL ═════════════════════════════

_CTX = re.compile(r'<(?:[\w.-]+:)?context\b[^>]*\bid="([^"]+)"[^>]*>(.*?)</(?:[\w.-]+:)?context>', re.S)


def parse_xbrl(text, qe):
    """Current-quarter figures (no dimension members) for quarter ending `qe`."""
    qe_s = qe.strftime("%Y-%m-%d")
    good, fallback = [], []
    for cid, body in _CTX.findall(text):
        if "explicitMember" in body or "typedMember" in body:
            continue
        sd = re.search(r"<(?:[\w.-]+:)?startDate>([^<]+)<", body)
        ed = re.search(r"<(?:[\w.-]+:)?endDate>([^<]+)<", body)
        if not (sd and ed) or ed.group(1).strip() != qe_s:
            continue
        try:
            days = (datetime.strptime(ed.group(1).strip(), "%Y-%m-%d")
                    - datetime.strptime(sd.group(1).strip(), "%Y-%m-%d")).days
        except ValueError:
            continue
        (good if 80 <= days <= 100 else fallback).append((days, cid, sd.group(1).strip()))
    # Some companies tag ONLY the year-to-date column (e.g. Apr-Sep for a September
    # quarter: COALINDIA, TI, COFORGE, AXISBANK...). Keep it, record its span, and let
    # summarize() derive the quarter as YTD minus the previous quarter's YTD.
    if good:
        span = sorted(good)[0]
        ctx_set = {c for _, c, _s in good}
    elif fallback:
        span = sorted(fallback)[0]                  # shortest non-quarter span (YTD)
        ctx_set = {c for d, c, _s in fallback if d == span[0]}
    else:
        return None
    out = {"_days": span[0], "_start": span[2], "_v": PARSER_V}
    for field, names in TAGS.items():
        for name in names:
            for cref, val in re.findall(r'<(?:[\w.-]+:)?' + name + r'\b[^>]*contextRef="([^"]+)"[^>]*>([^<]+)<', text):
                if cref in ctx_set:
                    try:
                        v = float(val.strip())
                    except ValueError:
                        continue
                    out[field] = v / 1e7 if field in RUPEE_FIELDS else v   # ₹ crore
                    break
            if field in out:
                break
    for cref, val in re.findall(r'<(?:[\w.-]+:)?(?:' + OWNERS_PAT + r')\b[^>]*contextRef="([^"]+)"[^>]*>([^<]+)<', text):
        if cref in ctx_set:
            try:
                v = float(val.strip())
            except ValueError:
                continue
            if v != 0:
                out["pat"] = v / 1e7
            break
    return out if len(out) > 2 else None


# ═════════════════════════════ refresh ═════════════════════════════

def _choose(filings):
    """{(qe, basis): filing} keeping the latest broadcast (revisions win)."""
    best = {}
    for f in filings:
        k = (f["qe"], f["basis"])
        if k not in best or f["bc"] > best[k]["bc"]:
            best[k] = f
    return best


def _needed_quarters(filings, history=3):
    """Quarters whose figures we need: the last `history` quarters (at least 2, for QoQ)
    and the same quarters a year earlier (for YoY)."""
    qes = sorted({f["qe"] for f in filings}, reverse=True)
    if not qes:
        return []
    L = datetime.strptime(qes[0], "%Y-%m-%d")
    n = max(2, history)
    want = [_shift_q(L, -k) for k in range(n)] + [_shift_q(L, -k - 4) for k in range(n)]
    return [w.strftime("%Y-%m-%d") for w in want]


def _due(entry, now, c, figures=None):
    if not entry or "checked" not in entry:
        return True
    checked = datetime.fromisoformat(entry["checked"])
    if now - checked > timedelta(days=c["sweep_days"]):
        return True
    # A needed filing whose download/parse failed last time: retry (at most once a day).
    if figures is not None and now - checked > timedelta(days=1):
        best = _choose(entry.get("filings", []))
        for qe in _needed_quarters(entry.get("filings", []), c["history_quarters"]):
            fs = [best.get((qe, b)) for b in ("C", "S") if best.get((qe, b))]
            if fs and not any((figures.get(f["xbrl"]) or {}).get("pat") is not None
                              and (figures.get(f["xbrl"]) or {}).get("_v") == PARSER_V for f in fs):
                return True
    qes = [f["qe"] for f in entry.get("filings", [])]
    if not qes:
        return now - checked > timedelta(days=c["recheck_days"] * 3)
    latest = datetime.strptime(max(qes), "%Y-%m-%d")
    return (now >= latest + timedelta(days=c["due_after_qe_days"])
            and now - checked > timedelta(days=c["recheck_days"]))


def refresh(tickers, config=None, max_tickers=None, force=False, cache_path=CACHE_PATH, verbose=False):
    """Bring the cache up to date for `tickers`. Never raises; returns a stats dict."""
    c = _cfg(config)
    stats = {"checked": 0, "new_filings": 0, "xbrl": 0, "errors": 0, "skipped_not_due": 0}
    if not c["enabled"]:
        return stats
    cache = load_cache(cache_path)
    now = datetime.now()
    todo = [t for t in tickers if force or _due(cache["tickers"].get(t), now, c, cache["figures"])]
    stats["skipped_not_due"] = len(tickers) - len(todo)
    # never-checked first is wrong for daily use: prefer 'result due' tickers, then new ones
    def _prio(t):
        # 0 = a new result is due, 1 = never checked, 2 = anything else (retries, monthly sweep)
        ent = cache["tickers"].get(t)
        if not ent:
            return 1
        qes = [f["qe"] for f in ent.get("filings", [])]
        if qes and now >= datetime.strptime(max(qes), "%Y-%m-%d") + timedelta(days=c["due_after_qe_days"]):
            return 0
        return 2
    todo.sort(key=_prio)
    cap = max_tickers if max_tickers is not None else c["max_tickers_per_run"]
    if cap and len(todo) > cap:
        logger.info(f"Quarterly results: {len(todo)} tickers due; doing {cap} this run "
                    f"(the rest follow on later runs)")
        todo = todo[:cap]
    if not todo:
        logger.info("Quarterly results: nothing due")
        return stats
    try:
        nse = _NSE(c["delay_s"])
    except Exception as e:
        logger.warning(f"Quarterly results: {e} — using cached results only")
        return stats
    logger.info(f"Quarterly results: checking {len(todo)} tickers on NSE...")
    lock = threading.Lock()

    def work(sym):
        filings = _list_filings(nse, sym)
        best = _choose(filings)
        dl = 0
        need = _needed_quarters(filings, c["history_quarters"])
        # Download ONE basis: consolidated when the latest quarter has it (standalone
        # files can be 10x larger, e.g. RELIANCE 6.6 MB). Only if a needed quarter is
        # missing that basis do we also fetch the other one, so YoY stays like-for-like.
        pref = "C" if need and (need[0], "C") in best else "S"
        bases = [pref]
        if any((q, pref) not in best for q in need if any(k[0] == q for k in best)):
            bases.append("S" if pref == "C" else "C")
        queue, seen = list(need), set()
        while queue:
            qe = queue.pop(0)
            if qe in seen:
                continue
            seen.add(qe)
            for basis in bases:
                f = best.get((qe, basis))
                if not f:
                    continue
                with lock:
                    fig = cache["figures"].get(f["xbrl"])
                # {} / no profit = earlier failure; old parser version = re-read for consistency
                if not (fig and "pat" in fig and fig.get("_v") == PARSER_V):
                    r = nse.get(f["xbrl"], referer=f"{WARM_URL}?symbol={sym}", timeout=60)
                    if r.status_code != 200:
                        continue
                    fig = parse_xbrl(r.text, datetime.strptime(qe, "%Y-%m-%d")) or {}
                    with lock:
                        cache["figures"][f["xbrl"]] = fig
                    dl += 1
                # Year-to-date only? Then we also need the earlier quarters of that FY.
                if fig and fig.get("_days", 90) > 100:
                    q = datetime.strptime(qe, "%Y-%m-%d")
                    while _fy_q(q) > 1:
                        q = _shift_q(q, -1)
                        queue.append(q.strftime("%Y-%m-%d"))
        return sym, filings, dl

    done = 0
    with ThreadPoolExecutor(max_workers=c["max_workers"]) as ex:
        futs = {ex.submit(work, t): t for t in todo}
        for fu in as_completed(futs):
            t = futs[fu]
            try:
                sym, filings, dl = fu.result()
                with lock:
                    old = {f["xbrl"] for f in cache["tickers"].get(sym, {}).get("filings", [])}
                    stats["new_filings"] += sum(1 for f in filings if f["xbrl"] not in old)
                    prev = cache["tickers"].get(sym, {}).get("filings", [])
                    if not filings and prev:
                        filings = prev       # empty answer (NSE hiccup / API change): keep history
                    cache["tickers"][sym] = {"checked": datetime.now().isoformat(timespec="seconds"),
                                             "filings": filings}
                stats["xbrl"] += dl
                stats["checked"] += 1
            except Exception as e:
                stats["errors"] += 1
                if verbose:
                    print(f"  {t}: {e}")
            done += 1
            if done % 50 == 0:
                with lock:
                    save_cache(cache, cache_path)
                logger.info(f"Quarterly results: {done}/{len(todo)} checked")
    save_cache(cache, cache_path)
    logger.info(f"Quarterly results: {stats}")
    return stats


# ═════════════════════════════ summary ═════════════════════════════

def _g(cur, base):
    """Growth % or None. Negative/zero base -> None (growth from a loss is undefined)."""
    if cur is None or base is None or base <= 0:
        return None
    # (Kept even when huge, e.g. ₹1 cr -> ₹16 cr: it still counts for the ratings; the
    # Results sheet marks values above +1,000% as coming from a tiny base.)
    return (cur / base - 1) * 100


def _opm(f):
    if not f or not f.get("revenue"):
        return None
    if f.get("pbt") is None or (f.get("fin_cost") is None and f.get("dep") is None):
        return None      # banks / insurers: operating margin isn't meaningful
    base = f.get("pbt_pre_exc") if f.get("pbt_pre_exc") is not None else f["pbt"]   # ignore one-off items
    op = base + (f.get("fin_cost") or 0) + (f.get("dep") or 0) - (f.get("other_income") or 0)
    return op / f["revenue"] * 100


def summarize(tickers=None, config=None, cache_path=CACHE_PATH, *, as_of=None, cache=None):
    """Summarize the cache. Historical runs use only earlier broadcast days (IST).

    Filter before choosing revisions, deriving quarterly figures or computing
    reference sizes. A date-only or after-market filing cannot enter that day's
    decision. The original latest-report mode remains available without as_of.
    """
    c = _cfg(config)
    if cache is None:
        cache = load_cache(cache_path)
    cutoff = datetime.fromisoformat(str(as_of)[:10]) if as_of is not None else None
    out = {}
    symbols = cache["tickers"] if tickers is None else tickers
    for sym in symbols:
        ent = cache["tickers"].get(sym, {})
        filings = ent.get("filings", [])
        if cutoff is not None:
            filings = [f for f in filings if f.get("bc") and f["qe"] < f["bc"][:10] < cutoff.date().isoformat()]
        best = _choose(filings)
        qes = sorted({k[0] for k in best}, reverse=True)
        if not qes:
            continue

        def raw(q, b):
            f = best.get((q, b))
            return (cache["figures"].get(f["xbrl"]) or None) if f else None

        memo = {}

        # Financial-year start month for THIS company (most are April; ABB/Siemens/Castrol
        # use January, P&G July). Read from any year-to-date filing's start date.
        starts = [datetime.strptime(r_["_start"], "%Y-%m-%d").month
                  for (q_, b_) in best for r_ in [raw(q_, b_)]
                  if r_ and r_.get("_days", 90) > 100 and r_.get("_start")]
        fy_start = max(set(starts), key=starts.count) if starts else 4

        def fq(qd):
            """Quarter number (1-4) within this company's financial year."""
            return ((qd.month - fy_start) % 12) // 3 + 1

        # Typical 3-month revenue (or income) for this company, from filings that are
        # genuinely quarterly. Used to catch filings whose numbers are quarterly but
        # whose context is dated as year-to-date (seen on AXISBANK Sep-2025).
        def _size(r):
            return (r or {}).get("revenue") or (r or {}).get("income")

        ref = {}
        for (q_, b_), f_ in best.items():
            r_ = cache["figures"].get(f_["xbrl"])
            if r_ and r_.get("_days", 90) <= 100 and _size(r_):
                ref.setdefault(b_, []).append(abs(_size(r_)))
        ref = {b_: sorted(v)[len(v) // 2] for b_, v in ref.items()}

        def is_ytd(q, b, r):
            """True if filing r really holds year-to-date figures. A few companies tag a single
            quarter's numbers with a year-to-date period (AXISBANK Sep-2025). Genuine YTD for
            quarter n is ~n quarters big, so compare with the PREVIOUS quarter's 3-month figure
            (robust for fast growers); fall back to the company's typical quarter."""
            if not r or r.get("_days", 90) <= 100:
                return False
            qd = datetime.strptime(q, "%Y-%m-%d")
            n = fq(qd)
            if n == 1:
                return False
            size = _size(r)
            if not size:
                return True
            prev = fig(_shift_q(qd, -1).strftime("%Y-%m-%d"), b)     # earlier quarter: no cycle
            p_size = _size(prev)
            if p_size:
                return abs(size) >= (n - 0.5) * abs(p_size)
            typical = ref.get(b)
            if typical:
                return abs(size) >= (n - 0.5) * 0.8 * typical
            return True

        def ytd(q, b):
            """Year-to-date figures for quarter q (Apr-1 to q), or None."""
            key = ("y", q, b)
            if key in memo:
                return memo[key]
            qd = datetime.strptime(q, "%Y-%m-%d")
            r = raw(q, b)
            out_ = None
            if r and is_ytd(q, b, r):
                out_ = r                                    # filed as YTD already
            elif r and fq(qd) == 1:
                out_ = r                                    # Q1: quarter == YTD
            elif r:
                prev = ytd(_shift_q(qd, -1).strftime("%Y-%m-%d"), b)
                if prev:
                    out_ = {k: r[k] + prev[k] for k in DERIVABLE if k in r and k in prev}
            memo[key] = out_
            return out_

        def fig(q, b):
            """Three-month figures for quarter q, deriving them from YTD when needed."""
            key = ("q", q, b)
            if key in memo:
                return memo[key]
            r = raw(q, b)
            out_ = None
            memo[key] = None                               # guard against re-entry via is_ytd
            if r and not is_ytd(q, b, r):
                out_ = r
            elif r:
                qd = datetime.strptime(q, "%Y-%m-%d")
                prev = ytd(_shift_q(qd, -1).strftime("%Y-%m-%d"), b) if fq(qd) > 1 else None
                if prev:
                    out_ = {k: r[k] - prev[k] for k in DERIVABLE if k in r and k in prev}
                    out_["_derived"] = True
            memo[key] = out_
            return out_ or None

        # Latest quarter = newest one whose figures we actually have (a failed download of
        # the newest filing must not make the whole company disappear).
        L = next((q for q in qes if fig(q, "C") or fig(q, "S")), None)
        if L is None or (cutoff is not None and L != qes[0]):
            continue
        Ld = datetime.strptime(L, "%Y-%m-%d")
        P, Y, PY = (_shift_q(Ld, n).strftime("%Y-%m-%d") for n in (-1, -4, -5))

        # Same basis across comparisons. Prefer consolidated; fall back to standalone
        # when that is the only way to get a like-for-like year-ago comparison.
        basis = None
        for b in ("C", "S"):
            if fig(L, b) and fig(Y, b):
                basis = b
                break
        if basis is None:
            basis = "C" if fig(L, "C") else ("S" if fig(L, "S") else None)
        if basis is None:
            continue
        cur, prv, ya, pya = fig(L, basis), fig(P, basis), fig(Y, basis), fig(PY, basis)
        fl = best[(L, basis)]
        bc = datetime.fromisoformat(fl["bc"])
        g = lambda k, a, b: _g((a or {}).get(k), (b or {}).get(k))
        m = {
            "qe": L, "label": fy_label(Ld, fy_start), "basis": "Consolidated" if basis == "C" else "Standalone",
            "result_dt": bc, "days_since": ((cutoff or datetime.now()) - bc).days,
            "audited": fl.get("audited", ""),
            "revenue": cur.get("revenue"), "pat": cur.get("pat"), "eps": cur.get("eps"),
            "opm": _opm(cur), "opm_ly": _opm(ya),
            "rev_yoy": g("revenue", cur, ya), "rev_qoq": g("revenue", cur, prv),
            "pat_yoy": g("pat", cur, ya), "pat_qoq": g("pat", cur, prv),
            "eps_yoy": g("eps", cur, ya),
            "prev_pat_yoy": g("pat", prv, pya),
            "prev_rev_yoy": g("revenue", prv, pya),
            "loss": cur.get("pat") is not None and cur["pat"] < 0,
            # back to profit, and a real one: at least 1% of revenue (not a rounding-level ₹0 cr)
            "turnaround": ((cur.get("pat") or 0) > 0.01 * abs(cur.get("revenue") or cur.get("income") or 0)
                           and ya is not None and (ya.get("pat") or 0) < 0),
        }
        m["derived"] = bool(cur.get("_derived"))     # quarter = YTD minus previous YTD
        # EPS is per share: after a split/bonus the year-ago EPS is on the old share count
        # (KOTAKBANK: PAT +26% but EPS -75%). When EPS and PAT growth disagree by more than
        # a share-count change could explain organically, EPS YoY is blanked.
        if m["eps_yoy"] is not None and m["pat_yoy"] is not None:
            er, pr = 1 + m["eps_yoy"] / 100, 1 + m["pat_yoy"] / 100
            if pr > 0 and not (0.85 <= er / pr <= 1.18):    # catches even a 1:4 bonus (0.8)
                m["eps_yoy"] = None
        # YoY history for the last N quarters, newest first: [(label, rev_yoy, pat_yoy), ...]
        hist = []
        for k in range(c["history_quarters"]):
            qd = _shift_q(Ld, -k)
            qs, ys = qd.strftime("%Y-%m-%d"), _shift_q(qd, -4).strftime("%Y-%m-%d")
            a, b_ = fig(qs, basis), fig(ys, basis)
            hist.append((fy_label(qd, fy_start), g("revenue", a, b_), g("pat", a, b_)))
        m["yoy_hist"] = hist
        m["opm_chg"] = (m["opm"] - m["opm_ly"]) if m["opm"] is not None and m["opm_ly"] is not None else None
        m["accel"] = (m["pat_yoy"] is not None and m["prev_pat_yoy"] is not None and m["pat_yoy"] > 0
                      and m["pat_yoy"] > m["prev_pat_yoy"] + c["accel_pp"])   # "falling less" isn't acceleration
        ry, py = m["rev_yoy"], m["pat_yoy"]
        if (m["loss"] or (py is not None and py <= c["weak_pat_yoy"])
                or (py is not None and py < 0 and (ry is None or ry < 5))):
            v = "WEAK"
        elif ((m["turnaround"] and ry is not None and ry >= c["strong_rev_yoy"])
              or (ry is not None and py is not None
                  and ry >= c["strong_rev_yoy"] and py >= c["strong_pat_yoy"])):
            v = "STRONG"      # a return to profit counts only if revenue is also growing
        elif ry is None and py is None:
            v = "N/A"
        else:
            v = "MIXED"
        m["verdict"] = v
        if v != "N/A":
            m["why_na"] = ""
        elif ya is None and any(k[0] == Y for k in best):
            m["why_na"] = "year-ago filing listed but not downloaded/readable"
        elif ya is None:
            m["why_na"] = "year-ago quarter not in NSE's Integrated Filing feed"
        else:
            m["why_na"] = "revenue/profit not found in filing (different format?)"
        out[sym] = m
    return out


def one_line(m):
    """'Q2 FY27 (03-Nov): Rev +18% · PAT +32% YoY ↑ · STRONG'."""
    if not m:
        return ""
    parts = []
    if m["rev_yoy"] is not None:
        parts.append(f"Rev {m['rev_yoy']:+.0f}%")
    if m["turnaround"]:
        parts.append("PAT turned profit")
    elif m["loss"]:
        parts.append("PAT loss")
    elif m["pat_yoy"] is not None:
        parts.append(f"PAT {m['pat_yoy']:+.0f}%")
    body = (" · ".join(parts) + " YoY" + (" (accelerating)" if m["accel"] else "")) if parts \
        else "no YoY comparison yet"
    return (f"{m['label']} ({m['result_dt']:%d-%b}): {body} · {m['verdict']}"
            + (" (qtr derived from YTD)" if m.get("derived") else ""))


def result_events(tickers=None, cache_path=CACHE_PATH):
    """{ticker: [datetime,...]} earliest broadcast per quarter (for the PEAD sheet)."""
    cache = load_cache(cache_path)
    out = {}
    for sym, ent in cache["tickers"].items():
        if tickers is not None and sym not in tickers:
            continue
        first = {}
        for f in ent.get("filings", []):
            bc = datetime.fromisoformat(f["bc"])
            if f["qe"] not in first or bc < first[f["qe"]]:
                first[f["qe"]] = bc
        if first:
            out[sym] = sorted(first.values())
    return out


# ═════════════════════════════ CLI ═════════════════════════════

def _debug(tickers, cfg):
    out_dir = os.path.join(HERE, "debug_xbrl")
    os.makedirs(out_dir, exist_ok=True)
    nse = _NSE(_cfg(cfg)["delay_s"])
    cache = load_cache()
    for sym in tickers:
        print(f"\n=== {sym} " + "=" * (60 - len(sym)))
        # every filing type, unfiltered
        r = nse.get(LIST_URL, params={"index": "equities", "symbol": sym, "page": 1, "size": 40},
                    referer=f"{WARM_URL}?symbol={sym}")
        rows = []
        try:
            d = r.json()
            rows = d if isinstance(d, list) else (d.get("data") or [])
        except Exception:
            print(f"  list: HTTP {r.status_code}, not JSON: {r.text[:120]!r}")
        types = {}
        for x in rows:
            types[x.get("type")] = types.get(x.get("type"), 0) + 1
        print(f"  all filing types: {types or 'NONE'}")
        fins = [x for x in rows if x.get("type") == FIN_TYPE]
        for x in fins[:10]:
            link = x.get("xbrl") or ""
            cached = cache["figures"].get(link)
            state = "not downloaded" if cached is None else ("EMPTY parse" if not cached else
                                                            "ok: " + ",".join(sorted(cached)))
            print(f"  {x.get('qe_Date')}  {str(x.get('consolidated'))[:12]:12s} {x.get('broadcast_Date')}  "
                  f"{x.get('xbrlFileSize', '')}  [{state}]")
        if not fins:
            continue
        filings = _list_filings(nse, sym)
        best = _choose(filings)
        need = _needed_quarters(filings)
        latest = need[0] if need else None
        year_ago = _shift_q(datetime.strptime(latest, "%Y-%m-%d"), -4).strftime("%Y-%m-%d") if latest else None
        for qe in [q for q in (latest, year_ago) if q]:
            f = best.get((qe, "C")) or best.get((qe, "S"))
            if not f:
                print(f"  {qe}: no filing")
                continue
            r = nse.get(f["xbrl"], referer=f"{WARM_URL}?symbol={sym}", timeout=60)
            print(f"  {qe} ({f['basis']}) XBRL: HTTP {r.status_code}, {len(r.content):,} bytes")
            if r.status_code != 200:
                continue
            fn = os.path.join(out_dir, f"{re.sub(r'[^A-Za-z0-9_-]', '_', sym)}_{qe}_{f['basis']}.xml")
            with open(fn, "wb") as fh:
                fh.write(r.content)
            text = r.text
            qe_s = qe
            ctxs = []
            for cid, body in _CTX.findall(text):
                ed = re.search(r"<(?:[\w.-]+:)?endDate>([^<]+)<", body)
                sd = re.search(r"<(?:[\w.-]+:)?startDate>([^<]+)<", body)
                if ed and ed.group(1).strip() == qe_s:
                    dims = "dims" if ("explicitMember" in body or "typedMember" in body) else "plain"
                    ctxs.append(f"{cid}:{sd.group(1).strip() if sd else '?'}:{dims}")
            print(f"  contexts ending {qe_s}: {len(ctxs)}  e.g. {ctxs[:6]}")
            names = sorted(set(re.findall(r"<([\w.-]+:[A-Za-z]+)\b[^>]*contextRef=", text)))
            key = [n for n in names if re.search(r"(?i)profit|revenue|income|premium|loss|earning", n)]
            print(f"  {len(names)} element names; revenue/profit-like ({len(key)}): {key[:40]}")
            print(f"  our parser reads: {parse_xbrl(text, datetime.strptime(qe, '%Y-%m-%d'))}")
            print(f"  saved: {fn}")


def _read_tickers():
    p = os.path.join(HERE, "tickers.txt")
    with open(p, encoding='utf-8') as f:
        return [l.strip().upper() for l in f if l.strip() and not l.startswith("#")]


def main():
    for _s in (sys.stdout, sys.stderr):          # Windows-safe output (₹, ✓, →)
        try:
            _s.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    ap = argparse.ArgumentParser(description="NSE quarterly results (Integrated Filing - Financials)")
    ap.add_argument("tickers", nargs="*")
    ap.add_argument("--backfill", action="store_true", help="all tickers in tickers.txt, no cap")
    ap.add_argument("--force", action="store_true", help="re-check even if not due")
    ap.add_argument("--show", action="store_true", help="print cached results only (no network)")
    ap.add_argument("--debug", action="store_true",
                    help="for the given tickers: list every filing NSE has, download the latest and "
                         "year-ago XBRL to debug_xbrl/, and show which figures/contexts they contain")
    ap.add_argument("--repair", action="store_true",
                    help="re-check (force) every ticker with no results or no YoY comparison")
    ap.add_argument("--missing", action="store_true",
                    help="list tickers with no results or no YoY comparison, and why (no network)")
    a = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    cfg = {}
    try:
        with open(os.path.join(HERE, "config.json"), encoding='utf-8') as f:
            cfg = json.load(f)
    except Exception:
        pass
    tickers = [t.upper() for t in a.tickers] or _read_tickers()
    if a.debug:
        _debug(tickers, cfg)
        return
    if a.repair:
        s0 = summarize(set(tickers), cfg)
        bad = [t for t in tickers if t not in s0 or s0[t]["verdict"] == "N/A"]
        print(f"Repairing {len(bad)} tickers (no results / no YoY comparison)...")
        refresh(bad, cfg, max_tickers=0, force=True, verbose=True)
        s1 = summarize(set(tickers), cfg)
        still = [t for t in bad if t not in s1 or s1[t]["verdict"] == "N/A"]
        print(f"Fixed {len(bad) - len(still)}/{len(bad)}. Still missing: {', '.join(still) or 'none'}")
        print("Run --missing to see why for the rest.")
        return
    if a.missing:
        cache = load_cache()
        s = summarize(set(tickers), cfg)
        none = [t for t in tickers if t not in s]
        print(f"\nNo results ({len(none)}):")
        for t in none:
            ent = cache["tickers"].get(t)
            if ent is None:
                why = "never checked (run --backfill)"
            elif not ent.get("filings"):
                why = "NSE returned no Integrated Filing - Financials (renamed/delisted/new listing?)"
            else:
                why = "filings found but figures could not be read from the XBRL"
            print(f"  {t:14s} {why}")
        na = [t for t in tickers if t in s and s[t]["verdict"] == "N/A"]
        print(f"\nNo YoY comparison ({len(na)}):")
        for t in na:
            print(f"  {t:14s} {s[t]['label']}  {s[t]['why_na']}")
        return
    if not a.show:
        t0 = time.time()
        refresh(tickers, cfg, max_tickers=0 if (a.backfill or a.tickers) else None,
                force=a.force or bool(a.tickers), verbose=True)
        print(f"done in {(time.time() - t0) / 60:.1f} min")
    s = summarize(set(tickers), cfg)
    print(f"\n{len(s)}/{len(tickers)} tickers have results cached")
    for t in (a.tickers or sorted(s, key=lambda x: s[x]['result_dt'], reverse=True)[:15]):
        m = s.get(t.upper())
        if not m:
            print(f"  {t:12s} —")
            continue
        print(f"  {t:12s} {one_line(m)}   [Rev ₹{m['revenue'] or 0:,.0f} cr, PAT ₹{m['pat'] or 0:,.0f} cr, "
              f"EPS {m['eps'] if m['eps'] is not None else '—'}, OPM "
              f"{(str(round(m['opm'], 1)) + '%') if m['opm'] is not None else '—'}, {m['basis']}]")


if __name__ == "__main__":
    main()
