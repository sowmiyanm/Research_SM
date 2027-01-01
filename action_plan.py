"""
action_plan.py — turns the report into a to-do list, and explains itself.

Adds two sheets to every report:

  "Action Plan" (FIRST sheet) — what to do now, in plain words:
      0. Market status and whether this week's triggers are final
      1. Your holdings: SELL / TIGHTEN / HOLD, with the exact exit price
      2. New buy candidates: each BUY/ADD with a 7-point checklist, buy zone,
         stop, risk %, and quantity for a fixed rupee risk
      3. Watch this week: may trigger at Friday's close
      4. Sectors to focus on, with their most-accumulated stocks
      5. Fresh strong results (last 7 days)

  "Guide" (LAST sheet) — how to read every sheet, every action word and colour,
      the weekly routine and the rules, so the workbook can be used without any
      other document.

Settings (config.json → "action_plan"): max_positions, risk_per_trade_inr, max_rows.
This module only READS results computed elsewhere; it never changes them.
"""

import logging
from datetime import datetime
from decimal import Decimal, ROUND_DOWN

from stage_analysis import entry_limit

import numpy as np
import pandas as pd
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

logger = logging.getLogger(__name__)

DEFAULTS = {
    "risk_per_trade_inr": 10000,    # rupees you accept losing if a new trade's stop is hit
    "max_position_inr": 200000,     # never suggest a position bigger than this
    "min_stop_pct": 4.0,            # stops closer than this get hit by normal noise: widen to it
    "max_positions": 12,           # including current holdings
    "max_rows": 25,
    # Catch-up: if the previous report is older than this many days, list every trigger
    # that fired in between (so a missed SELL/BUY is not silently buried in 'Last Trigger').
    "catchup_min_days": 4,
    # A SELL that fired up to this many weeks ago still counts for an open position
    # while the stock remains in Stage 3/4 (you may have missed it).
    "missed_sell_weeks": 8,
}

_B = Font(bold=True)
_H1 = Font(bold=True, size=16)
_H2 = Font(bold=True, size=13, color="FFFFFF")
_IT = Font(italic=True, size=10, color="444444")
_WRAP = Alignment(wrap_text=True, vertical="top")
_C = Alignment(horizontal="center", vertical="center", wrap_text=True)


def _fill(hex_):
    return PatternFill(start_color=hex_, end_color=hex_, fill_type="solid")


SECTION = _fill("1F4E79")
HDR = _fill("D9D9D9")
GOOD, OKAY, BAD, WARN, GREY = _fill("C6E0B4"), _fill("E2EFDA"), _fill("F8CBAD"), _fill("FFF2CC"), _fill("EDEDED")


def _cfg(config):
    c = dict(DEFAULTS)
    c.update((config or {}).get("action_plan", {}) or {})
    return c


def position_limit(config):
    limit = _cfg(config)["max_positions"]
    if type(limit) is not int or limit < 1:
        raise ValueError("action_plan.max_positions must be a positive integer")
    return limit


def _parse_date(v):
    """buy_date in holdings.csv: YYYY-MM-DD preferred; DD-MM-YYYY / DD/MM/YYYY also accepted."""
    if v is None or (isinstance(v, float) and np.isnan(v)) or not str(v).strip():
        return pd.NaT
    s = str(v).strip()
    for fmt in ("%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y", "%d-%b-%Y", "%d %b %Y"):
        try:
            return pd.Timestamp(datetime.strptime(s, fmt))
        except ValueError:
            continue
    return pd.NaT


def position_action(r, holding=None, missed_sell_weeks=8, stale=False):
    """Translate a stock's screen stance (Signals 'Action') into what to do with an
    OPEN position. Returns (action, stop_hit). Shared by Holdings and Action Plan.

    Missed-run safety: a SELL fires on ONE weekly close. If you didn't run the report that
    week, the following weeks show the stock as EXIT-ZONE/AVOID, which would read as merely
    'TIGHTEN'. So if a SELL fired within `missed_sell_weeks` and the stock is still in
    Stage 3/4 (and you didn't buy it after that SELL), the position stays SELL.

    stale=True (price data stopped updating: suspended, renamed, delisted, or a failed
    download) -> 'STALE': no verdict can be read from frozen prices."""
    if stale:
        return "STALE", False
    action = r["action"]
    if action == "ADD":
        if entry_status(r, r.get("max_entry_ext_pct", 8.0))[0] != "valid":
            action = "HOLD-WATCH"
    elif action in ("BUY", "HOLD", "BUY?", "ADD?", "BUY-EXT"):
        action = "HOLD"
    elif action == "EXIT-ZONE":
        action = "TIGHTEN"
    elif action == "NO-BUY":
        action = "HOLD-WEAK"
    elif action in ("BASE", "WATCH"):
        action = "HOLD-WATCH"      # Stage 1: dead money; no adding until Stage 2
    elif action == "AVOID" and r["stage"] == 4:
        action = "SELL"
    # Judged on the last COMPLETED week's close (the method's rule), not a mid-week day.
    stop_hit = r.get("week_close", r["close"]) < r["trail_stop"]
    if stop_hit and action != "SELL":
        action = "SELL"
    if action != "SELL" and r.get("last_signal") == "SELL" and r.get("stage") in (3, 4) \
            and r.get("last_signal_week") is not None:
        wk = pd.Timestamp(r["last_signal_week"])
        bought = _parse_date((holding or {}).get("buy_date"))
        recent = (pd.Timestamp(r["week_end"]) - wk).days <= 7 * missed_sell_weeks
        if recent and pd.isna(bought):
            action = "CHECK-DATE"
        elif recent and bought <= wk:
            action = "SELL"
    return action, stop_hit


