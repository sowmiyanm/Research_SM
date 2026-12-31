"""
compounders.py — consistent 15%+ growers, and the ★ VERY IMPORTANT BUY trigger.

WHAT IT FINDS
  A COMPOUNDER is a company whose revenue AND net profit each grew at least
  `min_rev_yoy` / `min_pat_yoy` percent (default 15%) year-on-year in EACH of the
  last `quarters` quarters (default 3), from NSE quarterly filings
  (quarterly_results.py). Consistency is the point: one great quarter is not enough.
  Tier: "20%+" when every one of those quarters is at or above `tier2_pct` (20%) on both.

  ★ VERY IMPORTANT BUY fires when a compounder also has, THIS WEEK:
    - a weekly BUY or ADD signal (Signals sheet),
    - RS > 0 vs the Nifty 500,
    - a price inside the buy zone (0 to +8% above the 30-week line, not on hold),
    - enough liquidity (ADV ≥ stage_analysis.min_adv_crore) and fresh data.
  A compounder with a BUY/ADD that is extended or on hold this week shows as
  "VIB — WAIT" (not yet buyable); one in a healthy uptrend without a fresh trigger is
  "COMPOUNDER — WAIT FOR TRIGGER".

HISTORY ("on a regular basis")
  Every run records the compounders and VIB flags in data_cache/compounder_history.json,
  so the sheet shows when each name first qualified, how many reports it has qualified
  in, and when it last fired ★. Nothing else depends on this file; deleting it only
  resets those counters.

Settings: config.json → "compounders". All keys have defaults here.
"""

import json
import logging
import os
from datetime import datetime

import numpy as np
import pandas as pd
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

logger = logging.getLogger(__name__)
HERE = os.path.dirname(os.path.abspath(__file__))
HISTORY = os.path.join(HERE, "data_cache", "compounder_history.json")

DEFAULTS = {
    "enabled": True,
    "quarters": 3,          # consecutive quarters that must all pass
    "min_rev_yoy": 15.0,    # % revenue growth vs same quarter last year
    "min_pat_yoy": 15.0,    # % profit growth vs same quarter last year
    "tier2_pct": 20.0,      # all quarters ≥ this on both = "20%+" tier
    "show_near_miss": True, # also list companies that passed all but one quarter
}

_B = Font(bold=True)
_C = Alignment(horizontal="center", vertical="center", wrap_text=True)
_W = Alignment(wrap_text=True, vertical="center")


def _fill(h):
    return PatternFill(start_color=h, end_color=h, fill_type="solid")


VIB_FILL, VIB_FONT = _fill("C00000"), Font(bold=True, color="FFFFFF", size=12)
GOOD, OKAY, WARN, GREY, HDR = _fill("C6E0B4"), _fill("E2EFDA"), _fill("FFF2CC"), _fill("EDEDED"), _fill("D9D9D9")


def _cfg(config):
    c = dict(DEFAULTS)
    c.update((config or {}).get("compounders", {}) or {})
    return c


def classify(m, c):
    """(n_pass, n_known, tier) for one company's results summary m (from quarterly_results)."""
    hist = (m or {}).get("yoy_hist") or []
    hist = hist[: c["quarters"]]
    n_pass = n_known = 0
    all_t2 = True
    for _, ry, py in hist:
        if ry is None or py is None:
            all_t2 = False
            continue
        n_known += 1
        if ry >= c["min_rev_yoy"] and py >= c["min_pat_yoy"]:
            n_pass += 1
        if not (ry >= c["tier2_pct"] and py >= c["tier2_pct"]):
            all_t2 = False
    tier = "20%+" if (n_pass == c["quarters"] and all_t2) else ("15–20%" if n_pass == c["quarters"] else "")
    return n_pass, n_known, tier


def _load_history():
    if not os.path.exists(HISTORY):
        return {}
    try:
        with open(HISTORY, encoding="utf-8") as f:
            h = json.load(f)
        if not isinstance(h, dict):
            raise ValueError("not a {ticker: ...} object")
        return h
    except Exception as e:
        # Don't let one bad edit wipe the record: keep the broken file aside, start fresh.
        bad = HISTORY + f".broken-{datetime.now():%Y%m%d-%H%M%S}"
        try:
            os.replace(HISTORY, bad)
        except OSError:
            pass
        logger.warning(f"Compounders: {HISTORY} unreadable ({e}) - kept as {os.path.basename(bad)}, "
                       f"starting a new history. Fix and rename it back to restore.")
        return {}


def _save_history(h):
    try:
        os.makedirs(os.path.dirname(HISTORY), exist_ok=True)
        tmp = HISTORY + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(h, f, indent=1)
        os.replace(tmp, HISTORY)
    except Exception as e:
        logger.warning(f"Compounders: could not save history ({e})")


