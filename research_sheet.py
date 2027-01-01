"""Research view of the current, eligible Action Plan entries."""
from datetime import datetime, timezone, timedelta
from pathlib import Path
import json
import math

import pandas as pd
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

import action_plan
import quarterly_results as qr
import signal_research as research
import stage_analysis as sa

COLUMNS = [
    ("symbol", "Stock", 17), ("signal", "Trigger", 11), ("rank", "Rank", 8),
    ("points", "Passed", 10), ("known", "Known", 10),
    ("acceleration", "Growth", 13), ("accumulation", "Delivery", 13),
    ("leadership", "Sector lead", 15), ("rs_pct", "RS %", 11), ("plan", "Action Plan", 17), ("latest", "Latest ₹", 14),
    ("limit", "Ceiling ₹", 14), ("current_sector", "Current sector", 26), ("weight", "Sector wt %", 15),
    ("exposure", "Sector review", 20),
    ("signal_date", "Decision", 15), ("sector", "Peer sector", 27),
    ("peer_excess_pp", "Peer excess pp", 18), ("breadth_pct", "Breadth %", 15),
    ("peers", "Peers", 10), ("delivery_x", "Delivered ×", 15),
    ("volume_5d_x", "Volume ×", 14), ("up_delivery_pct", "Up delivery %", 16),
    ("price_5d_pct", "5D return %", 14), ("rev_yoy", "Revenue YoY %", 17),
    ("pat_yoy", "PAT YoY %", 14), ("rev_delta_pp", "Revenue Δ pp", 16),
    ("pat_delta_pp", "PAT Δ pp", 13), ("quarter", "Quarter end", 15),
    ("basis", "Basis", 17), ("filed", "Released (IST)", 23), ("filing_note", "Filing coverage", 42),
]


def sector_weights(holdings, results, metadata, stale):
    """Market value of invested holdings by current report sector."""
    totals = {}
    for sym, holding in holdings.items():
        sector = metadata.get(sym, {}).get("department", "")
        if sym in stale or not sector or sector.upper() in ("N/A", "UNKNOWN", "UNCLASSIFIED", "-"):
            return None
        try:
            qty = float(holding.get("qty"))
            close = float(results[sym]["close"])
        except (KeyError, TypeError, ValueError):
            return None
        if min(qty, close) <= 0 or not math.isfinite(qty * close):
            return None
        totals[sector] = totals.get(sector, 0) + qty * close
    total = sum(totals.values())
    return {sector: 100 * value / total for sector, value in totals.items()}


def exposure_label(weight):
    if weight is None:
        return "Unknown"
    return "At/over 50%" if weight >= 50 else "Review ≥40%" if weight >= 40 else "Below 40%"


def current_rows(g, stocks, results, bench, cache_dir):
    if bench is None or bench.empty:
        return pd.DataFrame(), "Benchmark unavailable"
    stale = g._stale_ticker_set(stocks)
    holdings = getattr(g, "_plan_holdings", None)
    if holdings is None:
        holdings = sa.load_holdings(g.config.get("holdings_file", "holdings.csv"))
    weights = (sector_weights(holdings, results, g.ticker_metadata, stale)
               if getattr(holdings, "available", True) else None)
    records = []
    for sym, r in results.items():
        if sym in holdings or sym in stale or r["action"] not in ("BUY", "ADD"):
            continue
        ext = g._sa["max_entry_ext_pct"]
        if action_plan.entry_status(r, ext)[0] != "valid":
            continue
        sector = g.ticker_metadata.get(sym, {}).get("department", "")
        weight = None
        if weights is not None and sector and sector.upper() not in ("N/A", "UNKNOWN", "UNCLASSIFIED", "-"):
            weight = weights.get(sector, 0)
        records.append(dict(symbol=sym, latest=r["close"], current_sector=sector, weight=weight, exposure=exposure_label(weight), signal=r["action"], signal_date=r["week_close_date"],
                            rs_pct=100*r["rs"], sma=r["sma30w"], signal_close=r["week_close"],
                            limit=sa.entry_limit(r["sma30w"], ext)))
    if not records:
        return pd.DataFrame(), "No eligible new BUY or ADD at the latest close"
    candidates = pd.DataFrame(records)
    last = candidates.signal_date.max()
    market = bench.set_index(pd.to_datetime(bench.date).dt.normalize()).close.sort_index()
    market = market.loc[:last].tail(64)
    if not market.index.is_unique or last not in market.index:
        return pd.DataFrame(), "Check benchmark history"
    panels = {key: {} for key in ("close", "traded_quantity", "delivery_quantity")}
    for sym, frame in stocks.items():
        if frame is None or frame.empty:
            continue
        recent = frame.loc[pd.to_datetime(frame.date) <= last].tail(64)
        if "corp_action_unresolved" in recent and recent.corp_action_unresolved.eq("Yes").any():
            continue
        for key in panels:
            if key in recent:
                panels[key][sym] = pd.Series(pd.to_numeric(recent[key], errors="coerce").to_numpy(),
                                             index=pd.to_datetime(recent.date).dt.normalize())
    arrays = [pd.DataFrame(series, index=market.index, columns=list(stocks), dtype=float)
              for series in panels.values()]
    # Dated local classifications take precedence. Current labels are never
    # fed to a historical replay. Ignore a Kite export later than this close.
    source = "Current report sectors"
    if (cache_dir / "sector_history.csv").exists():
        sectors = research.read_sectors(cache_dir / "sector_history.csv")
        source = "Dated sector file"
    else:
        meta = g._fund_meta or {}
        has_kite = g.config.get("sector_source", "kite") == "kite" and g._fund
        if has_kite and (not meta.get("as_of") or pd.Timestamp(meta["as_of"]).normalize() > last
                         or meta.get("stale")):
            sectors = None
            source = "Kite export unavailable for this week"
        else:
            sectors = pd.DataFrame([dict(symbol=s, sector=m.get("department", ""), known_from=last)
                                    for s, m in g.ticker_metadata.items()],
                                   columns=["symbol", "sector", "known_from"])
    filings = qr.load_cache(str(cache_dir / "quarterly_results.json"))
    if not g.config.get("quarterly_results", {}).get("enabled", True):
        filings = None
    rows = research.evaluate(candidates, *arrays, market, filings, sectors, g.config)
    return rows.sort_values(["signal", "rank"], ascending=[False, True]), source


