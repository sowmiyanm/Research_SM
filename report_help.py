"""Plain-language definitions shared by the workbook and local viewer."""
import re
from openpyxl.comments import Comment
from openpyxl.styles import Alignment

TABS = {
    "Intelligence": "Read cached, source-linked Groq cloud AI summaries of selected companies’ filed transcripts and presentations. Filter by Stock and Topic. Check PDF page, filing date and exchange coverage. Evidence found means a quote matched, not that the AI interpretation is verified. Missing insight is not proof of non-disclosure; not a trading signal.",
    "Action Plan": "Start here: review holdings warnings, fresh eligible research candidates, possible weekly triggers, sectors and results. A BUY is a study lead, not an order. Each section has its own columns.",
    "Signal Research": "Prioritize eligible new BUY/ADD signals using growth, delivery and sector evidence. Compare BUY with BUY and ADD with ADD. Missing evidence earns no point; the rank is not a return forecast.",
    "Compounders": "Study consistent revenue and profit growers. A star means a qualifying weekly trigger as well as growth, not a guarantee of future returns. Check valuation and filing quality.",
    "Signals": "Weekly technical classification and reason. Confirm using Decision date, latest price and the benchmark. The mid-week preview is not a final trigger.",
    "Holdings": "Observe existing holdings, price return and technical warnings. SELL is an exit-rule alert to review, not an executed sale. Check purchase date, recent filings and stale data.",
    "Replacement Review": "Compare flagged holdings against stronger relative-strength research candidates on the same completed week. These are comparison leads only; no swap or quantity is recommended.",
    "Sector Trends": "Find sectors with broad participation near yearly highs and delivery activity. A leading sector does not mean every constituent is healthy.",
    "Sector 52W Highs": "Find stocks setting yearly highs and accumulated names. Compare relative strength and current entry eligibility in Signals; a new high alone is not a BUY.",
    "Results": "Review reported quarterly revenue, profit and margins. Compare like-for-like quarters and consolidated/standalone basis. The verdict is a simple growth rule, not a valuation.",
    "Shortlist": "Ranked technical research leads using stage, strength, delivery and weighted averages. A high ranking alone is not an eligible entry; check Signals and the latest price.",
    "Turnaround": "Study previously weak stocks showing possible recovery. A low price is not necessarily cheap; check the business and weekly confirmation.",
    "Report": "Detailed indicators and delivery history for individual stocks. The As Of date matters; legacy weighted indicators are not the weekly decision rule.",
    "Daily Bands": "Market-wide counts of delivery/volume categories by trading day; counts describe activity, not buyer identity or future market direction.",
    "Sector Analysis": "Raw delivery category counts by sector and date. Larger sectors can have larger counts; use Sector Trends for normalized comparisons.",
    "PEAD": "Post-earnings announcement drift: study price reactions and continued movement after results. Timing and early estimates can be uncertain; no guaranteed drift.",
    "Data Status": "Check the actual source dates and coverage before interpreting any tab. A newly saved file can still contain old prices or filings.",
    "Guide": "Built-in dictionary and workflow. Read the signal definitions and tab guide before making an independent decision.",
}
ACTIONS = {
    "BUY": "Confirmed weekly uptrend entry trigger. Study the company and current entry zone.",
    "ADD": "Confirmed recovery above a rising line; study a fresh entry or top-up.",
    "BUY?": "Provisional entry preview only; wait for the completed week.",
    "ADD?": "Provisional recovery preview only; wait for the completed week.",
    "BUY-EXT": "Breakout already above the allowed entry ceiling; watch for a new setup.",
    "NO-BUY": "Entry blocked. Read Reason for the specific data, strength or eligibility check.",
    "HOLD": "Technical trend remains intact; continue reviewing the business.",
    "HOLD-WATCH": "Resting or dipping trend; monitor rather than add.",
    "HOLD-WEAK": "No new entry or add supported; read the signal reason.",
    "WATCH": "Developing setup without confirmed entry.",
    "BASE": "Stock consolidating without a confirmed entry.",
    "WARN": "A completed weekly close below a still-rising line; review downside risk.",
    "TIGHTEN": "Trend topping; review downside protection.",
    "EXIT-ZONE": "Topping phase; review holding risk, no new entry.",
    "AVOID": "Downtrend; no new entry.",
    "SELL": "Technical exit rule triggered; review holding and the reason.",
    "STALE": "Price series is lagging; verify data before relying on the signal.",
    "CHECK-DATE": "Verify if you owned the stock on the historical SELL date.",
    "NO DATA": "No usable analysis available; verify symbol and source data.",
    "Unknown": "Evidence unavailable or not comparable; never counts as a pass.",
    "Pass": "This specific research check passed; not proof of future returns.",
    "Fail": "This specific research check did not pass.",
}
METRICS = {
    "document type": "Transcript, investor presentation, or exchange coverage record.",
    "filing date": "Date the document was published by the exchange, not necessarily the quarter end or call date.",
    "exchange": "Exchange from which the source document or coverage status was obtained.",
    "research status": "Download, analysis, or exchange-check status. Partial/unavailable is not proof of non-disclosure.",
    "topic": "Research question category; not an investment signal.",
    "research question": "Actual analyst question when extracted verbatim, otherwise a standard research question.",
    "management answer / summary": "AI paraphrase of the disclosed information; verify the evidence quote and document before relying on it.",
    "evidence quote": "Text matched against the extracted PDF page. This does not validate every claim in the summary.",
    "pdf page": "One-based page number in the original PDF, including cover pages.",
    "source url": "Original exchange PDF link; verify the document and publication date.",
    "checked / analyzed (utc)": "Timestamp of source check or AI analysis, not the financial reporting period.",
    "model / detail": "Cloud provider/model, text-page coverage, rejected rows and tokens for completed chunks (not billed usage), or details of missing/failed requests.",
    "why": "Supporting reasons for this particular classification; verify the underlying indicators.",
    "why (from signals)": "Weekly signal reason plus holding-specific review information.",
    "what to watch for": "Condition to monitor; a preview is not a confirmed weekly action.",
    "growth tier": "Compounder growth band based on minimum quarterly revenue and profit growth.",
    "tier": "Compounder growth band, not a performance forecast.",
    "times flagged": "Count of recorded featured observations, not unique trades.",
    "reports flagged": "Number of reports in which this stock was flagged.",
    "first qualified": "First recorded date of qualification in local history.",
    "last ★": "Most recent locally recorded featured signal date.",
    "current sector": "Sector used in current report, not necessarily historical membership.",
    "peer sector": "Sector classification used for the dated research comparison.",
    "5d return %": "Price return over the most recent five-session window.",
    "kite roe %": "Return on equity from the dated Kite fundamentals export.",
    "profit gr %": "Profit growth from the dated fundamentals export.",
    "rev gr %": "Revenue growth from the dated fundamentals export.",
    "vs sma %": "Percentage above or below the completed 30-week simple average.",
    "stage 2 %": "Share of analyzed sector members classified in Stage 2.",
    "stocks": "Number of stocks represented by the sector data.",
    "days ago": "Calendar days since the recorded filing release date.",
    "pat ₹cr": "Profit after tax, in crore rupees.",
    "revenue ₹cr": "Reported revenue, in crore rupees.",
    "segment": "Report's stock classification, e.g. derivatives eligibility.",
    "momentum": "Summary of recent price-rate-of-change indicators.",
    "sqz ratio": "Volatility compression ratio; compare with the configured squeeze threshold.",
    "rsi signal": "Interpretation of the RSI momentum oscillator; not market-relative strength.",
    "distrib alert": "Potential distribution flag; delivery/volume cannot identify sellers.",
    "trend break": "Technical trend-break flag; check completed weekly decision.",
    "triple confirm": "Combined legacy confirmation flags; not a standalone buy decision.",
    "total": "Combined count across the displayed categories.",
    "sector signal": "Sector Trends classification (leading, emerging, lagging, fading); not a stock trigger.",
    "vc action": "Weekly Stage Analysis label from Signals; see Reason.",
    "signals action": "Weekly Stage Analysis label from Signals; see Reason.",
    "stock": "NSE trading symbol; verify it matches the company you intend to study.",
    "sector": "Industry classification used for this report; classifications can change.",
    "action": "Rule-based weekly signal. Read Reason and the signal dictionary; not a trade instruction.",
    "trigger": "Completed-week BUY or ADD technical event.",
    "do this": "Holding-specific review label; see the action dictionary and reason.",
    "reason": "Why the rule assigned this label, including blocked or missing evidence.",
    "if wk closed today": "Provisional signal using the unfinished week; not a confirmed trigger.",
    "last trigger": "Most recent recorded weekly event, not necessarily still eligible.",
    "trigger wk": "Week of the last recorded trigger, which may be older than the decision.",
    "decision": "Actual last session of the completed weekly signal, not report generation date.",
    "decision date": "Actual last trading session of the completed week used for the signal.",
    "as of": "Latest available stock close date; compare with benchmark and expected trading session.",
    "signal": "Rule-based status; interpret together with the Reason and relevant worksheet.",
    "status": "Classification in this worksheet; use the tab explanation and supporting fields.",
    "mcap": "Market-cap category (company size).",
    "score": "Rule-based ranking score within this list; not probability of success.",
    "wks in stg": "Weeks in the current completed weekly stage.",
    "rsi (14)": "14-period relative strength index, a 0–100 price momentum oscillator; not benchmark RS.",
    "squeeze": "Volatility compression flag; a potential setup, not direction confirmation.",
    "divergence": "Price and indicator moving differently; investigate before interpreting.",
    "ear %": "Earnings announcement reaction return under the PEAD methodology.",
    "drift %": "Price movement since the earnings reaction.",
    "timing": "Whether reaction timing is estimated or supported by filing time.",
    "stage": "1 = base, 2 = advance, 3 = top, 4 = decline; weekly stage when enabled.",
    "legacy stage": "Older weighted-average classification, retained for comparison only.",
    "30w sma": "Simple average of the last 30 completed weekly closing prices.",
    "sma slope %": "Change in the 30-week simple average over the configured slope window.",
    "rs sma": "Moving average of relative strength over the configured RS window.",
    "rs trend": "Whether relative strength is above or below its moving average.",
    "rs 30d %": "Daily relative-strength reading; separate from the completed-week decision.",
    "checks (of 7)": "Action Plan checklist passes out of seven; unknown earns zero.",
    "failed or unknown": "Checks not passed; missing evidence is explicitly unknown.",
    "passed": "Number of the three research factors passed (0–3).",
    "known": "Number of research factors with enough evidence (0–3).",
    "growth": "Positive, accelerating revenue and profit YoY; profit acceleration must exceed the configured threshold.",
    "delivery": "Recent 5 sessions versus prior 20: qualifying delivered quantity, volume, price rise and up-day delivery.",
    "sector lead": "At least configured peer count, positive median benchmark excess and qualifying 50-day average breadth; excludes the stock itself.",
    "rank": "Ordering within this list. Research ranks BUY and ADD separately by points then RS, not expected returns.",
    "action plan": "Listed = shown in Action Plan; Research only = not listed there. Older reports used In plan/Watch only.",
    "buy up to ₹": "Maximum study-entry price under the technical rule; above it, the setup is extended.",
    "ceiling ₹": "Maximum entry price under the completed-week SMA and configured extension rule.",
    "qty": "Quantity held on holdings rows; elsewhere illustrative shares at entry ceiling, not suggested allocation.",
    "position ₹": "Illustrative quantity times entry ceiling; not a capital allocation recommendation.",
    "risk %": "Entry ceiling to illustrative stop distance divided by entry ceiling; excludes gaps and costs.",
    "p&l %": "Unrealized price return versus recorded average purchase cost; excludes dividends, charges and taxes.",
    "buy price": "Average recorded purchase price in holdings.csv.",
    "close": "Latest available closing price, not live quote.",
    "latest ₹": "Latest available closing price, not live quote.",
    "quality": "Rule-based Kite export grade; missing/stale grade is not evidence of quality.",
    "fundamentals": "Supporting metrics from the dated Kite export; verify against latest filings.",
    "basis": "Consolidated (group) or standalone (company-only) filing; compare like with like.",
    "verdict": "Rule-based latest earnings growth label (STRONG/MIXED/WEAK), not a recommendation.",
    "accel": "Change in profit growth rate compared to the preceding quarter, in percentage points.",
    "eps": "Earnings per share (profit attributable per share).",
    "opm %": "Operating profit margin: operating profit relative to revenue.",
    "p/e": "Price divided by earnings per share; negative or missing earnings may leave it blank.",
    "pe": "Price divided by earnings per share; blank is not cheap.",
    "d/e": "Debt divided by equity; interpretation depends on industry.",
    "roe %": "Return on equity: profitability relative to shareholders' equity.",
    "adv cr": "Median daily traded value over 20 sessions, in crore rupees; liquidity proxy.",
    "sector wt %": "Current invested holdings market-value share in this sector, excluding cash/proposed trades.",
    "sector review": "Concentration review at 40%, warning at 50%; informational only.",
    "peer excess pp": "Median peer 63-session excess return over benchmark, percentage points.",
    "breadth %": "Percentage of qualifying peers above their 50-session average.",
    "peers": "Number of other sector stocks with comparable data.",
    "delivered ×": "Mean delivered quantity over latest five sessions divided by prior twenty.",
    "volume ×": "Mean traded quantity over latest five sessions divided by prior twenty.",
    "up delivery %": "Share of delivered quantity on positive-price-change days in the recent window.",
    "quarter end": "End date of the accounting quarter, not publication date.",
    "released (ist)": "Recorded filing release time in Indian time; used with conservative historical cutoff.",
    "filing coverage": "Availability/comparability explanation for growth evidence.",
    "relative strength gap pp": "Candidate RS minus holding RS, in percentage points on the same completed decision date.",
    "review holding": "Flagged existing holding; review why its technical rule weakened.",
    "study candidate": "Eligible non-held candidate with higher relative strength on the same completed week.",
    "holding action": "Holding-specific technical review label; see the reason in Holdings.",
    "candidate action": "Eligible weekly research trigger, not permission to trade.",
    "holding quality": "Existing holding's dated Kite fundamental grade.",
    "candidate quality": "Candidate's dated Kite fundamental grade.",
    "holding result": "Latest quarterly-growth verdict for the holding.",
    "candidate result": "Latest quarterly-growth verdict for the candidate.",
    "why compare": "Reason for comparison; not an instruction to replace either stock.",
    "source": "Data input or coverage item.",
    "observed date / coverage": "Actual available data date or count, not the workbook's modification time.",
    "interpretation": "What to verify before relying on the report.",
}

