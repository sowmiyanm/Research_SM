#!/usr/bin/env python3
"""
probe_nse_api.py — diagnose where (and whether) NSE publishes quarterly results.

Use this if the Results sheet stops updating (NSE changed its website/API). It:
  * scans NSE's Integrated Filing page scripts and prints every /api/... address they use
    (so a renamed endpoint can be spotted and copied into quarterly_results.py LIST_URL),
  * calls the current results-list API for a few tickers and shows the records,
  * downloads the latest XBRL filing and prints the figures found in it.
History: the old feeds (corporates-financial-results, results-comparision) froze at the
Dec-2024 quarter; results since Mar-2025 are under "Integrated Filing - Financials".

    python probe_nse_api.py
    python probe_nse_api.py EMCURE TIMKEN

Read-only; saves raw responses to probe_output2/. Send back the console output
(and ideally the zipped probe_output2/ folder).
"""

import json
import os
import re
import sys
import time

import requests

BASE = "https://www.nseindia.com"
HEADERS = {
    "User-Agent": ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
                   "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"),
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "en-US,en;q=0.9",
    "Accept-Encoding": "gzip, deflate",
    "Connection": "keep-alive",
}

XBRL_TAGS = [
    "RevenueFromOperations", "Income", "ProfitBeforeTax", "ProfitLossForPeriod",
    "ProfitLossForPeriodFromContinuingOperations", "BasicEarningsLossPerShareFromContinuingOperations",
    "BasicEarningsLossPerShareFromContinuingAndDiscontinuedOperations",
    "FinanceCosts", "DepreciationDepletionAndAmortisationExpense", "Expenses",
    "InterestEarned",  # banks
]


def parse_xbrl(text):
    """Return {tag: [(context_id, period, value), ...]} for the tags of interest."""
    # context id -> period text
    periods = {}
    for cid, body in re.findall(r'<(?:[\w.-]+:)?context\b[^>]*\bid="([^"]+)"[^>]*>(.*?)</(?:[\w.-]+:)?context>',
                                text, re.S):
        sd = re.search(r"<(?:[\w.-]+:)?startDate>([^<]+)<", body)
        ed = re.search(r"<(?:[\w.-]+:)?endDate>([^<]+)<", body)
        inst = re.search(r"<(?:[\w.-]+:)?instant>([^<]+)<", body)
        dims = "+dim" if "explicitMember" in body or "typedMember" in body else ""
        if sd and ed:
            periods[cid] = f"{sd.group(1)}→{ed.group(1)}{dims}"
        elif inst:
            periods[cid] = f"@{inst.group(1)}{dims}"
    out = {}
    for tag in XBRL_TAGS:
        hits = re.findall(r'<(?:[\w.-]+:)?' + tag + r'\b[^>]*contextRef="([^"]+)"[^>]*>([^<]+)<', text)
        if hits:
            out[tag] = [(c, periods.get(c, "?"), v.strip()) for c, v in hits]
    return out, len(periods)


OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "probe_output")
TICKERS = [t.upper() for t in sys.argv[1:]] or ["EMCURE", "RELIANCE", "TIMKEN"]
TYPES = ["Integrated Filing- Financials", "Integrated Filing - Financials", None]


def save(name, content):
    os.makedirs(OUT, exist_ok=True)
    with open(os.path.join(OUT, re.sub(r"[^A-Za-z0-9_.-]", "_", name)),
              "wb" if isinstance(content, bytes) else "w") as f:
        f.write(content)


def show_records(label, data):
    rows = data if isinstance(data, list) else (data.get("data") or data.get("rows") or [])
    if not isinstance(rows, list):
        print(f"      structure: {str(data)[:200]}")
        return []
    print(f"      {label}: {len(rows)} records")
    if rows:
        print(f"      keys: {sorted(rows[0].keys())}")
        for r in rows[:5]:
            short = {k: str(v)[:40] for k, v in r.items()
                     if any(w in k.lower() for w in ("period", "date", "qtr", "quarter", "type",
                                                     "consol", "symbol", "xbrl", "audit", "year"))}
            print(f"        - {short}")
    return rows