def evaluate(g, ticker_data, results):
    """Return (rows, vib_list). g = ExcelReportGenerator (results summary, quality, metadata)."""
    from action_plan import entry_status
    c = _cfg(g.config)
    qr = getattr(g, "_qr", {}) or {}
    sa = getattr(g, "_sa", {}) or {}
    ext_max = sa.get("max_entry_ext_pct", 8.0)
    min_adv = sa.get("min_adv_crore", 3)
    stale = g._stale_ticker_set(ticker_data)
    rows = []
    for t, m in qr.items():
        if t not in ticker_data:
            continue
        n_pass, n_known, tier = classify(m, c)
        full = n_pass == c["quarters"]
        near = c["show_near_miss"] and n_pass == c["quarters"] - 1 and n_known == c["quarters"]
        if not (full or near):
            continue
        r = results.get(t) or {}
        status, why = "", ""
        if full:
            liquid = pd.notna(r.get("adv_cr")) and r.get("adv_cr", 0) >= min_adv   # unknown ADV fails
            rs_ok = pd.notna(r.get("rs")) and r.get("rs", 0) > 0
            if t in stale or not r:
                status, why = "COMPOUNDER — NO PRICE DATA", "price data stale/missing"
            elif r.get("entry_block") and liquid:
                status, why = "COMPOUNDER — WAIT FOR TRIGGER", r["entry_block"]
            elif r.get("action") in ("BUY", "ADD") and rs_ok and liquid:
                state, txt = entry_status(r, ext_max)
                if state == "valid":
                    status, why = "★ VERY IMPORTANT BUY", f"weekly {r['action']} + RS>0 + {txt.split(':', 1)[1].strip()}"
                else:
                    status, why = "VIB — WAIT", f"weekly {r['action']} but {txt}"
            elif r.get("action") in ("BUY", "ADD") and not liquid:
                adv = r.get("adv_cr")
                status, why = "COMPOUNDER — ILLIQUID", (f"ADV ₹{adv:.1f} cr < {min_adv} cr" if pd.notna(adv)
                                                       else "traded value unknown")
            elif r.get("stage") == 2 and rs_ok:
                status, why = "COMPOUNDER — WAIT FOR TRIGGER", "uptrend, beating the market; buy on the next weekly BUY/ADD"
            elif r.get("stage") == 2:
                status, why = "COMPOUNDER — LAGGING MARKET", "uptrend but RS ≤ 0 (rule: don't buy laggards)"
            else:
                from stage_analysis import STAGE_NAMES
                status, why = "COMPOUNDER — NOT IN UPTREND", f"business strong, price trend {STAGE_NAMES.get(r.get('stage', 0), 'N/A')}: wait"
        else:
            status, why = "NEAR MISS", f"{n_pass} of {c['quarters']} quarters passed"
        rows.append({"t": t, "m": m, "r": r, "n_pass": n_pass, "tier": tier,
                     "status": status, "why": why})

    order = {"★ VERY IMPORTANT BUY": 0, "VIB — WAIT": 1, "COMPOUNDER — WAIT FOR TRIGGER": 2,
             "COMPOUNDER — LAGGING MARKET": 3, "COMPOUNDER — NOT IN UPTREND": 4,
             "COMPOUNDER — ILLIQUID": 5, "COMPOUNDER — NO PRICE DATA": 6, "NEAR MISS": 7}
    rows.sort(key=lambda x: (order.get(x["status"], 9), 0 if x["tier"] == "20%+" else 1,
                             -np.nanmean([p for _, _, p in x["m"]["yoy_hist"][: c["quarters"]] if p is not None] or [0])))

    # history
    h = _load_history()
    day = max((pd.to_datetime(df["date"]).max() for df in ticker_data.values()
               if df is not None and not df.empty), default=pd.Timestamp.now()).strftime("%Y-%m-%d")
    for x in rows:
        if x["status"] == "NEAR MISS":
            continue
        e = h.setdefault(x["t"], {"first": day, "reports": [], "vib": []})
        if day not in e["reports"]:
            e["reports"].append(day)
        if x["status"] == "★ VERY IMPORTANT BUY" and day not in e["vib"]:
            e["vib"].append(day)
        x["hist"] = e
    _save_history(h)
    vib = [x for x in rows if x["status"] == "★ VERY IMPORTANT BUY"]
    logger.info(f"Compounders: {sum(1 for x in rows if x['status'] != 'NEAR MISS')} compounders, "
                f"{len(vib)} ★ VERY IMPORTANT BUY")
    return rows, vib