def build(g, wb, stocks, results, bench):
    cache_dir = Path(qr.CACHE_PATH).parent
    rows, note = current_rows(g, stocks, results, bench, cache_dir)
    planned = getattr(g, "_planned_symbols", set())
    if not rows.empty:
        rows = rows.copy()
        rows["plan"] = ["Listed" if sym in planned else "Research only" for sym in rows.symbol]
    ws = wb.create_sheet("Signal Research", 1)
    ws.sheet_view.showGridLines = False
    labels = ["WEEKLY RESEARCH   /   " + getattr(g, "_position_label", "Check Action Plan"),
              "BUY and ADD ranked separately. Pass = 1. Unknown = 0. Ties use RS then symbol. Research only.",
              note + "  •  Growth uses earlier filings. Delivery is a proxy for demand."]
    for n, title in enumerate(labels, 1):
        ws.merge_cells(start_row=n, start_column=1, end_row=n, end_column=12)
        cell = ws.cell(n, 1, title)
        cell.font = Font(name="Calibri", size=13 if n == 1 else 11, color="FFFFFF", bold=n == 1)
        cell.fill = PatternFill("solid", fgColor="143447" if n == 1 else "21586A")
        ws.row_dimensions[n].height = 23 if n == 1 else 19
    for i, (_, name, width) in enumerate(COLUMNS, 1):
        ws.column_dimensions[get_column_letter(i)].width = width
        h = ws.cell(4, i, name)
        h.fill = PatternFill("solid", fgColor="14766E")
        h.font = Font(color="FFFFFF", bold=True)
        h.alignment = Alignment(vertical="center")
    ws.row_dimensions[4].height = 24
    for n, row in enumerate(rows.to_dict("records"), 5):
        for i, (key, _, _) in enumerate(COLUMNS, 1):
            v = row.get(key)
            color = "EDF4F6" if n % 2 == 0 else "FFFFFF"
            if key == "exposure":
                color = {"At/over 50%": "FFD2CD", "Review ≥40%": "FBE7D7"}.get(v, color)
            elif key in research.FACTORS:
                v = "Unknown" if pd.isna(v) else "Pass" if v else "Fail"
                color = {"Unknown": "E6EBEF", "Pass": "CDEDE0", "Fail": "FBE7D7"}[v]
            elif pd.isna(v):
                v = None
            elif key == "signal_date":
                v = str(v.date())
            cell = ws.cell(n, i, v)
            if isinstance(v, str):
                cell.data_type = "s"
            if isinstance(v, float):
                cell.number_format = "#,##0.00"
            cell.fill = PatternFill("solid", fgColor=color)
    ws.freeze_panes = "D5"
    ws.auto_filter.ref = f"A4:{get_column_letter(len(COLUMNS))}{max(4, ws.max_row)}"
    return rows, note


def snapshot(rows, source, config, directory=None):
    """Append one immutable observation after a successful workbook save."""
    now = datetime.now(timezone(timedelta(hours=5, minutes=30)))
    folder = Path(directory or Path(qr.CACHE_PATH).parent / "research_snapshots")
    folder.mkdir(parents=True, exist_ok=True)
    doc = dict(simulation_slots=action_plan.position_limit(config), captured_at=now.isoformat(), source=source, settings=research.settings(config),
               pat_threshold_pp=qr._cfg(config)["accel_pp"],
               candidates=json.loads(rows.to_json(orient="records", date_format="iso")))
    name = now.strftime("%Y%m%d_%H%M%S_%f") + ".json"
    with (folder / name).open("x", encoding="utf-8") as handle:
        json.dump(doc, handle, ensure_ascii=False, allow_nan=False, indent=2)