def find_xbrl_links(obj):
    txt = json.dumps(obj)
    return re.findall(r'https?://[^"\s]+?\.xml', txt)


def main():
    for _s in (sys.stdout, sys.stderr):          # Windows-safe output (₹, ✓, →)
        try:
            _s.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    s = requests.Session()
    s.headers.update(HEADERS)
    for warm in (BASE, f"{BASE}/companies-listing/corporate-integrated-filing"):
        try:
            r = s.get(warm, timeout=15)
            print(f"warm-up {warm.split('.com')[1] or '/'}: HTTP {r.status_code}, "
                  f"{len(r.content):,} bytes, cookies={sorted(s.cookies.keys()) or 'NONE'}")
            if 'integrated' in warm and r.status_code == 200:
                save("integrated_page.html", r.text)
                apis = sorted(set(re.findall(r'/api/[A-Za-z0-9_\-/]+', r.text)))
                print(f"  /api/ paths mentioned in page HTML: {apis[:30]}")
                for src in re.findall(r'<script[^>]+src="([^"]+\.js[^"]*)"', r.text)[:25]:
                    url = src if src.startswith("http") else BASE + src
                    try:
                        js = s.get(url, timeout=15).text
                    except Exception:
                        continue
                    hits = sorted(set(m for m in re.findall(r'/api/[A-Za-z0-9_\-/]+', js)
                                      if any(w in m.lower() for w in ("integr", "financ", "result"))))
                    if hits:
                        print(f"  JS {src[-50:]}: {hits}")
        except Exception as e:
            print(f"warm-up failed: {e}")

    for t in TICKERS:
        print(f"\n=== {t} " + "=" * (60 - len(t)))
        q = requests.utils.quote(t)
        ref = f"{BASE}/companies-listing/corporate-integrated-filing?symbol={q}"
        try:
            s.get(f"{BASE}/get-quotes/equity?symbol={q}", timeout=15)
        except Exception:
            pass
        got = None
        for typ in TYPES:
            params = {"index": "equities", "symbol": t, "page": 1, "size": 20}
            if typ:
                params["type"] = typ
            try:
                r = s.get(f"{BASE}/api/integrated-filing-results", params=params,
                          headers={"Referer": ref}, timeout=20)
            except Exception as e:
                print(f"  integrated-filing-results type={typ!r}: FAILED {e}")
                continue
            print(f"  integrated-filing-results type={typ!r}: HTTP {r.status_code}, "
                  f"{r.headers.get('Content-Type', '?').split(';')[0]}, {len(r.content):,} bytes")
            if r.status_code == 200:
                save(f"{t}_integrated_{typ or 'notype'}.json", r.text)
                try:
                    data = r.json()
                except Exception:
                    print(f"      not JSON: {r.text[:150]!r}")
                    continue
                rows = show_records("records", data)
                if rows and got is None:
                    got = data
            time.sleep(0.6)

        if got is not None:
            links = find_xbrl_links(got)
            print(f"  XBRL links found: {len(links)}")
            for link in links[:2]:
                try:
                    r = s.get(link, headers={"Referer": ref}, timeout=20)
                except Exception as e:
                    print(f"  XBRL {link}: FAILED {e}")
                    continue
                print(f"  XBRL {link}\n      HTTP {r.status_code}, {len(r.content):,} bytes")
                if r.status_code == 200:
                    save(f"{t}_{os.path.basename(link)}", r.content)
                    tags, n = parse_xbrl(r.text)
                    print(f"      contexts {n}, figures {len(tags)}")
                    for tag, hits in tags.items():
                        print(f"      {tag[:45]:45s} " + "; ".join(f"{p}={v}" for _, p, v in hits[:3])[:110])
                time.sleep(0.5)
        time.sleep(1.0)
    print(f"\nRaw responses saved in: {OUT}")


if __name__ == "__main__":
    main()
