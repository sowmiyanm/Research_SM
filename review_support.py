"""Advisory comparisons and source coverage; no portfolio allocation or trade orders."""
import pandas as pd
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

import action_plan
import stage_analysis


def date_text(value):
    return str(pd.Timestamp(value).date()) if pd.notna(value) else "Unknown"


def latest(frame):
    return date_text(pd.to_datetime(frame["date"]).max()) if frame is not None and not frame.empty else "Unknown"


def table(ws, header, labels, rows, widths):
    for i, label in enumerate(labels, 1):
        cell = ws.cell(header, i, label)
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="1F4E79")
        cell.alignment = Alignment(wrap_text=True)
    for n, row in enumerate(rows, header + 1):
        for i, val in enumerate(row, 1):
            ws.cell(n, i, val).alignment = Alignment(wrap_text=True, vertical="top")
        ws.row_dimensions[n].height = 42
    for i, width in enumerate(widths, 1):
        ws.column_dimensions[get_column_letter(i)].width = width
    ws.freeze_panes = f"B{header+1}"
    ws.auto_filter.ref = f"A{header}:{get_column_letter(len(labels))}{max(header, ws.max_row)}"


def comparisons(g, results, stale):
    holdings = getattr(g, "_plan_holdings", None)
    if holdings is None or not getattr(holdings, "available", True):
        return [], "Holdings unavailable. Review holdings.csv; no replacement comparison can be made."
    candidates = getattr(g, "_discovery_candidates", [])
    rows = []
    for symbol, h in sorted(holdings.items()):
        r = results.get(symbol)
        if not r or symbol in stale or pd.isna(r.get("rs")) or pd.isna(r.get("week_close_date")):
            continue
        action, _ = action_plan.position_action(r, h, action_plan._cfg(g.config)["missed_sell_weeks"])
        if action not in ("SELL", "TIGHTEN", "WARN", "HOLD-WEAK", "HOLD-WATCH"):
            continue
        matches = [x for x in candidates if x[2] != symbol and x[2] not in holdings
                   and x[3].get("week_close_date") == r.get("week_close_date")
                   and pd.notna(x[3].get("rs")) and x[3]["rs"] > r["rs"]]
        # At most three comparison leads per flagged holding; all discoveries remain visible.
        for _, _, t, candidate, checks, quality, m in matches[:3]:
            hm = (getattr(g, "_qr", {}) or {}).get(symbol, {})
            rows.append((symbol, action, round(r["rs"]*100, 2), g._quality(symbol)[0] or "Unknown",
                         hm.get("verdict", "Unknown"), t, candidate["action"], round(candidate["rs"]*100, 2),
                         quality or "Unknown", (m or {}).get("verdict", "Unknown"),
                         round((candidate["rs"]-r["rs"])*100, 2), date_text(r.get("week_close_date")),
                         "Higher RS on same completed week; compare valuation, business risks and tax/costs independently."))
    return rows, ("Up to three eligible comparison leads per flagged holding, in Action Plan order."
                  if rows else "No comparable flagged holding and stronger-RS candidate this run.")


def build(g, wb, stocks, results, benchmark):
    stale = g._stale_ticker_set(stocks)
    rows, note = comparisons(g, results, stale)
    ws = wb.create_sheet("Replacement Review", wb.sheetnames.index("Holdings")+1 if "Holdings" in wb.sheetnames else 2)
    ws.cell(1, 1, "REPLACEMENT REVIEW — study both companies; never an automatic swap")
    ws.cell(2, 1, note)
    table(ws, 3, ["Review holding", "Holding action", "Holding RS %", "Holding quality", "Holding result",
                  "Study candidate", "Candidate action", "Candidate RS %", "Candidate quality", "Candidate result",
                  "Relative strength gap pp", "Decision date", "Why compare"], rows,
          [17, 18, 14, 15, 15, 17, 18, 14, 15, 15, 18, 15, 65])
    ws = wb.create_sheet("Data Status", wb.sheetnames.index("Guide") if "Guide" in wb.sheetnames else len(wb.sheetnames))
    ws.cell(1, 1, "DATA STATUS — report creation does not establish source freshness")
    stock_dates = [latest(f) for f in stocks.values() if f is not None and not f.empty]
    known = [x for x in stock_dates if x != "Unknown"]
    fund = getattr(g, "_fund_meta", {}) or {}
    holdings = getattr(g, "_plan_holdings", None)
    filings = getattr(g, "_qr", {}) or {}
    filing_dates = [date_text(v.get("result_dt")) for v in filings.values() if pd.notna(v.get("result_dt"))]
    bench = latest(benchmark)
    newest = max(known, default="Unknown")
    table(ws, 2, ["Source", "Observed date / coverage", "Interpretation"], [
        ("Latest stock close", newest, "Compare with the latest expected NSE session; report may be older."),
        ("Oldest available stock close", min(known, default="Unknown"), "Individual stocks can lag. See Signals / Holdings As Of and Report As Of."),
        ("Stock coverage", f"{len(known)}/{len(stocks)} with prices; {len(stale)} flagged stale", "Stale is relative to newest stock series; all prices could still be old."),
        ("Completed weekly decisions", f"{len(results)} stocks", "See Decision date; provisional previews are not confirmed."),
        ("Benchmark close", bench, "Missing or lagging benchmark blocks new entry triggers." if bench == "Unknown" or bench < newest else "Compare with expected trading session; relative freshness only."),
        ("Kite fundamentals export", date_text(fund.get("as_of")), "Stale export: refresh." if fund.get("stale") else "Verify export date; missing data is not positive evidence."),
        ("Quarterly filings", f"{len(filings)} stocks; latest release {max(filing_dates, default='Unknown')}", "Check each quarter, release date and basis; coverage varies."),
        ("Holdings file", f"{len(holdings)} recorded symbols" if holdings is not None and getattr(holdings, "available", True) else "Unavailable", "Manual input, not a live account; discovery is unrestricted."),
    ], [32, 40, 90])