_DO = {
    "CHECK-DATE": "earlier SELL found. Verify purchase date before applying that exit",
    "SELL": "exit: the weekly trend has broken",
    "TIGHTEN": "keep, but raise your exit to the stop shown (trend is topping)",
    "WARN": "keep, alert: closed a week below a still-rising line",
    "HOLD-WATCH": "keep, don't add: resting or dipping, watch the stop",
    "HOLD-WEAK": "keep, do not add. Check the signal reason",
    "HOLD": "keep: trend healthy",
    "ADD": "keep; optional top-up (it reclaimed a rising line, RS > 0)",
    "STALE": "CHECK: price data stopped updating (suspended / renamed / failed download) - no signal",
}
_ORDER = ["SELL", "CHECK-DATE", "STALE", "TIGHTEN", "WARN", "HOLD-WATCH", "HOLD-WEAK", "ADD", "HOLD"]


def _num(v):
    return None if v is None or (isinstance(v, float) and not np.isfinite(v)) else v


def _section(ws, row, title, ncol=12):
    c = ws.cell(row=row, column=1, value=title)
    c.font = _H2
    for j in range(1, ncol + 1):
        ws.cell(row=row, column=j).fill = SECTION
    return row + 1


def _header(ws, row, headers):
    for j, h in enumerate(headers, 1):
        c = ws.cell(row=row, column=j, value=h)
        c.font = _B; c.fill = HDR; c.alignment = _C
    return row + 1


def _put(ws, row, col, v, fmt=None, fill=None, bold=False, wrap=False):
    c = ws.cell(row=row, column=col, value=_num(v))
    if fmt and c.value is not None:
        c.number_format = fmt
    if fill is not None:
        c.fill = fill
    if bold:
        c.font = _B
    c.alignment = _WRAP if wrap else _C
    return c


def previous_report_date(before=None):
    """Date of the newest Delivery_Report_YYYY-MM-DD.xlsx older than `before` (or None)."""
    import glob
    import os
    import re
    before = before or datetime.now()
    best = None
    for p in glob.glob("Delivery_Report_*.xlsx"):
        m = re.search(r"(\d{4}-\d{2}-\d{2})", os.path.basename(p))
        if not m:
            continue
        d = datetime.strptime(m.group(1), "%Y-%m-%d")
        if d.date() < before.date() and (best is None or d > best):
            best = d
    return best


_NOT_YET = ("WARN", "SELL", "TIGHTEN", "EXIT-ZONE", "AVOID", "HOLD-WATCH")


def entry_status(r, ext_max):
    """Is a BUY/ADD from an earlier week still a valid entry TODAY? One rule, used by both the
    catch-up list and the buy/watch sections so they never disagree.
    Returns (state, text) with state in valid / hold / missed / invalid."""
    from stage_analysis import STAGE_NAMES
    if r.get("entry_block"):
        return "invalid", r["entry_block"]
    if r.get("action") == "NO-BUY":
        return "invalid", r["reason"]
    line = r["sma30w"]
    if r["stage"] != 2:
        return "invalid", f"No longer valid: now {STAGE_NAMES.get(r['stage'], '?')}"
    if r["close"] < line:
        return "hold", (f"ON HOLD: price slipped below the line. Buy only if Friday closes above "
                        f"₹{line:,.2f}")
    prov = r.get("provisional")
    if prov in _NOT_YET:
        return "hold", (f"ON HOLD: this week's preview has turned {prov}. Re-check after Friday's "
                        f"close (needs a close above ₹{line:,.2f})")
    ext = (r["close"] / line - 1) * 100
    if r["close"] > entry_limit(line, ext_max):
        return "missed", f"Missed the entry: now {ext:+.1f}% above the line. Wait for a pullback (ADD)"
    return "valid", f"Still valid: {ext:+.1f}% above the line, inside the buy zone"