def metric(label):
    key = str(label).strip().lower()
    if key in METRICS:
        return METRICS[key]
    if key.startswith("rs ") or key.startswith("rs>") or key.endswith(" rs %"):
        return "Relative strength versus the benchmark (positive means outperformance over the configured window); not RSI."
    if "stop" in key or "exit" in key:
        return "Technical review level or distance to that level; weekly exits use the completed close, not an intraday touch."
    if "yoy" in key or "qoq" in key:
        return "Growth versus the same quarter last year (YoY) or preceding quarter (QoQ); pp means percentage-point change."
    if key.startswith(("roc", "return ", "excess ")):
        return "Price return or excess return over the stated horizon; excess is relative to benchmark."
    if key.startswith("wks"):
        return "Consecutive weeks relative to the applicable trend line, as indicated."
    if key.startswith("hq days"):
        return "Count of high-quality delivery/volume days in the stated window; not buyer identity."
    if key.startswith(("stage 1 alert", "stage 3 alert", "stg1 str", "s1 str")):
        return "Legacy technical stage alert or base-strength score; use weekly Signals for decisions."
    if key == "diverge":
        return "Indicator divergence flag; investigate with price and trend evidence."
    if key == "vs 10ma":
        return "Price distance from the 10-session moving average."
    if "52w" in key or "52wh" in key or "52wl" in key or "high" in key or "low" in key:
        return "Position or count relative to the past 52-week high/low; check the column units and lookback."
    if "dlv" in key or "delivery" in key or "accum" in key or key.startswith("n≥"):
        return "Delivery quantity/share or qualifying day count in the stated window; a demand proxy, not investor identity."
    if "vol" in key:
        return "Trading volume or volume multiple relative to the stated average; high volume alone does not establish demand."
    if "wma" in key or "dma" in key or "line" in key:
        return "Moving-average trend indicator; weighted/daily averages differ from the completed weekly SMA decision."
    if "pivot" in key or "cross" in key or "base w" in key:
        return "Technical breakout reference, crossing flag or base duration; confirm with the weekly signal."
    if re.match(r"\d{2}-(?:\d{2}-\d{4}|[a-z]{3})$", key):
        return "Delivery/volume observation for this trading date; see the Guide colour legend."
    if "result" in key or "filing" in key or "quarter" in key:
        return "Quarterly filing information; verify release date, period and basis."
    if "pp" in key or "pts" in key:
        return "Percentage-point change (difference between percentages), not percent growth."
    return ""