def build_sheet(g, wb, ticker_data, results, insert_at=None):
    c = _cfg(g.config)
    if not c["enabled"]:
        return []
    rows, vib = evaluate(g, ticker_data, results)
    ws = wb.create_sheet("Compounders", insert_at) if insert_at is not None else wb.create_sheet("Compounders")
    n_comp = sum(1 for x in rows if x["status"] != "NEAR MISS")
    ws.cell(row=1, column=1, value=(
        f"COMPOUNDERS — revenue AND profit up ≥{c['min_rev_yoy']:g}% / ≥{c['min_pat_yoy']:g}% YoY in each of the "
        f"last {c['quarters']} quarters  |  {n_comp} compounders  |  ★ VERY IMPORTANT BUY: {len(vib)}"
    )).font = Font(bold=True, size=14)
    ws.cell(row=2, column=1, value=(
        "★ VERY IMPORTANT BUY = a compounder with THIS WEEK's weekly BUY/ADD, beating the Nifty 500, inside the buy "
        "zone (0 to +8% above the 30-week line) and liquid. VIB — WAIT = compounder with a BUY/ADD that is extended or "
        "on hold. WAIT FOR TRIGGER = compounder in an uptrend: buy on its next BUY/ADD. Growth from a loss or "
        "missing quarters doesn't count. 'Reports flagged' counts how many of your reports listed it (since this "
        "sheet started). Use 'Buy up to', 'Stop' and 'Qty' on the Action Plan.")).font = Font(italic=True, size=10)
    ws.cell(row=2, column=1).alignment = _W
    if not rows:
        ws.cell(row=4, column=1, value=(
            "No company passes yet. If this is the first run after adding this sheet, run 'run results' once "
            "so the extra quarter of history is downloaded."))
        return vib
    nq = c["quarters"]
    labels = [lab for lab, _, _ in rows[0]["m"]["yoy_hist"][:nq]]
    headers = (["STOCK", "Sector", "Status", "Why", "Tier"]
               + [f"Rev YoY {l}" for l in labels] + [f"PAT YoY {l}" for l in labels]
               + ["Kite ROE %", "Quality", "Signals Action", "Stage", "RS Nifty 500 %", "vs 30W line %",
                  "Close", "ADV cr", "First qualified", "Reports flagged", "Last ★"])
    hdr = 4
    for j, hname in enumerate(headers, 1):
        cl = ws.cell(row=hdr, column=j, value=hname)
        cl.font = _B; cl.fill = HDR; cl.alignment = _C
    from stage_analysis import STAGE_NAMES
    for i, x in enumerate(rows):
        ri = hdr + 1 + i
        m, r = x["m"], x["r"]
        q, _, rec = g._quality(x["t"])
        vals = [x["t"], g.ticker_metadata.get(x["t"], {}).get("department", ""), x["status"], x["why"], x["tier"]]
        vals += [(ry / 100 if ry is not None else None) for _, ry, _ in m["yoy_hist"][:nq]]
        vals += [(py / 100 if py is not None else None) for _, _, py in m["yoy_hist"][:nq]]
        ext = (r["close"] / r["sma30w"] - 1) if r and r.get("sma30w") else None
        hist = x.get("hist") or {}
        vals += [(rec or {}).get("roe") if rec else None, q or None, r.get("action"),
                 STAGE_NAMES.get(r.get("stage", 0), "") if r else "", r.get("rs"), ext,
                 r.get("close"), r.get("adv_cr"), hist.get("first"), len(hist.get("reports", [])) or None,
                 (hist.get("vib") or [None])[-1]]
        fmts = [None] * 5 + ["+0%;-0%"] * (2 * nq) + ["0.0", None, None, None, "+0.0%;-0.0%", "+0.0%;-0.0%",
                                                       "#,##0.00", "0.0", None, "0", None]
        for j, (v, f) in enumerate(zip(vals, fmts), 1):
            if isinstance(v, float) and not np.isfinite(v):
                v = None
            cl = ws.cell(row=ri, column=j, value=v)
            if f and v is not None:
                cl.number_format = f
            cl.alignment = _W if j == 4 else _C
        ws.cell(row=ri, column=1).font = _B
        st = ws.cell(row=ri, column=3)
        if x["status"] == "★ VERY IMPORTANT BUY":
            for j in (1, 3):
                ws.cell(row=ri, column=j).fill = VIB_FILL
                ws.cell(row=ri, column=j).font = VIB_FONT
        elif x["status"] == "VIB — WAIT":
            st.fill = WARN; st.font = _B
        elif x["status"].startswith("COMPOUNDER — WAIT"):
            st.fill = GOOD
        elif x["status"] == "NEAR MISS":
            for j in range(1, len(headers) + 1):
                ws.cell(row=ri, column=j).fill = GREY
        if x["tier"] == "20%+":
            ws.cell(row=ri, column=5).fill = GOOD; ws.cell(row=ri, column=5).font = _B
        for j in range(6, 6 + 2 * nq):
            v = ws.cell(row=ri, column=j).value
            if v is not None and x["status"] != "NEAR MISS":
                ws.cell(row=ri, column=j).fill = GOOD if v * 100 >= c["min_rev_yoy"] else WARN
    last = hdr + len(rows)
    ws.auto_filter.ref = f"A{hdr}:{get_column_letter(len(headers))}{last}"
    ws.freeze_panes = f"B{hdr + 1}"
    widths = [13, 22, 26, 46, 8] + [10] * (2 * nq) + [8, 9, 11, 12, 10, 10, 10, 8, 11, 9, 11]
    for j, w in enumerate(widths, 1):
        ws.column_dimensions[get_column_letter(j)].width = w
    ws.sheet_properties.tabColor = "C00000"
    return vib