def entry_levels(r, c, ext_max):
    """(buy_up_to, stop, risk_fraction, qty) for a new entry. Shared by sections ★ and 2."""
    stop = r["trail_stop"]
    bs = r.get("base_stop")
    if pd.notna(bs) and bs < r["close"] and bs > stop:
        stop = float(bs)
    if pd.isna(stop) or stop <= 0 or stop >= r["close"]:
        stop = r["close"] * 0.9
    stop = min(stop, r["close"] * (1 - c["min_stop_pct"] / 100))   # not inside daily noise
    limit = entry_limit(r["sma30w"], ext_max)
    price = Decimal(str(limit))
    stop = Decimal(str(stop)).quantize(Decimal("0.01"), rounding=ROUND_DOWN)
    if not 0 < stop < price:
        raise ValueError("Invalid entry or stop")
    distance = price - stop
    qty = min(int(Decimal(str(c["risk_per_trade_inr"])) // distance),
              int(Decimal(str(c["max_position_inr"])) // price))
    return limit, float(stop), float(distance / price), max(0, qty)


def candidate_checks(r, sector, quality, verdict, regime, volume, extension):
    """None means unknown. Only positive evidence earns a point."""
    return [
        ("RS>0", r["rs"] > 0 if pd.notna(r["rs"]) else None),
        (f"Vol≥{volume:g}x", r["vol_x"] >= volume if pd.notna(r["vol_x"]) else None),
        (f"≤{extension:g}% above line", r["close"] <= entry_limit(r["sma30w"], extension)),
        ("Sector strong", sector in ("LEADING", "EMERGING") if sector else None),
        ("Quality not weak", quality != "WEAK" if quality in ("OK", "STRONG", "WEAK") else None),
        ("Results not weak", verdict != "WEAK" if verdict in ("STRONG", "MIXED", "WEAK") else None),
        ("Market up", regime["stage"] == 2 if regime and regime.get("stage") else None),
    ]


def build_action_plan(g, wb, ticker_data, results, regime):
    """g = the ExcelReportGenerator (gives metadata, quality, results summary, helpers)."""
    from stage_analysis import STAGE_NAMES, load_holdings

    c = _cfg(g.config)
    sa = getattr(g, "_sa", {}) or {}
    bname = sa.get("benchmark_name", "Nifty 500")
    ext_max = sa.get("max_entry_ext_pct", 8.0)
    vol_x = sa.get("vol_confirm_x", 2.0)
    stale = g._stale_ticker_set(ticker_data)
    qr = getattr(g, "_qr", {}) or {}
    sector_tab = (getattr(g, "_sector_tables", None) or {}).get("sectors")
    sec_sig = dict(zip(sector_tab["sector"], sector_tab["signal"])) if sector_tab is not None else {}
    sector_of = lambda t: g.ticker_metadata.get(t, {}).get("department", "")

    ws = wb.create_sheet("Action Plan", 0)
    newest = max((pd.to_datetime(df["date"]).max() for df in ticker_data.values()
                  if df is not None and not df.empty), default=None)
    forming = any(r.get("forming_week") for r in results.values())
    week_end = max((r["week_end"] for r in results.values()), default=None)

    ws.cell(row=1, column=1, value=f"ACTION PLAN — prices as of {newest:%A %d-%b-%Y}" if newest is not None
            else "ACTION PLAN").font = _H1
    if forming:
        status = (f"Mid-week: the buy/sell triggers below come from the last COMPLETED week "
                  f"(ending {week_end:%d-%b}). Act on them now if you haven't already. 'Watch this "
                  f"week' (section 3) shows what may trigger at this Friday's close.")
    else:
        status = (f"The week is complete (ending {week_end:%d-%b}). These triggers are FINAL: "
                  f"act on them at the next session." if week_end is not None else "")
    ws.cell(row=2, column=1, value=status).font = _B
    if regime:
        mk = regime["stage"]
        advice = {2: "Market in an uptrend: normal buying.",
                  3: "Market topping: be selective, use smaller sizes, tighten stops.",
                  4: "Market in a downtrend: avoid new buys; protect what you hold.",
                  1: "Market basing: buy only the strongest setups, smaller sizes."}.get(mk, "")
        m = (f"Market ({bname}): {STAGE_NAMES[mk]}, {regime['price_vs_sma_pct']:+.1f}% vs its 30-week "
             f"line. {advice}")
        mfill = GOOD if mk == 2 else (BAD if mk == 4 else WARN)
    else:
        m, mfill = f"Market ({bname}): UNAVAILABLE this run, so no stock can be a BUY. Re-run later.", BAD
    mc = ws.cell(row=3, column=1, value=m)
    mc.font = _B
    for j in range(1, 13):
        ws.cell(row=3, column=j).fill = mfill
    ws.cell(row=4, column=1, value=("Not investment advice. This sheet summarises the rules in this workbook. "
                                    "Check the chart and news before any order. "
                                    "Sheet 'Guide' (last tab) explains every term.")).font = _IT
    row = 6
    holdings = load_holdings(g.config.get("holdings_file", "holdings.csv"))

    # ── ★ VERY IMPORTANT BUY (compounder + weekly trigger) ──
    vib = getattr(g, "_vib", None) or []
    vib = [x for x in vib if x["t"] not in holdings]
    stars = {x["t"] for x in vib}
    limit = position_limit(g.config)
    confirmed = getattr(holdings, "available", True)
    free = max(0, limit - len(holdings)) if confirmed else 0
    if not confirmed:
        capacity = f"Position limit {limit}  |  Verify holdings.csv before sizing new positions"
    else:
        capacity = f"Positions held {len(holdings)} / {limit}  |  Available slots {free}"
        if free == 0:
            capacity += "  |  Watch only until a holding is closed"
    g._position_label = capacity
    g._plan_holdings = holdings
    ws.cell(5, 1, capacity).font = _B
    ws.cell(5, 1).fill = GOOD if free else WARN

    cands = []
    min_adv = sa.get("min_adv_crore", 3)
    block_weak = bool((g.config.get("fundamentals") or {}).get("block_weak"))
    on_hold = []           # last week's BUY/ADD that has slipped back below the line this week
    for t, r in results.items():
        if r["action"] not in ("BUY", "ADD") or t in stale or t in holdings:
            continue
        if pd.isna(r.get("adv_cr")) or r["adv_cr"] < min_adv:
            continue                                   # too illiquid (same filter as Signals)
        q = g._quality(t)[0]
        if block_weak and q == "WEAK":
            continue
        if entry_status(r, ext_max)[0] != "valid":
            on_hold.append(t)
            continue
        m = qr.get(t)
        checks = candidate_checks(r, sec_sig.get(sector_of(t)), q, (m or {}).get("verdict"),
                                  regime, vol_x, ext_max)
        passed = sum(1 for _, ok in checks if ok)
        cands.append((passed, r["rs"] if pd.notna(r["rs"]) else -9, t, r, checks, q, m))
    # One budget across the featured and regular lists. A holding awaiting
    # sale still uses a slot. The research score never allocates real slots.
    cands.sort(key=lambda x: (x[2] not in stars, -x[0], -x[1], x[2]))
    selected = [x for x in cands if entry_levels(x[3], c, ext_max)[3] > 0]
    selected = selected[:min(free, c["max_rows"])]
    planned = g._planned_symbols = {x[2] for x in selected}
    watch_count = len(cands) - len(selected)
    cands = selected
    vib = [x for x in vib if x["t"] in planned]
    row = _section(ws, row, "★ VERY IMPORTANT BUY — consistent 15%+ compounders with this week's BUY/ADD "
                            "(details: 'Compounders' sheet)")
    if not free:
        ws.cell(row=row, column=1, value="No available position slots. Technical signals remain on the research sheets.").font = _IT
        row += 2
    elif not vib:
        ws.cell(row=row, column=1, value=(
            "None this week. That's normal: it needs a compounder (revenue & profit up ≥15% YoY in each of "
            "the last 3 quarters) AND a fresh weekly BUY/ADD in the buy zone. Names waiting for a trigger are "
            "on the 'Compounders' sheet.")).font = _IT
        row += 2
    else:
        row = _header(ws, row, ["STOCK", "Sector", "Why", "Growth tier", "Buy up to ₹", "Stop ₹", "Risk %",
                                "Qty", "Position ₹", "Times flagged", "Quality"])
        for x in vib:
            r = x["r"]
            up_to, stop, risk, qty = entry_levels(r, c, ext_max)
            _put(ws, row, 1, "★ " + x["t"], fill=_fill("C00000"), bold=True).font = Font(bold=True, color="FFFFFF")
            _put(ws, row, 2, sector_of(x["t"]), wrap=True)
            _put(ws, row, 3, x["why"], wrap=True)
            _put(ws, row, 4, x["tier"], fill=GOOD if x["tier"] == "20%+" else OKAY, bold=True)
            _put(ws, row, 5, up_to, "#,##0.00")
            _put(ws, row, 6, stop, "#,##0.00")
            _put(ws, row, 7, risk, "0.0%", fill=BAD if risk > 0.15 else None)
            _put(ws, row, 8, qty or None, "0")
            _put(ws, row, 9, qty * up_to if qty else None, "#,##0")
            _put(ws, row, 10, len((x.get("hist") or {}).get("vib", [])) or None, "0")
            q = g._quality(x["t"])[0]
            _put(ws, row, 11, q or None, fill={"WEAK": BAD, "STRONG": GOOD}.get(q))
            row += 1
        ws.cell(row=row, column=1, value=(
            "Still check the chart and news. The market banner above still applies: in a Stage 3/4 market, "
            "use smaller sizes.")).font = _IT
        row += 2

    # ── 0. Catch-up after missed runs ──
    prev = previous_report_date(before=newest.to_pydatetime() if newest is not None else None)
    gap = (newest - pd.Timestamp(prev)).days if (prev is not None and newest is not None) else None
    if gap is not None and gap >= c["catchup_min_days"]:
        row = _section(ws, row, f"0. CATCH-UP — no report since {prev:%a %d-%b-%Y} ({gap} days). "
                                f"Triggers that fired in between:")
        ws.cell(row=row, column=1, value=(
            "Nothing is lost: today's report is calculated from the full price history. This list shows "
            "triggers you may not have seen, and whether each one still applies today.")).font = _IT
        row += 1
        missed = []
        for t, r in results.items():
            wk, sig = r.get("last_signal_week"), r.get("last_signal")
            if wk is None or not sig or t in stale:
                continue
            if pd.Timestamp(wk) <= pd.Timestamp(prev) - pd.Timedelta(days=6):
                continue                      # fired before your last report: already seen
            held = t in holdings
            if sig in ("SELL", "TIGHTEN", "WARN") and not held:
                continue                      # exits only matter for what you own
            if sig in ("BUY-EXT", "BUY?", "ADD?"):
                continue
            if pd.Timestamp(wk) == pd.Timestamp(r["week_end"]):
                continue                      # this week's trigger: already in sections 1-2 below
            today = r["action"]
            if held:
                today, _ = position_action(r, holdings.get(t), c["missed_sell_weeks"])
            if sig in ("BUY", "ADD"):
                state, now = entry_status(r, ext_max)
                fill = {"valid": GOOD, "hold": WARN, "missed": WARN, "invalid": GREY}[state]
                if held:
                    now = "You hold it. " + now
                elif state == "valid":
                    now = "Watch only. " + now
                    fill = WARN
            else:
                now = f"You hold it: today's action {today}"
                fill = BAD if today == "SELL" else WARN
            order = 0 if (held and sig in ("SELL", "TIGHTEN", "WARN")) else (1 if fill is GOOD else 2)
            missed.append((order, pd.Timestamp(wk), t, sig, r, now, fill, today))
        if not missed:
            ws.cell(row=row, column=1, value="No new triggers in the gap.").font = _IT
            row += 2
        else:
            row = _header(ws, row, ["STOCK", "Trigger", "Week", "Status today", "Close", "Today's action",
                                    f"RS {bname} %"])
            for _, wk, t, sig, r, now, fill, today in sorted(missed, key=lambda x: (x[0], -x[1].value))[: 2 * c["max_rows"]]:
                _put(ws, row, 1, t, bold=True)
                _put(ws, row, 2, sig, fill=BAD if sig == "SELL" else (GOOD if sig in ("BUY", "ADD") else WARN), bold=True)
                _put(ws, row, 3, f"{wk:%d-%b}")
                _put(ws, row, 4, now, fill=fill, wrap=True)
                _put(ws, row, 5, r["close"], "#,##0.00")
                _put(ws, row, 6, today)
                _put(ws, row, 7, r["rs"], "+0.0%;-0.0%")
                row += 1
            ws.cell(row=row, column=1, value=(
                "Only each stock's most recent trigger is listed. Exits are shown only for your holdings. "
                "For the full picture of a stock, see its row on the Signals sheet.")).font = _IT
            row += 2

    # ── 1. Holdings ──
    row = _section(ws, row, "1. YOUR HOLDINGS — what to do with each position")
    if not holdings:
        ws.cell(row=row, column=1, value="No current holdings." if confirmed else
                "Holdings unavailable. Check holdings.csv before considering new entries.").font = _IT
        row += 2
    else:
        row = _header(ws, row, ["STOCK", "Do this", "Exit if a WEEK closes below ₹", "Close", "Room to exit %",
                                "P&L %", "Qty", "Why (from Signals)", "Latest result", "Quality"])
        items = []
        for t, h in holdings.items():
            r = results.get(t)
            if not r:
                items.append((9, t, None, h))
                continue
            act, hit = position_action(r, h, c["missed_sell_weeks"], stale=t in stale)
            items.append((_ORDER.index(act) if act in _ORDER else 8, t, (act, hit, r), h))
        for _, t, data, h in sorted(items, key=lambda x: (x[0], x[1])):
            _put(ws, row, 1, t, bold=True)
            if data is None:
                _put(ws, row, 2, "No price data: check the symbol in tickers.txt", fill=WARN, wrap=True)
                row += 1
                continue
            act, hit, r = data
            stop = r["trail_stop"]
            bp = pd.to_numeric(h.get("buy_price"), errors="coerce")
            qty = pd.to_numeric(h.get("qty"), errors="coerce")
            fill = BAD if act == "SELL" else (WARN if act in ("TIGHTEN", "WARN", "STALE", "CHECK-DATE")
                                              else (GOOD if act == "ADD" else OKAY))
            _put(ws, row, 2, f"{act} — {_DO.get(act, '')}", fill=fill, bold=True, wrap=True)
            _put(ws, row, 3, stop, "#,##0.00")
            _put(ws, row, 4, r["close"], "#,##0.00")
            _put(ws, row, 5, (r["close"] / stop - 1) if stop else None, "+0.0%;-0.0%",
                 fill=BAD if hit else (WARN if stop and r["close"] / stop - 1 < 0.03 else None))
            _put(ws, row, 6, (r["close"] / bp - 1) if pd.notna(bp) and bp > 0 else None, "+0.0%;-0.0%")
            _put(ws, row, 7, int(qty) if pd.notna(qty) else None, "0")
            why = r["reason"] + (" | last week closed below the stop" if hit else "")
            if act == "STALE":
                why = f"Last price {r['as_of']:%d-%b-%Y} — re-run, or check the stock on NSE/Kite"
            if not hit and r["close"] < stop:
                why += f" | ⚠ today's price is below the stop: SELL if Friday closes below ₹{stop:,.2f}"
            if act == "SELL" and r["action"] != "SELL" and not hit and r.get("last_signal") == "SELL":
                why = f"SELL fired week of {pd.Timestamp(r['last_signal_week']):%d-%b} (missed?). " + why
            _put(ws, row, 8, why, wrap=True)
            m = qr.get(t)
            rc = _put(ws, row, 9, g._qr_line(m) if m else None, wrap=True)
            if m and m["verdict"] == "WEAK":
                rc.fill = BAD
            q = g._quality(t)[0]
            _put(ws, row, 10, q or None, fill={"WEAK": BAD, "STRONG": GOOD}.get(q))
            row += 1
        row += 1

    # ── 2. New buy candidates ──
    row = _section(ws, row, f"2. NEW BUY CANDIDATES — this week's BUY/ADD triggers, best first "
                            f"(Qty at buy limit, target ₹{c['risk_per_trade_inr']:,} loss if the stop is hit)")
    if watch_count:
        ws.cell(row=row, column=1, value=(
            f"{watch_count} additional candidate(s) for research only. Check Signal Research or Signals.")).font = _IT
        row += 1
    if not cands:
        ws.cell(row=row, column=1, value="No new entries to size. Review the capacity banner and watch list.").font = _IT
        row += 2
    else:
        row = _header(ws, row, ["STOCK", "Sector", "Action", "Checks (of 7)", "Failed or unknown",
                                "Buy up to ₹", "Stop ₹", "Risk %", "Qty", "Position ₹", "Latest result",
                                "Quality", f"RS {bname} %"])
        for n_ok, _, t, r, checks, q, m in cands[:c["max_rows"]]:
            up_to, stop, risk, qty = entry_levels(r, c, ext_max)
            _put(ws, row, 1, t, bold=True)
            _put(ws, row, 2, sector_of(t) + (f" ({sec_sig[sector_of(t)]})" if sector_of(t) in sec_sig else ""),
                 wrap=True)
            is_vib = any(x["t"] == t for x in (getattr(g, "_vib", None) or []))
            _put(ws, row, 3, ("★ " if is_vib else "") + r["action"], fill=GOOD, bold=True)
            _put(ws, row, 4, n_ok, "0", fill=GOOD if n_ok >= 6 else (WARN if n_ok >= 4 else BAD), bold=True)
            failed = ", ".join(name + (" (unknown)" if ok is None else "")
                               for name, ok in checks if not ok) or "none"
            _put(ws, row, 5, failed, wrap=True)
            _put(ws, row, 6, up_to, "#,##0.00")
            _put(ws, row, 7, stop, "#,##0.00")
            _put(ws, row, 8, risk, "0.0%", fill=BAD if risk > 0.15 else None)
            _put(ws, row, 9, qty or None, "0")
            _put(ws, row, 10, qty * up_to if qty else None, "#,##0")
            _put(ws, row, 11, g._qr_line(m) if m else None, wrap=True)
            _put(ws, row, 12, q or None, fill={"WEAK": BAD, "STRONG": GOOD}.get(q))
            _put(ws, row, 13, r["rs"], "+0.0%;-0.0%")
            row += 1
        ws.cell(row=row, column=1, value=(
            "Unknown checks earn no points. 'Buy up to' = 30-week line + "
            f"{ext_max:g}%: don't chase above it. Place the stop as soon as you buy. "
            f"Qty and risk assume the buy limit. Gaps and costs can exceed ₹{c['risk_per_trade_inr']:,}. Position cap "
            f"₹{c['max_position_inr']:,} per position; stops are at least {c['min_stop_pct']:g}% below the price. "
            "Change these in config.json → action_plan.")).font = _IT
        row += 2

    # ── 3. Watch this week ──
    row = _section(ws, row, "3. WATCH THIS WEEK — could trigger at Friday's close")
    watch = []
    for t in on_hold:
        r = results[t]
        watch.append((0, -(r["rs"] if pd.notna(r["rs"]) else 0), t, r,
                      f"Weekly {r['action']}: " + entry_status(r, ext_max)[1]))
    for t, r in results.items():
        if t in stale or t in holdings or r["action"] in ("BUY", "ADD"):
            continue
        if not (pd.notna(r["rs"]) and r["rs"] > 0):
            continue
        if pd.isna(r.get("adv_cr")) or r["adv_cr"] < min_adv:
            continue
        lvl = r.get("sma30w_forming", r["sma30w"])
        if r.get("entry_block"):
            continue
        if r.get("provisional") in ("BUY", "ADD"):
            watch.append((1, -r["rs"], t, r, f"Provisional {r['provisional']}: confirmed only if Friday "
                                              f"closes above ₹{lvl:,.2f}"))
        elif r["action"] == "WATCH" and sec_sig.get(sector_of(t)) in ("LEADING", "EMERGING"):
            watch.append((2, -r["rs"], t, r, f"Basing in a strong sector; needs a weekly close above "
                                              f"₹{lvl:,.2f} with the line turning up"))
    watch.sort()
    if not watch:
        ws.cell(row=row, column=1, value="Nothing close to triggering.").font = _IT
        row += 2
    else:
        row = _header(ws, row, ["STOCK", "Sector", "What to watch for", "Close", "30-week line ₹",
                                f"RS {bname} %", "Quality"])
        for _, _, t, r, what in watch[:c["max_rows"]]:
            _put(ws, row, 1, t, bold=True)
            _put(ws, row, 2, sector_of(t), wrap=True)
            _put(ws, row, 3, what, wrap=True)
            _put(ws, row, 4, r["close"], "#,##0.00")
            _put(ws, row, 5, r["sma30w"] if t in on_hold else r.get("sma30w_forming", r["sma30w"]), "#,##0.00")
            _put(ws, row, 6, r["rs"], "+0.0%;-0.0%")
            q = g._quality(t)[0]
            _put(ws, row, 7, q or None, fill={"WEAK": BAD, "STRONG": GOOD}.get(q))
            row += 1
        row += 1

    # ── 4. Sectors ──
    row = _section(ws, row, "4. SECTORS TO FOCUS — money flowing in (details: 'Sector Trends' sheet)")
    if sector_tab is None or sector_tab.empty:
        ws.cell(row=row, column=1, value="Sector data unavailable this run.").font = _IT
        row += 2
    else:
        top = sector_tab[(sector_tab["ranked"]) & (sector_tab["signal"].isin(["LEADING", "EMERGING"]))].head(8)
        if top.empty:
            ws.cell(row=row, column=1, value="No sector is LEADING or EMERGING right now. Be patient.").font = _IT
            row += 2
        else:
            row = _header(ws, row, ["Sector", "Signal", "Stocks near 52W high", "Change vs 20 days ago (pts)",
                                    "Most accumulated stocks (quality-buying days / 20)"])
            for _, s in top.iterrows():
                _put(ws, row, 1, s["sector"], bold=True, wrap=True)
                _put(ws, row, 2, s["signal"], fill=GOOD if s["signal"] == "LEADING" else OKAY, bold=True)
                _put(ws, row, 3, s["near_now"] / 100, "0%")
                _put(ws, row, 4, s["d_near_20"], "+0;-0;0")
                _put(ws, row, 5, s.get("top_accum") or "", wrap=True)
                row += 1
            row += 1

    # ── 5. Fresh results ──
    row = _section(ws, row, "5. FRESH STRONG RESULTS — last 7 days, beating the market (details: 'Results' sheet)")
    fresh = [(t, m) for t, m in qr.items() if m["days_since"] <= 7 and m["verdict"] == "STRONG"
             and t in results and pd.notna(results[t]["rs"]) and results[t]["rs"] > 0 and t not in stale]
    fresh.sort(key=lambda x: -(x[1]["pat_yoy"] or 0))
    if not fresh:
        ws.cell(row=row, column=1, value="None in the last 7 days (normal outside results season).").font = _IT
        row += 2
    else:
        row = _header(ws, row, ["STOCK", "Result", "Signals action", "Stage"])
        for t, m in fresh[:c["max_rows"]]:
            r = results[t]
            _put(ws, row, 1, t, bold=True)
            _put(ws, row, 2, g._qr_line(m), wrap=True)
            _put(ws, row, 3, r["action"])
            _put(ws, row, 4, STAGE_NAMES.get(r["stage"], ""))
            row += 1
        row += 1

    ws.cell(row=row, column=1, value=("Rules in one line: buy only Stage-2 breakouts that beat the Nifty 500, "
                                      "set the stop on entry, sell when a WEEK closes below the 30-week "
                                      "line, and don't fight a falling market.")).font = _B
    for j, w in enumerate([14, 40, 16, 12, 22, 12, 11, 12, 12, 12, 44, 10, 10], 1):
        ws.column_dimensions[get_column_letter(j)].width = w
    ws.freeze_panes = "A6"
    ws.sheet_properties.tabColor = "1F4E79"


# ─────────────────────────────── Guide ───────────────────────────────

GUIDE = [
    ("WHEN TO RUN IT AND WHEN TO ACT", None),
    ("Run it", "Every weekday evening after ~7 pm IST (NSE publishes the day's data around then). "
               "Run earlier and you get yesterday's data. Missed days are filled in automatically "
               "on the next run."),
    ("Act on it", "Once a week, on the Friday-evening or weekend report. Buy/sell triggers are judged "
                  "on the WEEKLY close, so they are final only after Friday's close (Thursday's if "
                  "Friday is a holiday)."),
    ("Mid-week reports", "Show last week's triggers (still valid if not yet acted on) and a preview "
                         "('If wk closed today' / Action Plan section 3) that can change by Friday."),
    ("Exit prices", "'Exit if a WEEK closes below ₹X'. A dip below it during the week is not a sell."),
    ("Daily-fresh parts", "Sector Trends, 52-week highs, accumulation and new quarterly results update every "
                          "day and can be read daily."),
    ("Is it current?", "Action Plan row 1 shows the price date; grey 'As Of' cells on the Report mark "
                       "stale stocks. Signals row 3 shows the date of the fundamentals export."),
    ("★ VERY IMPORTANT BUY", "A COMPOUNDER (revenue AND profit up ≥15% vs the same quarter last year, in each of the "
                             "last 3 quarters) that ALSO gets this week's BUY/ADD, beats the Nifty 500 and is inside "
                             "the buy zone. Shown at the top of the Action Plan; all compounders are on the "
                             "'Compounders' sheet with how often each has been flagged."),
    ("Missed some days?", "Nothing is lost: the next run downloads every missed day and recalculates from "
                          "full history. If the previous report is 4+ days old, the Action Plan starts with a "
                          "'0. CATCH-UP' section listing every trigger that fired in the gap and whether it "
                          "still applies (still valid / missed the entry / no longer valid). A SELL on a "
                          "holding stays SELL for up to 8 weeks while the stock is in Stage 3/4. After a long "
                          "gap in results season also run 'run results'; after 2+ months run 'run monthly'."),
    ("HOW TO USE THIS WORKBOOK", None),
    ("Weekday evening", "Open 'Action Plan'. Check section 1 for your holdings and glance at 'Sector Trends'. "
                        "Mid-week signals are previews; the weekly close decides."),
    ("Weekend", "Act on 'Action Plan' sections 1–2: SELL/TIGHTEN first, then BUY/ADD with 6–7 checks. "
                "Update holdings.csv after trading."),
    ("Monthly", "Run: python main.py --mode monthly (rebuilds price history)."),
    ("After results season", "Download a Kite Screener export into fundamentals_drop/ "
                             "(see the Quality section below)."),
    ("THE FOUR STAGES (30-week line = average of the last 30 weekly closes)", None),
    ("Stage 1: Base", "Line flat after a fall. Wait; don't buy."),
    ("Stage 2: Advance", "Price above a rising line. The ONLY stage to buy. Hold while it lasts."),
    ("Stage 2 (Pullback)", "Dip below a still-rising line. Hold; a recovery above it = ADD."),
    ("Stage 3: Top", "Line flat after a rise. No new buys; tighten stops."),
    ("Stage 4: Decline", "Price below a falling line. Avoid; sell if held."),
    ("RELATIVE STRENGTH (RS)", None),
    ("RS vs Nifty 500", "(stock growth over 30 weeks ÷ Nifty 500 growth) − 1. Green (>0) = beating the market. "
                        "Rule: only stocks with RS > 0 can be BUY/ADD."),
    ("ACTION WORDS (Signals sheet)", None),
    ("BUY", "Entered Stage 2 this week, RS > 0, not more than 8% above the line. Consider buying."),
    ("ADD", "Recovered above a rising line after a pullback, RS > 0. A second-chance entry."),
    ("BUY-EXT", "Breakout but already stretched above the line. Wait for a pullback."),
    ("NO-BUY", "Breakout, but it lags the Nifty 500. Skip."),
    ("WATCH / BASE", "Basing. WATCH = close to a breakout with improving RS."),
    ("HOLD / HOLD-WATCH / HOLD-WEAK", "Uptrend. WATCH = dipping; WEAK = lagging the market (don't add)."),
    ("WARN", "Closed a week below a still-rising line. First warning."),
    ("TIGHTEN", "Uptrend turning into a top. Move the stop up to the 30-week line."),
    ("EXIT-ZONE / AVOID", "Top / downtrend. No buys."),
    ("SELL", "Weekly close below the line after an uptrend, or entered a downtrend. Exit."),
    ("STALE", "Price data is old (suspended, renamed, delisted). Ignore."),
    ("THE SHEETS", None),
    ("Action Plan", "What to do now (this summary)."),
    ("Available slots", "The cap counts all distinct open stocks, including pending exits. Featured entries "
                        "also appear in section 2 and count once. Extra candidates stay on Signal Research."),
    ("Signal Research", "Ranks eligible BUY and ADD separately by growth acceleration, delivery demand and "
                        "sector leadership. Unknown earns no point. Use Known to check coverage. Research only."),
    ("Compounders", "Companies growing revenue and profit ≥15% YoY in each of the last 3 quarters; ★ VERY IMPORTANT "
                    "BUY when one also triggers a weekly BUY/ADD. 'WAIT FOR TRIGGER' = compounder in an uptrend."),
    ("Signals", "Every stock's weekly stage, RS and action. 'If wk closed today' is a mid-week preview."),
    ("Holdings", "Your positions from holdings.csv, with the trailing stop (30-week line − 2%)."),
    ("Sector Trends", "Sectors by % of stocks near 52-week highs: LEADING / EMERGING / LAGGING / FADING, with a "
                      "20-day heat-map and each sector's most-accumulated stocks."),
    ("Sector 52W Highs", "Stocks making new 1-year highs (last 5 days), plus the top 30 accumulated stocks to "
                         "study. Grey rows lag the market."),
    ("Results", "Latest quarterly result per company vs last year (YoY) and last quarter (QoQ). "
                "STRONG = revenue ≥10% and profit ≥20% YoY; WEAK = loss or profit down ≥20%."),
    ("Shortlist / Turnaround", "Ranked research lists using the same completed weekly stage as Signals when enabled."),
    ("Report", "Every indicator for every stock, plus 60 days of delivery colours."),
    ("Daily Bands / Sector Analysis", "Market-wide and sector delivery-colour counts (older views)."),
    ("PEAD", "Stocks still drifting after a strong reaction to results."),
    ("QUALITY LABEL (from the Kite Screener export)", None),
    ("STRONG / OK / WEAK", "Checks: profit growth ≥20%, revenue growth ≥10%, ROE ≥15%, debt/equity ≤1, "
                           "free cash flow > 0. WEAK = 2+ red flags (falling profit or revenue, ROE <8%, "
                           "high debt)."),
    ("Refresh it", "Kite web → Screener → All stocks → show P/E, ROE, Debt to Equity, Revenue/Profit Growth "
                   "YoY, Free Cash Flow, Dividend Yield, Market Cap, Sector → download → fundamentals_drop/."),
    ("COLOURS", None),
    ("Delivery colours", "Purple ≥80%, dark green 60–80%, light green 50–60%, blue 40–50% on high-volume days; "
                         "cream = busy but <40%; white = normal volume. Clusters of purple/green = accumulation."),
    ("Signal colours", "Bright green = buy-type · light green = positive · yellow = caution · orange = tighten · "
                       "red/pink = sell or negative · grey = stale, F&O marker or not playable · gold = near 52W high."),
    ("IMPORTANT", None),
    ("Not advice", "Rules-based summary of public data. The buy signals are not yet proven over a long history; "
                   "paper-trade first, size positions so a stop-out is affordable, check charts and news."),
    ("More detail", "README.md (every column) and HANDOVER.md (maintenance and troubleshooting) in the program folder."),
]


def build_guide(g, wb):
    ws = wb.create_sheet("Guide")
    ws.cell(row=1, column=1, value="GUIDE — how to read and act on this workbook").font = _H1
    row = 3
    for key, text in GUIDE:
        if text is None:
            row += 1
            c = ws.cell(row=row, column=1, value=key)
            c.font = _H2
            ws.cell(row=row, column=2).fill = SECTION
            c.fill = SECTION
        else:
            k = ws.cell(row=row, column=1, value=key)
            k.font = _B; k.alignment = _WRAP
            t = ws.cell(row=row, column=2, value=text)
            t.alignment = _WRAP
        row += 1
    ws.column_dimensions["A"].width = 34
    ws.column_dimensions["B"].width = 120
    ws.sheet_properties.tabColor = "7F7F7F"