# Fixed rows are the actual generator's column headers. Empty optional tables have no header.
HEADER_ROWS = {"Intelligence": 3, "Signal Research": 4, "Compounders": 4, "Signals": 4, "Holdings": 2,
               "Sector Trends": 4, "Sector 52W Highs": 4, "Results": 4, "Shortlist": 2,
               "Turnaround": 3, "Report": 1, "PEAD": 3, "Replacement Review": 3, "Data Status": 2}

def action_sections(ws):
    """Recognize Action Plan section/title and following actual header, including older workbooks."""
    sections = []
    for row in ws.iter_rows():
        first = row[0]
        if (first.value and first.fill.fgColor.type == "rgb" and
                first.fill.fgColor.rgb[-6:] == "1F4E79" and isinstance(first.value, str)):
            sections.append({"title": first.value, "start": first.row, "end": ws.max_row, "header": None})
        elif sections and sections[-1]["header"] is None and isinstance(first.value, str) and first.value.upper() in ("STOCK", "SECTOR"):
            if sum(c.value is not None and c.font.bold and bool(c.fill.fill_type) for c in row) >= 3:
                sections[-1]["header"] = first.row
    for i, section in enumerate(sections[:-1]):
        section["end"] = sections[i+1]["start"] - 1
    return sections

def sections_for(ws):
    if ws.title == "Action Plan":
        return action_sections(ws)
    if ws.title not in ("Sector Trends", "Sector 52W Highs", "Sector Analysis"):
        return []
    sections = []
    for row in ws.iter_rows():
        n = row[0].row
        a = str(row[0].value or "")
        b = str(row[1].value or "") if len(row) > 1 else ""
        if ws.title == "Sector Trends" and (n == 4 and a == "Rank" or b == "Sector" and n > 4):
            sections.append(dict(title="Sector rankings" if n == 4 else "Sector breadth history",
                                 start=n if n == 4 else n-1, header=n, end=ws.max_row))
        elif ws.title == "Sector 52W Highs" and a == "STOCK":
            sections.append(dict(title="New yearly highs" if n == 4 else "Top accumulated stocks",
                                 start=n if n == 4 else n-1, header=n, end=ws.max_row))
        elif ws.title == "Sector Analysis" and a == "Delivery Band":
            sections.append(dict(title=str(ws.cell(n-1, 1).value), start=n-1, header=n, end=ws.max_row))
    for i, section in enumerate(sections[:-1]):
        section["end"] = sections[i+1]["start"] - 1
    return sections

def header_rows(ws):
    if ws.title in ("Action Plan", "Sector Trends", "Sector 52W Highs", "Sector Analysis"):
        return [s["header"] for s in sections_for(ws) if s["header"]]
    if ws.title == "Sector Analysis":
        return [r[0].row for r in ws.iter_rows() if r[0].value == "Delivery Band"]
    if ws.title == "Daily Bands":
        return [2] if ws.max_row >= 2 else []
    if ws.title in HEADER_ROWS:
        n = HEADER_ROWS[ws.title]
        if ws.max_row >= n and sum(c.value is not None for c in ws[n]) >= 2:
            return [n]
    return []

def add_help(wb):
    """Comments do not shift cells, formulas, filters or existing layout."""
    for ws in wb:
        if ws.title in TABS:
            ws["A1"].comment = Comment(TABS[ws.title], "Research guide")
        for n in header_rows(ws):
            for cell in ws[n]:
                if cell.value is not None and metric(cell.value):
                    cell.comment = Comment(metric(cell.value), "Research guide")
    if "Guide" in wb:
        ws = wb["Guide"]
        ws.append(["TAB GUIDE", "Purpose and interpretation"])
        for name, help_text in TABS.items():
            ws.append([name, help_text])
            ws.cell(ws.max_row, 2).alignment = Alignment(wrap_text=True)
            ws.row_dimensions[ws.max_row].height = 45
        ws.append(["SIGNAL DICTIONARY", "Review labels, not trade instructions"])
        for label, meaning in ACTIONS.items():
            ws.append([label, meaning])
            ws.cell(ws.max_row, 2).alignment = Alignment(wrap_text=True)
            ws.row_dimensions[ws.max_row].height = 32
