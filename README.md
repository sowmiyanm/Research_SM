# Research_SM — Stock Research & Holdings Intelligence

> **Who this is for:** anyone who opens the daily Excel report, including someone who has
> never heard of "Weinstein", "relative strength" or "delivery %". Sections 1–2 explain the
> ideas in everyday language, 3–5 walk through every sheet, column, label and colour, 6 covers
> **when to run it and when to act**, 7–9 give examples, mistakes and limits, and 10–12 cover
> setup, settings and the technical details.
>
> **Important:** this tool sorts and summarises market data. It is **not investment advice**
> and it does not know the future. Its buy/sell triggers have **not yet been proven to make
> money** (see [Honest limits](#9-honest-limits--read-this-once)). Use it as a well-organised
> starting point for your own decisions.

> **Quick start on any computer (Windows, Mac or Linux):** install Python 3.10+ from
> python.org, copy this folder, then:
>
> | | Windows | Mac / Linux |
> |---|---|---|
> | One-time setup | double-click `setup.bat` | `bash setup.sh` |
> | First data download | `run.bat monthly`, then `run.bat results` | `bash run.sh monthly`, then `bash run.sh results` |
> | **Every weekday evening** | `run.bat` | `bash run.sh` |
> | Browse latest Excel report | `run.bat viewer` | `bash run.sh viewer` |
> | [Offline backtest](docs/BACKTEST.md) | `run.bat backtest` | `bash run.sh backtest` |
> | Health check | `run.bat doctor` | `bash run.sh doctor` |
>
> Then open the newest `Delivery_Report_YYYY-MM-DD.xlsx` and start with the **Action Plan**
> sheet (first tab). The **Guide** sheet (last tab) explains everything inside the workbook
> itself.
>
> **How often?** Run it **every weekday evening after ~7 pm IST** (when NSE publishes the day's
> data), but **review confirmed buy/sell signals once a week**, using the Friday-evening or weekend run.
> The step-by-step routine is the [daily checklist (section 6.1)](#61-daily-checklist-the-routine-in-one-place).

> **Maintaining it yourself:** see **HANDOVER.md** (what was built, maintenance calendar,
> troubleshooting). When anything looks wrong, run `bash run.sh doctor` (Windows: `run.bat doctor`) first.

---

## Start here: what this system is for

**Discover stocks worth studying, and understand the performance and risks of stocks you already own.**
It organizes evidence from NSE prices and delivery, the Nifty 500 benchmark, quarterly filings,
and optional Kite fundamentals and manual holdings. A label such as BUY means the technical
research rule has triggered, not that you should buy. SELL is an exit-rule alert, not an executed
sale. No orders are placed, and the report does not build or allocate your portfolio.

### A five-minute routine for a first-time user

1. Run the daily report, then open Excel or run the local viewer (commands above).
2. Open **Data Status**. Compare the latest stock and benchmark dates with the latest expected
   NSE trading session. A newly generated file can contain old data. Check the individual
   As Of date and completed-week Decision date on Signals and Holdings.
3. Open **Action Plan → Your holdings** to understand warnings first. Read the reason, not
   just the action. Missing data or CHECK-DATE means verify, not sell.
4. Open **Action Plan → New research candidates**, then **Signal Research**. All currently
   eligible new discoveries appear regardless of how many stocks you hold (even if the file
   of holdings is missing). Existing holdings are separately monitored. BUY and ADD are
   ranked separately in Signal Research; Passed is the number of supporting checks out of
   three, Known is the number that could actually be evaluated.
5. Study the company: read Results and the optional [Intelligence tab](#optional-poc-fundamental-intelligence-nsebse--local-llm),
   compare sector/peers, valuation, balance sheet, annual report and announcements. Check the latest price against the entry ceiling. A high score
   is not a return forecast. Write down your own thesis before making any decision.

### What does the evidence mean?

| Research factor | What passes | What it does NOT establish |
|---|---|---|
| Growth | Positive and accelerating YoY revenue and profit; profit acceleration above configured threshold | Sustainable future growth or a fair valuation |
| Delivery | Last 5 sessions vs previous 20: delivered quantity ≥1.25×, volume ≥1×, price rises, over half of delivery on up days | Institutional buying or future price direction |
| Sector lead | Default ≥4 other peers; positive median 63-session excess vs benchmark; ≥60% above 50-session average | Every stock in the industry will outperform |
| Known / Passed | Missing or incomparable information earns no point; tie-break by RS then symbol | A probability of success |

### Replacement Review (optional)

If a held stock has a technical warning (SELL, TIGHTEN, WARN, HOLD-WEAK or HOLD-WATCH),
the sheet shows up to three currently eligible non-held discoveries with stronger relative
strength on the same completed decision date, in Action Plan order. It also shows
both quality/result labels, with Unknown for missing grades. For example, a held
stock at −8% RS and a candidate at +15% RS have a 23 percentage-point gap. That
is a reason to compare the businesses, not a reason by itself to sell or buy.
Stale/missing holding data or no comparable candidates produces no comparison.
Check taxes, charges, valuation and both theses independently. Holdings count and sector
weights are informational; none suppress eligible stock discoveries.

### How to read the website and workbook

Each viewer tab has a purpose and interpretation at the top. Hover column headings or
open the expandable dictionary for metric definitions and action meanings. For sheets
with multiple tables, choose the appropriate **Table section** before sorting/filtering.
Excel includes the same tab descriptions in the Guide and as comments on A1, and metric
comments on key header cells (hover the comment marker). The workbook and viewer use the
same underlying values. The viewer does not fetch quotes: regenerate the workbook then
reload it. Older workbooks lack the new columns and source status; regenerate them.

The quantity and position value columns are optional illustrations using configured risk
and size assumptions, not allocation advice. The 12-position default is only an offline
simulation setting; it does not limit discovery. Backtesting tests historical rules,
not guaranteed future performance, and needs dated historical input coverage.

[Scoring and exposure details](docs/SIGNAL_RESEARCH.md) · [Backtest assumptions](docs/BACKTEST.md)

## Contents

**Start here:** [Daily checklist](#61-daily-checklist-the-routine-in-one-place) ·
[Action Plan sheet](#31-action-plan-sheet-start-here) · [First-time setup](#first-time-any-computer)

1. [The big idea in one minute](#1-the-big-idea-in-one-minute)
2. [Six ideas you need (glossary)](#2-six-ideas-you-need)
3. [What's in the Excel file: sheet by sheet](#3-whats-in-the-excel-file--sheet-by-sheet)
   - [Action Plan](#31-action-plan-sheet-start-here) · [Compounders / ★ VIB](#32-compounders-sheet-and--very-important-buy) ·
     [Signals](#33-signals-sheet) · [Holdings](#34-holdings-sheet) · [Sector Trends](#35-sector-trends-sheet-sector-rotation) ·
     [Sector 52W Highs](#36-sector-52w-highs-sheet-short-term-ideas) · [Results](#37-results-sheet-latest-quarterly-results) ·
     [Shortlist](#38-shortlist-sheet) · [Turnaround](#39-turnaround-sheet) · [Report](#310-report-sheet-the-encyclopaedia) ·
     [Daily Bands / Sector Analysis / PEAD](#311-daily-bands-sector-analysis-pead) · [Guide](#312-guide-sheet-last-tab)
4. [Action words: what each label means](#4-action-words--the-dictionary)
5. [Colour legend](#5-colour-legend)
6. [How to use it: run daily, act weekly](#6-how-to-use-it--run-daily-act-weekly)
   - [6.1 Daily checklist](#61-daily-checklist-the-routine-in-one-place) · [6.2 How fresh each part is](#62-how-often-to-run-and-how-fresh-each-part-is) ·
     [6.3 Forgot to run it?](#63-forgot-to-run-it-for-a-while) · [6.4 Getting the most value](#64-getting-the-most-value) ·
     [6.5 Automating](#65-automating-the-daily-run-optional)
7. [Worked examples](#7-worked-examples)
8. [Common mistakes](#8-common-mistakes-to-avoid)
9. [Honest limits](#9-honest-limits--read-this-once)
10. [Setup & running](#10-setup--running): first time, holdings.csv, fundamentals, [corporate actions](#corporate-actions-splits-bonuses-rights-demergers), adding stocks, the log
11. [Settings you might change](#11-settings-you-might-change-configjson)
12. [Technical reference](#12-technical-reference)

## 1. The big idea in one minute

Every stock goes through a repeating **life-cycle**. It rests, rises, tops out and falls.
The method focuses on the rising phase; other investment approaches may differ. This tool checks ~1,000 NSE
stocks every day and answers three questions for each:

1. **Which phase is it in?** (resting, rising, topping, falling)
2. **Is it doing better than the overall market?** (we only want the leaders)
3. **Is delivery activity consistent with demand?** (shares delivered, not buyer identity)

It does the same for **sectors**, so you can see which industries are heating up. It also
checks **your own holdings**, so you know when one has stopped behaving well.

The method comes from **Stan Weinstein's "Stage Analysis"** (*Secrets for Profiting in Bull
and Bear Markets*, 1988). The same logic is in the "Virtuclass – Stage Analysis" TradingView
indicator: a 30-week average line plus relative strength against the Nifty 500.

---

## 2. Six ideas you need

### Idea 1 — The 30-week average ("the line")

Take the stock's closing price at the end of each of the last 30 weeks and average them.
That one number, plotted each week, is a smooth line that ignores day-to-day noise.

- Price **above a rising line** → the stock is in an uptrend.
- Price **below a falling line** → it is in a downtrend.
- The **line going flat** → the trend is pausing or changing.

> Why weekly and not daily? Weekly closes filter out the noise. A stock can dip below the
> line on Tuesday and recover by Friday; that isn't a real signal. **The report only fires
> triggers on a completed week (Friday's close).**

### Idea 2 — The four stages

```
          Stage 3 (top)
         ┌───────────┐
        /             \
       /  Stage 2      \  Stage 4
      /   (rising)      \ (falling)
─────┘                   \_________   ← Stage 1 (base) again
Stage 1 (base)
```

| Stage | Plain meaning | What the line does | What you do |
|---|---|---|---|
| **Stage 1 — Base** | Stock has stopped falling and is resting. Sellers are exhausted. | Flat, after a fall | **Watch.** Don't buy yet; it can rest for months. |
| **Stage 2 — Advance** | Buyers are in control. Price makes higher highs. | Rising, price above it | **The only stage to buy.** Hold while it lasts. |
| **Stage 2 (Pullback)** | A normal dip inside an uptrend. | Still rising, price slipped just under it | Hold. It can offer a second entry if it recovers. |
| **Stage 3 — Top** | Buyers and sellers are evenly matched after a big rise. | Flattening, after a rise | **No new buying.** Holders tighten their exit point. |
| **Stage 4 — Decline** | Sellers in control. | Falling, price below it | **Avoid. Sell if you own it.** |

> **Stage 1 vs Stage 3 look identical on one day.** Both have a flat line. The difference is
> what came *before*: a flat line after a fall is a base (Stage 1), and a flat line after a
> rise is a top (Stage 3). The **Signals** sheet remembers the history to tell them apart.
> Report, Shortlist and Turnaround share that stage when weekly analysis is enabled.
> The separately labelled Legacy Stage remains available for comparison.

### Idea 3 — Relative Strength (RS) vs the Nifty 500 — **our core rule**

The **Nifty 500** is an index of India's 500 largest listed companies; think of it as "the
market". RS asks one question: **over the last 30 weeks, did this stock beat the market?**

```
RS = (stock's growth over 30 weeks) ÷ (Nifty 500's growth over 30 weeks) − 1
```

Example: the stock rose 20% (×1.20) and the Nifty 500 rose 10% (×1.10).
RS = 1.20 ÷ 1.10 − 1 = **+9.1%**, so it beat the market by about 9%.

- **RS above 0 (green)** → outperforming the market. ✅ Playable.
- **RS below 0 (red)** → lagging the market. ❌ **We don't buy these, ever.**

**RS Trend** compares today's RS with its own recent average (10-period):
**Improving / Rising** means it is gaining ground, and **Weakening / Falling** means it is losing ground.

> **The rule built into this system:** *only stocks outperforming the Nifty 500 can get a
> BUY or ADD.* A stock that breaks out while lagging the market shows **NO-BUY** instead.
> The Shortlist and Turnaround sheets apply the same rule. Every RS number in the workbook
> is this same Nifty 500 calculation, so the sheets always agree.

### Idea 4 — Delivery % (an Indian-market speciality)

Every day NSE publishes how many traded shares were actually **taken into someone's demat
account** ("delivered") versus bought and sold within the same day.

- **High delivery (50–80%+)** → people are buying to *keep*. That's what institutions do
  when they build a position.
- **Low delivery (under 30–40%)** → mostly day-trading churn; not conviction.

High delivery **on a high-volume day on which the price didn't fall** is the strongest sign
of quiet accumulation. The report colours these days (see [Colour legend](#5-colour-legend)).

### Idea 5 — Volume

Volume is how many shares changed hands. "Volume ×2" means twice the normal amount.
A breakout on **heavy volume** (2× normal or more) is more believable than one on light volume.
Heavy volume on a *falling* day is a warning: big holders may be selling.

### Idea 6 — 52-week high and sector "breadth"

- A **52-week high** is the highest price in the last year. A stock making new 52-week
  highs has no unhappy buyers above it waiting to sell at break-even, so the road up is clear.
- **Breadth** is the share of a sector's stocks doing something. "40% of Pharma stocks are
  within 5% of their 52-week high" means the whole sector is strong, not just one stock.
  When breadth is **rising**, money is flowing into that sector. That's the basis of sector
  rotation.

---

## 3. What's in the Excel file — sheet by sheet

The file is named `Delivery_Report_YYYY-MM-DD.xlsx`. The filename is a report date, not a guarantee of source freshness. The following tabs are available when their inputs/settings permit (order may vary):

| # | Sheet | One-line purpose | Look at it… |
|---|---|---|---|
| 1 | **Action Plan** | **What to review now:** your holdings (sell/tighten/hold with exit prices), new buy candidates with a 7-point checklist, buy zone, stop and quantity, what may trigger this week, sectors to focus on, fresh strong results | **Daily, first** |
| — | **Signal Research** | Rank fresh eligible new triggers by three research checks | Daily |
| — | **Replacement Review** | Advisory matched-week comparison of flagged holdings and study candidates | When reviewing holdings |
| — | **Data Status** | Source dates and coverage; check before interpreting signals | Daily |
| — | **[Intelligence](#optional-poc-fundamental-intelligence-nsebse--local-llm)** | Cached, source-linked management commentary and key analyst questions for selected companies | After new filings / on demand |
| 2 | **Compounders** | Companies growing revenue AND profit ≥15% YoY in each of the last 3 quarters, and the **★ VERY IMPORTANT BUY** trigger | **Daily, second** |
| 3 | **Signals** | A BUY/SELL/HOLD verdict for every stock, using the 30-week line + RS vs Nifty 500 | Daily |
| 4 | **Holdings** | Verdict + trailing stop for **your** stocks (from `holdings.csv`) | **Daily** |
| 5 | **Sector Trends** | Which sectors are heating up / cooling down | **Daily** |
| 6 | **Sector 52W Highs** | Stocks hitting new 1-year highs, grouped by sector strength | **Daily** (short-term ideas) |
| 7 | **Results** | Every company's latest quarterly result: growth vs last year and last quarter, margin, verdict | **Daily in results season**, otherwise weekly |
| 8 | **Shortlist** | Best-ranked uptrend stocks near a good entry point | Weekly / when hunting |
| 9 | **Turnaround** | Beaten-down stocks that may be starting to recover | Weekly |
| 10 | **Report** | Everything about every stock (~55 columns + 60 days of delivery colours) | When digging into one stock |
| 11 | **Daily Bands** | Count of stocks in each delivery colour per day (market-wide mood) | Occasionally |
| 12 | **Sector Analysis** | Older sector view (raw delivery-colour counts, last 5 days) | Superseded by Sector Trends |
| 13 | **PEAD** | Stocks still moving after a strong reaction to quarterly results | During results season |
| 14 | **Guide** | Built-in manual: every sheet, action word, colour, the routine and the rules | Whenever unsure |

Where a sheet has an Excel filter, click the ▼ arrow to sort or filter. Use the viewer section selector for multi-table sheets. Header comments and Guide explain the key fields.

---

### 3.1 Action Plan sheet (start here)

Everything you need to act on, summarised from the other sheets:

- **Top rows:** the date of the prices; whether this week's triggers are **final** (the week has
  closed) or come from last week; and the market's stage, with what it means for buying.
- **1. Your holdings:** for each position, what to do (SELL / TIGHTEN / WARN / HOLD…), the
  **exit price** (sell if a *week* closes below it), how far the price is from it, your P&L,
  the latest result and the Quality label. SELLs are listed first.
- **2. New buy candidates:** each BUY/ADD, scored on 7 checks:
  1. beating the Nifty 500
  2. breakout volume ≥2×
  3. not more than 8% above the line
  4. sector LEADING or EMERGING
  5. Quality not WEAK
  6. latest results not WEAK
  7. market in an uptrend

  "Failed or unknown" identifies missing and failed checks. Unknown values earn no points.
  Only signals still inside the entry zone appear here. Each row shows the **buy-up-to price**
  (don't chase above it), the **stop**, the **risk %**, and a **quantity** sized so that hitting
  the stop from the displayed buy limit risks up to ₹10,000 before costs and slippage
  (max ₹2 lakh per position). A gap through the stop can exceed this. Set your own numbers in
  `config.json` → `action_plan`.
- **3. Watch this week:** last week's BUY/ADDs that have slipped back below the line this week
  ("ON HOLD": buy only if Friday closes above the price shown), stocks showing a provisional
  BUY/ADD, and stocks basing in a strong sector. Each comes with the weekly closing price it
  needs. Buy candidates also skip illiquid stocks (`min_adv_crore`) and WEAK Quality when
  `block_weak` is on, the same filters as the Signals sheet.
- **4. Sectors to focus on:** LEADING/EMERGING sectors and their most-accumulated stocks.
- **5. Fresh strong results:** STRONG results from the last 7 days in stocks beating the market.

---

### 3.2 Compounders sheet and ★ VERY IMPORTANT BUY

**The idea:** the best long-term stocks are businesses that keep growing 15–20%+ a year. When
such a business also gets a fresh weekly BUY, both the business and the price trend agree.

- **Compounder** = revenue **and** net profit each up **≥15%** vs the same quarter last year,
  in **each of the last 3 quarters** (from NSE filings). One good quarter isn't enough.
  **Tier "20%+"** = every one of those quarters ≥20% on both.
- **★ VERY IMPORTANT BUY** = a compounder that **this week** has a weekly **BUY or ADD**, is
  beating the Nifty 500, is inside the buy zone (0 to +8% above the 30-week line, not on hold),
  and trades at least ₹3 cr a day. These appear in a red box **at the top of the Action Plan**,
  with buy-up-to price, stop and quantity.

| Status | Meaning | What to do |
|---|---|---|
| **★ VERY IMPORTANT BUY** | Compounder + fresh weekly trigger in the buy zone | Highest-conviction buy (still check chart and news; respect the market banner) |
| **VIB — WAIT** | Compounder with a BUY/ADD that is extended (>8% above the line) or on hold | Wait for a pullback or Friday's close |
| **COMPOUNDER — WAIT FOR TRIGGER** | Compounder in an uptrend, beating the market, no fresh trigger | Watch-list: buy on its next weekly BUY/ADD |
| **COMPOUNDER — LAGGING MARKET** | Uptrend but RS ≤ 0 | Not buyable under the RS rule |
| **COMPOUNDER — NOT IN UPTREND** | Great business, price in Stage 1/3/4 | Wait for Stage 2 |
| **NEAR MISS** (grey) | Passed 2 of 3 quarters | Keep an eye on the next result |

Columns show revenue and profit growth for each of the 3 quarters (green ≥15%), the Kite ROE and
Quality, today's Signals action, stage, RS and distance from the line. **First qualified /
Reports flagged / Last ★** come from `data_cache/compounder_history.json`, which records every
run. A name flagged in many reports in a row is consistently strong. Thresholds are in
`config.json` → `compounders`.

> **First time:** run `bash run.sh results` once after this update. The sheet needs one
> more quarter of history per company than before. Until then it shows few or no compounders.

---

### 3.3 Signals sheet

**Row 1, the market banner.** It tells you the Nifty 500's own stage. Example:

> `MARKET — Nifty 500: Stage 2, +4.1% vs 30W SMA, SMA slope +2.3%/4w`

- Market in **Stage 2** → good conditions for buying.
- Market in **Stage 3** (red text, "Market topping") → be picky, tighten stops.
- Market in **Stage 4** (red text, "BEAR MARKET") → Weinstein's advice is to avoid new
  buying or cut position sizes. BUYs get the note `| MARKET STAGE 4`.
- If it says the Nifty 500 is **UNAVAILABLE**, the RS numbers are blank this run and
  nothing can be a BUY (fail-safe). Re-run later.

**Row 2** is a reminder of the rules. **Row 3** counts how many stocks fall under each action.

**The columns:**

| Column | What it means | How to read it |
|---|---|---|
| **STOCK / MCAP / Sector** | Ticker, size (Large/Mid/Smallcap), industry | Smallcaps move faster but are riskier. |
| **Action** | The verdict for this week | See the [dictionary](#4-action-words--the-dictionary). Rows are sorted SELL first, then BUY, then the rest. |
| **Reason** | Why it got that action, in words | Read this. It tells you what triggered the action. |
| **If wk closed today** | What the action *would* be if the week ended right now | **Not a trigger.** Only shown mid-week; a heads-up of what Friday might bring. |
| **Last Trigger / Trigger Wk** | Most recent real trigger in the last ~6 months and the week it fired | E.g. "BUY, 07-Nov-26" means it broke out 3 weeks ago. |
| **Stage** | Weekly stage (1–4, with Pullback) | Uses history, so it can tell a base from a top. |
| **Wks in Stg** | How many weeks it has been in this stage | Stage 2 for 1–8 weeks = early. 30+ weeks = mature; watch for a top. |
| **Close** | Latest price | |
| **30W SMA** | The 30-week average line | The level price should stay above. |
| **vs SMA %** | How far the price is above (+) or below (−) the line | **0 to +8%** = buyable zone. **+20%+** = stretched; wait for a dip. |
| **SMA Slope %** | How much the line moved in 4 weeks | Above +1% = rising, below −1% = falling, in between = flat. |
| **RS Nifty 500 %** | The core RS number (Idea 3) | **Green = beating the market. Red = lagging.** |
| **RS SMA / RS Trend** | RS's own 10-period average; Rising / Falling | Rising = getting stronger relative to the market. |
| **RS 30D %** | Same RS, measured over 30 *days* instead of 30 weeks | Short-term view; useful for quick sector plays. |
| **Vol x (wk)** | This week's volume ÷ average of the previous 10 weeks | **2.0+ on a breakout week = strong confirmation.** |
| **Trail Stop** | 30-week line minus 2% | If a holding **closes a week** below this, the uptrend is broken. |
| **Base Stop / Pivot** | Bottom of the recent resting zone / top of it (breakout level) | Pivot = the price to buy through. Base stop = an alternative exit point. |
| **ADV cr** | Typical daily traded value in ₹ crore | Under ~3 cr = hard to buy/sell without moving the price. |
| **Legacy Stage** | The older daily-calculated stage | For comparison only; it often mislabels bases and tops. |
| **Quality** | Fundamentals verdict: **STRONG / OK / WEAK / N/A** (see [Fundamentals](#fundamentals--quality-label)) | Prefer BUYs marked STRONG. Treat WEAK with suspicion. BUY/ADD reasons end with "\| Quality: …". |
| **Fundamentals** | One-line summary, e.g. `PG +44% · RG +32% · ROE 46% · D/E 0.0 · PE 76 [low ROE]` | PG = profit growth YoY, RG = revenue growth YoY, ROE = return on equity, D/E = debt ÷ equity, PE = price ÷ earnings. Text in [brackets] = red flags. |
| **Profit Gr % · Rev Gr % · ROE % · D/E · P/E** | The same numbers in separate, sortable columns | |
| **Latest Result** | The most recent quarterly result in one line, e.g. `Q2 FY27 (03-Nov): Rev +24% · PAT +29% YoY (accelerating) · STRONG` | Fresher than the Quality label (which uses the quarterly Kite export). See [Results sheet](#37-results-sheet-latest-quarterly-results). |
| **Result Verdict** | STRONG / MIXED / WEAK for that quarter | A BUY with a STRONG latest result has both price and earnings on its side. |

---

### 3.4 Holdings sheet

Built from `holdings.csv` (your stocks, buy prices, quantities). For each position:

| Column | Meaning |
|---|---|
| **Action** | **ADD** = trend fine and it just reclaimed a rising line; an optional top-up. **HOLD** = trend fine. **HOLD-WEAK** = trend fine but lagging the market; don't add more. **HOLD-WATCH** = in a pullback or resting; watch closely. **WARN** = closed a week below a still-rising line; first warning. **TIGHTEN** = trend topping (Stage 3); move your mental stop up to the 30-week line. **SELL** = trend broken (closed below the trailing stop, or entered Stage 4). **STALE** = the stock's prices stopped updating (suspended, renamed, failed download): no verdict; check it. |
| **Reason** | Why. "\| close below trailing stop" is added when the stop is breached. |
| **If wk closed today** | Mid-week preview. Not a trigger. |
| **Buy Price / Close / P&L %** | Your average cost, today's price, gain/loss. |
| **Trail Stop (30W SMA)** | The exit line: 2% below the 30-week average. It rises as the trend rises, so profits get locked in. |
| **To Stop %** | How far price is above the stop. Small (under 3%) = close to an exit. Negative = already below. |
| **RS Nifty 500 %** | Is your stock still beating the market? |
| **Stop Hit (week close)?** | YES = the last *completed* week closed below the trailing stop: sell. If only today's price is below it, the Reason says "SELL if Friday closes below ₹X". |
| **Quality / Fundamentals** | Fundamentals label and summary from the Kite export (see [Fundamentals](#fundamentals--quality-label)) |
| **Latest Result** | Latest quarterly result in one line; shown in red when the verdict is WEAK |

> **Price vs results:** the Action comes from the price trend; Quality and Latest Result come
> from the business numbers. When they disagree (e.g. STRONG results but SELL), Weinstein's
> rule is to follow the trend. The market often sees trouble before it shows up in reported
> numbers, or has already priced in the good news.

> **How Weinstein manages a holding:** keep it while it stays above a rising 30-week line.
> Sell on a **weekly close** below the line. Don't sell because of one bad day, and don't
> hold on hoping once the weekly trend has broken. Losses on the stocks that fail are
> meant to stay small; the big winners pay for everything.

---

### 3.5 Sector Trends sheet (sector rotation)

**What it answers:** *which industries is money flowing into right now?*

**Sector names come from the Kite Screener export** (e.g. "CDMO", "EMS", "Wires & Cables"),
and the same names are used on every sheet. Stocks missing from the export keep their older
`ticker_metadata.json` sector. Set `"sector_source": "metadata"` in `config.json` to go back to
the old names.

Row 1 gives a count of sectors in each state and the Nifty 500's 1-week / 1-month / 3-month return.
Row 2 explains the rules. One row per sector with 5+ stocks (smaller sectors are listed at the
bottom, unranked, with their label in brackets).

| Column | Plain meaning | Good sign |
|---|---|---|
| **Signal** | LEADING / EMERGING / LAGGING / FADING (see below) | LEADING or EMERGING |
| **Score** | 0–100 overall strength, used to rank sectors within the same signal | Higher |
| **Stocks** | How many of our stocks are in this sector | — |
| **Near High %** | Share of the sector's stocks within 5% of their 52-week high | 30%+ is strong |
| **Δ 5d / Δ 20d (pp)** | Change in Near High % vs 5 and 20 trading days ago (in percentage points) | Positive and rising |
| **New High 5d % / 20d %** | Share that made a brand-new 52-week high recently | 10%+ in 5 days = sector breaking out |
| **New Low 20d %** | Share that made a new 52-week low | Low. High = sector under pressure |
| **HQ Accum 5d / 20d** | Average "quality buying days" per stock per day (delivery ≥60%, volume above normal, price not down) | 5d higher than 20d |
| **Accum x** | HQ Accum 5d ÷ 20d. "new" = buying appeared from nothing | **Above 1.5 = buying accelerating** (shaded green) |
| **Stage 2 %** | Share of the sector in an uptrend | 50%+ |
| **RS>0 vs Nifty 500 %** | Share of the sector beating the market | 50%+ |
| **Median RS %** | RS of the middle stock in the sector | Positive |
| **Excess 1W / 1M / 3M %** | Typical stock's return minus the Nifty 500's | Positive (green) |
| **Top Accumulated (HQ days / 20d)** | Up to 3 stocks in the sector with the most quality-buying days in the last 20 sessions, e.g. `CIPLA(7), SUNPHARMA(4)`. Only stocks beating the Nifty 500 and not in Stage 4. | Names to study first when a sector turns EMERGING/LEADING |

**The four sector signals:**

| Signal | Rule | Plain meaning | What to do |
|---|---|---|---|
| **LEADING** 🟩 | 30%+ of stocks near highs, and that share not shrinking vs 20 days ago | The sector is already strong and holding | Best place to look for stocks |
| **EMERGING** 🟢 | Near-high share up 10+ points in 20 days, **or** 10%+ new highs in 5 days | Money is starting to flow in | Early sector-rotation opportunity; watch closely |
| **LAGGING** ⬜ | Neither strong nor improving | Nothing happening | Skip for now |
| **FADING** 🟧 | Near-high share down 10+ points in 20 days (or a leader dropping 10+ in 5 days) | Money leaving | Avoid new buys; review holdings there |

**The heat-map** (below the table) shows each sector's "Near High %" for the last 20 sessions.
Read each row left to right (oldest → newest). Red → yellow → green means the sector is
warming up. Green fading to red means it's cooling. This is the quickest way to see a
trend develop over the days you run the report.

---

### 3.6 Sector 52W Highs sheet (short-term ideas)

Every stock (with ADV ≥ 3 cr) that made a **new 52-week high in the last 5 sessions**, sorted
so stocks in LEADING sectors come first, then EMERGING, and so on.

| Column | Meaning |
|---|---|
| **Sector Signal** | The sector's label from Sector Trends. A new high in a LEADING/EMERGING sector is the strongest setup. |
| **Close / 52W High / Off High %** | Price, the 1-year high, and how far below it (0% = at the high) |
| **Last New High** | The most recent day it made a new high |
| **New Highs (20d)** | How many new highs in the last 20 sessions. Several = persistent strength |
| **Return 1M %** | Last month's move. Very large (+40%+) = may be stretched |
| **RS Nifty 500 %** | Must be positive to be playable. **Grey rows have RS ≤ 0 → not playable under our rule.** |
| **VC Action** | The weekly verdict from the Signals sheet. Prefer BUY / ADD / HOLD. A new high in a Stage 3/4 stock is usually a bounce, not a trend. |

**HQ Accum (20d)** (last column) = how many of the last 20 sessions were quality-buying days
(delivery ≥60%, volume above normal, price not down). Green = 3 or more. A new high backed by
accumulation is more trustworthy than one on thin buying.

**Top accumulated stocks to study** (a second table further down the same sheet; row 3 tells
you which row it starts on): the 30 stocks across the whole market with the most
quality-buying days in the last 20 sessions, whether or not they are at a new high. Stage-4
names are excluded; grey rows lag the Nifty 500 (not playable). Columns: HQ days over 20 and 5
sessions, average delivery over 10 and 30 days, distance from the 52-week high, 1-month return,
RS, VC Action, Quality and Fundamentals.

These are **research leads**: signs that institutions may be building positions. Study the
chart and results, then wait for a BUY/ADD on the Signals sheet before acting.

**Typical short-term sector play:** pick a LEADING or EMERGING sector with Accum x above 1
→ from this sheet, pick non-grey stocks in that sector whose VC Action is BUY/ADD/HOLD and
that aren't hugely extended (Off High % close to 0, Return 1M not extreme) → decide your exit
level *before* buying (e.g. the Trail Stop on the Signals sheet).

---

### 3.7 Results sheet (latest quarterly results)

One row per company with its **latest quarterly result**, newest first. The data comes straight
from NSE's "Integrated Filing – Financials" (each company's official filing).

| Column | Meaning |
|---|---|
| **Result Date / Days Ago** | When the result was published (gold = last 7 days) |
| **Quarter / Basis** | Quarter in the company's own financial year, named by the year it ends (Apr–Mar companies: Q2 FY27 = Jul–Sep 2026; Jan–Dec companies like ABB: Q3 FY26 = Jul–Sep 2026); Consolidated or Standalone |
| **Verdict** | **STRONG** = revenue ≥10% and profit ≥20% vs the same quarter last year, or back to profit *with* revenue ≥10%. **WEAK** = a loss, profit down 20%+, or profit falling without revenue growth. **MIXED** = in between. **N/A** = no year-ago quarter to compare with. |
| **Revenue / PAT ₹cr** | Sales and net profit for the quarter, in ₹ crore |
| **Rev / PAT / EPS YoY %** | Growth vs the same quarter last year (the fair comparison: seasonality cancels out) |
| **Rev / PAT QoQ %** | Growth vs the previous quarter |
| **Prev Qtr PAT YoY % / Accel** | Last quarter's profit growth; ↑ = growth is **accelerating** (a classic sign of a strong stock) |
| **OPM % / OPM Δ YoY** | Operating margin and its change vs last year in percentage points. Rising margins = pricing power. |
| **Since Result %** | Price move from the close before the result to today: how the market judged it |
| **VC Action / RS / Quality** | The stock's weekly signal, relative strength and Quality label, alongside |

The same summary appears as **Latest Result** on the Signals and Holdings sheets, e.g.
`Q2 FY27 (03-Nov): Rev +18% · PAT +32% YoY (accelerating) · STRONG`. The **PEAD** sheet now gets
its result dates from this feed too.

**First time:** `bash run.sh results` (Windows: `run.bat results`) once, about 15–30 minutes
(roughly four small downloads per company). After that, daily runs re-check only companies
whose next result is due. You can also check single stocks:
`python quarterly_results.py EMCURE TIMKEN` (see §10 for how to run `python` commands).

**How to read it:**
- **Results season** (roughly the 6 weeks after each quarter ends: mid-Jan, mid-Apr to May,
  mid-Jul, mid-Oct): sort by Result Date and check the gold rows (last 7 days) every evening.
- **A strong result plus a positive "Since Result %"** means the market agreed. Combined with a
  Signals BUY/ADD, that's the best setup. A strong result that the price *sold off* on is a warning.
- **Accelerating profit growth** (↑) for two quarters in a row is one of the most reliable
  signs of a leading stock.
- **For your holdings:** a WEAK result on a stock still in Stage 2 is not a sell signal by itself,
  but watch the trailing stop closely.

**Consolidated vs Standalone:** consolidated (the whole group) is used whenever both the latest
quarter and the same quarter last year have it. Otherwise both are taken as standalone, so the
growth comparison is like-for-like. For example, TIMKEN shows Standalone because its year-ago
quarter was filed only standalone.

**Year-to-date filings:** some companies (e.g. COALINDIA, COFORGE, AXISBANK) tag only the
year-to-date column in their filing, e.g. April–September for a September quarter. The quarter
is then worked out as year-to-date minus the previous quarter's year-to-date, and the summary
says "(qtr derived from YTD)". A few filings label quarterly numbers as year-to-date
(AXISBANK's Sep-2025 filing, for example). So a "year-to-date" figure is accepted as year-to-date
only if it is about as big as the quarters it should contain (compared with the previous
quarter); otherwise it is treated as a plain quarter. Life and general insurers are read
from their own formats: net premium as revenue, profit after tax as profit. Operating margin is left blank for banks and insurers,
where it isn't meaningful.

**Limits:** growth from a loss-making base is left blank (it isn't meaningful); "PAT turned
profit" is shown instead. NSE's Integrated Filing feed starts at the March 2025 quarter, so
nothing earlier is available. One-off items (asset sales, write-offs) aren't separated out; a
huge jump in profit may be a one-time gain, so read the filing for anything that looks too good.
Growth above +1,000% is shown in grey italics: usually a tiny base (e.g. ₹1 cr → ₹16 cr profit),
occasionally a misread filing (revenue growing 10× in a year almost never happens). Check the
filing before acting on such a stock, including on the Compounders sheet.

---

### 3.8 Shortlist sheet

Uptrend stocks that pass all quality filters, **ranked by how good the entry is right now**.

**Filters** (all must pass): Stage 2 or Stage 2 (Pullback) · RS vs Nifty 500 ≥ 0 · average
delivery over 30 days ≥ 45% · typical daily traded value ≥ ₹5 cr · not stale or delisted ·
no unresolved split/bonus data problem. If the Nifty 500 data is missing, the sheet is
**empty with a red warning** (deliberately; it won't show unfiltered names).

**Ranking:** 45% "how strong vs others" (RS percentile) + 55% "how good the entry is"
(close to the breakout pivot and a nearby stop). Penalties apply for chasing (more than 10%
past the pivot), a wide stop (more than 18% away) or no identifiable base. Bonuses go to a
fresh breakout above the 30-week line this week, especially on volume.

| Key column | Meaning |
|---|---|
| **RS Nifty 500 %** | Same RS as everywhere else |
| **52WH %** | Distance from the 52-week high |
| **Wks▲** | Consecutive weeks above the line |
| **Dlv30 / Dlv10** | Average delivery %, 30-day and 10-day. 10d above 30d = buying picking up |
| **Cross** | ✓Vol (green) = crossed above the line this week on heavy volume; ✓ (yellow) = crossed, volume light |
| **Pivot / →Pivot %** | Breakout price and distance from it. **Green (−2% to +5%) = in the buy zone.** Yellow (above +15%) = chasing. |
| **Stop / →Stop %** | Suggested exit level and distance to it. Pink (above 15%) = too much risk per trade. |
| **Base Wks** | How long it rested before the breakout. Longer = usually stronger |
| **Why** | Short tags: `Cross↑Vol`, `RS12%`, `Dlv58%`, `AtPivot`, `Ext18%` (extended), `Risk17%`, `CA-adj` (prices adjusted for a split/bonus) |

> The Shortlist uses the completed weekly stage when enabled. Its rank still includes
> separate weighted-average and delivery indicators.

---

### 3.9 Turnaround sheet

Stocks that fell a long way (25%+ below their 1-year high), are still near their 1-year low
(≤40% above it), and whose 30-week line has **stopped falling**. In other words, possible
recoveries ("J-curve").

| Status | Meaning |
|---|---|
| **CONFIRMED** (green) | Now in a clean uptrend above a rising line, **and RS > 0**. The recovery is real. |
| **PULLBACK** (light green) | Recovered, now dipping back to a rising line, **and RS > 0** |
| **WATCH** (yellow) | Still forming a base, or still lagging the market. **Don't buy yet.** |

Weinstein's rule: *buy strength, not the bottom.* A bounce inside a downtrend is not a recovery.
Most names here will be WATCH, and that's expected.

---

### 3.10 Report sheet (the encyclopaedia)

One row per stock, ~55 columns, then 60 columns of daily delivery % (newest first) coloured
by quality. Use it to dig into a single stock. Main groups:

| Group | Columns | What to look for |
|---|---|---|
| **Trend** | STAGE, Wks Above/Below, Price vs WMA, 30WMA Slope, Cross↑, Vol Conf, Vol Ratio | STAGE matches Signals when enabled. The remaining WMA fields are separate weighted indicators. |
| **Position** | 52W High %, 52W Low %, Near 52WH (gold = within 5% of high) | Near highs + uptrend = strength |
| **RS** | **RS vs Nifty 500**, RS Trend | Same RS as the Signals sheet |
| **RSI (14)** | 0–100 momentum gauge | Above 70 = "overbought" (normal in strong uptrends), below 30 = "oversold" |
| **PE** | Price ÷ earnings (from the Kite export in `fundamentals_drop/`, or a MarketLens export) | High PE = expensive expectations |
| **vs 200DMA** | Price vs its 200-day average | Above = most funds can own it |
| **ROC 1W / 1M / 3M, Momentum** | Price change over 1 week / 1 month / 3 months; "All Up", "Pullback", "Reversing Up", "Breaking Down", "All Down" | All Up = strong; Breaking Down = warning |
| **Divergence** | Bullish = price flat/down but delivery rising (quiet buying). Bearish = price up but delivery falling (weak rally) | |
| **Squeeze / Sqz Ratio** | Coiling (orange) = price range unusually tight, often before a big move | |
| **Delivery block** | Dlv 10d/30d, Dlv Trend, counts like `N≥50%+HV/45` (days in the last 45 with delivery ≥50% on high volume and price not down) | Higher counts = steadier accumulation |
| **Exit block** | Cross↓ WMA (SELL / SELL (Vol)), Distrib Alert, Stage 3 Alert, Trend Break (Lower High), vs 10MA, Dlv Momentum, Vol Spike↓ | Several warnings together = trouble |
| **Stage 1 Alert / Str** | Base showing early accumulation (score out of 5) | Watch-list material, not a buy |
| **As Of** | Date of the latest data. **Grey = stale** (data is old; don't trust signals) | |
| **Pivot, Stop, Base Wks, Why, Triple Confirm** | As on the Shortlist; Triple Confirm = above line + high volume + delivery ≥50% the same day | |
| **Date columns** | Daily delivery % coloured by quality, bold = high-volume day | Clusters of purple/dark green = accumulation |

F&O stocks (those with futures & options) have grey identity cells, so you can tell them apart.

---

### 3.11 Daily Bands, Sector Analysis, PEAD

- **Daily Bands:** for each of the last 60 days, how many stocks landed in each delivery
  colour. A rising "TOTAL (Vol>MA)" with lots of purple/green = broad accumulation across
  the market.
- **Sector Analysis (older):** raw counts of delivery colours per sector for the last 5 days.
  Big sectors always look busier because counts aren't adjusted for size. **Prefer Sector Trends.**
- **PEAD (Post-Earnings Drift):** stocks that reacted strongly to quarterly results.
  **PEAD LONG** = jumped ≥5% on ≥2× volume and is holding the gain (prices often keep
  drifting the same way for weeks). **FADED** = gave the jump back; ignore.
  **NEGATIVE** = fell hard on results; avoid / review if you own it. EAR % = the results-day
  move. Drift % = the move since. EARLY = reaction within the last few sessions.

---

### 3.12 Guide sheet (last tab)

A built-in manual inside every report: when to run and when to act, the four stages, RS, every
action word, every sheet, the Quality label and the colours. Anyone with only the Excel file can
use the report correctly from this sheet alone.

---

## 4. Action words — the dictionary

Used on the **Signals** sheet (and translated for **Holdings**). Only **BUY, ADD, SELL,
TIGHTEN, WARN** are *triggers* (something just changed on a completed week). The rest describe a
*state* (how things currently are).

| Action | Type | Plain meaning | What a Weinstein investor does |
|---|---|---|---|
| **BUY** 🟩 | Trigger | Just moved into an uptrend (Stage 2) this week, is beating the market, and isn't too stretched above the line | Consider buying. Strongest when the reason says "volume ≥2x" and the market isn't in Stage 4. |
| **ADD** 🟩 | Trigger | An uptrend stock dipped under its line and has now recovered above it, while beating the market | A second-chance entry or a top-up |
| **BUY-EXT** | Trigger | A real breakout, but the price is already more than 8% above the line | Wait for a pullback towards the line. Chasing raises risk. |
| **NO-BUY** 🟥(light) | Trigger blocked | Broke out, **but lags the Nifty 500 (RS ≤ 0)**. Also used when the Nifty 500 data is a day behind, or the stock has an unexplained big price move (the Reason says which) | Don't buy. This is our core rule. |
| **WATCH** 🟨 | State | Resting (Stage 1) near the line with RS improving, or just poked above a flat line | Add to watch-list; wait for BUY |
| **HOLD** | State | Healthy uptrend and beating the market | Keep holding |
| **HOLD-WATCH** | State | Uptrend but currently dipping below its rising line | Keep, but watch. A further weekly close lower may turn it into WARN/SELL. |
| **HOLD-WEAK** | State | Uptrend, but now lagging the market | Keep if you own it; don't add more |
| **WARN** 🟨 | Trigger | Just closed a week below its still-rising line | First warning. Often recovers, but be alert. |
| **TIGHTEN** 🟧 | Trigger | Uptrend just turned into a top (Stage 2 → 3) | Raise your exit to just under the 30-week line |
| **EXIT-ZONE** | State | In a top (Stage 3) | No new buys. Holders keep tight stops. |
| **SELL** 🟥 | Trigger | Closed a week below the line after an uptrend (including a pullback that never recovered once the line stops rising), or entered a downtrend | Weinstein exits here |
| **BASE** | State | Resting (Stage 1), nothing happening yet | Ignore until it becomes WATCH/BUY |
| **AVOID** | State | Downtrend (Stage 4) | Don't touch |
| **STALE** | — | Price data is lagging | Verify; do not rely on frozen signals |
| **BUY? / ADD?** | Preview | Possible unfinished-week trigger | Wait for confirmation |
| **CHECK-DATE** | Review | Purchase date unavailable for old SELL | Verify ownership date before interpretation |
| **NO DATA / Unknown** | Missing | Evidence unavailable or incomparable | Verify; no positive check earned |

---

## 5. Colour legend

**Delivery colours** (Report date columns, Daily Bands, Sector Analysis):

| Colour | Meaning |
|---|---|
| 🟪 Purple | Delivery ≥ 80% on a high-volume day: very strong holding demand |
| 🟩 Dark green | 60–80% on high volume: strong |
| 🟢 Light green | 50–60% on high volume: good |
| 🟦 Blue | 40–50% on high volume: moderate |
| 🟨 Cream | Under 40% on high volume: busy but mostly trading |
| ⬜ White | Normal or low volume: not meaningful |
| **Bold number** | High-volume day |

**Signal colours** (everywhere): **bright green** = buy-type signal · **light green** = good /
positive · **yellow** = caution / watch · **orange** = tighten · **red / pink** = sell / negative ·
**grey** = stale data, F&O marker, or not playable (RS ≤ 0) · **gold** = within 5% of 52-week high.

---

## 6. How to use it — run daily, act weekly

**The short version: run every weekday evening; review completed weekly signals at week end.**
The triggers are based on the *weekly* close, so they only become final after Friday's close.
The daily runs keep you informed (holdings drifting towards a stop, sectors heating up) without
pushing you to trade on noise.

| When | Time | What you do |
|---|---|---|
| **Every weekday evening** (after ~7 pm IST) | run ~25 min, read 5–10 min | `bash run.sh` (Windows `run.bat`), open the report, **monitor**. No trading. See the [daily checklist](#61-daily-checklist-the-routine-in-one-place). |
| **Friday evening or the weekend** | ~30 min | Run it (if Friday's run hasn't happened), then **decide**. Review the final weekly triggers and decide independently. |
| **Once a month** | One long run (~40–70 min) + 2 min | `bash run.sh monthly` (Windows `run.bat monthly`): rebuilds the price history. **Also** download a fresh NSE corporate-actions CSV into `corporate_actions/` ([how](#corporate-actions-splits-bonuses-rights-demergers)) |
| **After each results season** (mid-Feb, mid-May, mid-Aug, mid-Nov) | 5 min | New Kite Screener export into `fundamentals_drop/` (§10) |
| **Whenever you buy or sell** | 1 min | Update `holdings.csv` |
| **Every December** | 5 min | Add next year's NSE holidays to `nse_holidays.json` from NSE's official circular (only dates you are sure of; the next run tidies the cache to match) |

### 6.1 Daily checklist (the routine in one place)

**Every weekday evening after 7 pm IST.** The run takes ~25 min; reading takes 5–10 min.

1. **Run it:** `bash run.sh` (Windows: `run.bat`).
2. **Open** the newest `Delivery_Report_<date>.xlsx`. The date in the name should be today's
   (Friday's if you run at the weekend). If it's older, NSE hadn't published yet: re-run later.
3. **Read the Action Plan sheet, top to bottom:**
   - **Row 3, market banner:** Stage 2 = normal buying; Stage 3/4 = be cautious, smaller sizes.
   - **★ VERY IMPORTANT BUY:** compounders that got a buy signal this week.
   - **0. CATCH-UP:** appears only if you skipped days. Read it first.
   - **1. Your holdings:** look for **SELL / TIGHTEN / WARN**. Mid-week, a price below the stop is
     only a warning ("SELL if Friday closes below ₹X"). Act if the *week* closes below it.
   - **2–5:** new buy candidates, what to watch this week, sectors to focus on, fresh results.
4. **Don't trade mid-week.** Just note what to watch.

**Friday evening or the weekend: decide (~30 min).**

1. **Run it again** (if you haven't since Friday's close), so the weekly signals are final.
2. **Review the Action Plan:**
   - **Holdings first:** investigate SELL, TIGHTEN and WARN, reviewing the reason, costs and business thesis.
   - **New opportunities:** study starred names and section 2 candidates; compare the seven checks
     and Signal Research evidence. The **Buy up to**, **Stop** and **Qty** columns illustrate the rule,
     not an instruction or allocation. Check current valuation, the chart, filing and news independently.
3. **After trading, update `holdings.csv`** (symbol, buy price, quantity, buy date).

**Occasionally**

| When | Do |
|---|---|
| Monthly | Fresh NSE corporate-actions CSV into `corporate_actions/`, then `bash run.sh monthly` (full history rebuild, ~1 hr), then `bash run.sh doctor` |
| After each results season (mid-Feb / May / Aug / Nov) | New Kite Screener export into `fundamentals_drop/`, then `bash run.sh results` |
| Every December | Add next year's NSE holidays to `nse_holidays.json` |
| Anything looks wrong | `bash run.sh doctor` and follow its suggested fixes |

On Windows, write `run.bat …` instead of `bash run.sh …`.

#### Going deeper (optional)

The Action Plan summarises the other sheets. When you want more detail:

- **Holdings sheet:** "If wk closed today" gives an early warning per position.
- **Sector Trends:** read the heat-map rows left to right to see which sectors are warming up.
- **Results** (in results season): gold rows = reported in the last 7 days. A STRONG result with
  a positive "Since Result %" means the market agreed.
- **Signals:** filter Action = BUY/ADD to see every trigger. Prefer "volume ≥2x", 0–8% above the
  line, a LEADING/EMERGING sector and results/Quality not WEAK.
- **Sector 52W Highs / Compounders:** watch-lists of strong names waiting for a trigger.
- **Shortlist / Turnaround** rank candidates. Use the Action Plan for current eligibility.
- **Log every decision** (date, stock, price, action, reason) so you can judge the system later.

### 6.2 How often to run, and how fresh each part is

The report is a snapshot of the **latest data NSE has published**. Different parts of it change
at different speeds, and that decides how much weight to give each one:

| Part of the report | Updates | Becomes final / reliable | So… |
|---|---|---|---|
| Prices, delivery, volume | Every trading day, published by NSE ~6–7 pm IST | That evening | Run after 7 pm. Earlier in the day you get *yesterday's* data. |
| **BUY / ADD / SELL / TIGHTEN / WARN** (Signals, Holdings, Action Plan) | Once a week | After **Friday's close** (Thursday's if Friday is a holiday) | Act on them in the **Friday-evening or weekend** report. Mid-week they still show *last* week's triggers, which are still valid if you haven't acted yet. |
| "If wk closed today" (provisional) | Every day | Never: it's a preview | Use it to prepare, not to trade. It can flip back by Friday. |
| Trailing stop / exit price | Weekly (30-week line) | Friday | "Exit if a **week** closes below ₹X". A mid-week dip below it is not a sell. |
| Sector Trends, 52-week highs, accumulation | Every day | Next day (they're 5- and 20-day trends) | Fine to read daily; the 20-day heat-map shows direction. |
| Results sheet / Latest Result | When companies report (mostly in the 6 weeks after each quarter ends) | As filed | In results season, check the gold rows (last 7 days) each evening. |
| Quality label (Kite export) | Only when **you** drop a new export | Quarterly | Refresh after each results season; Signals row 3 shows its date. |
| Market banner (Nifty 500 stage) | Weekly | Friday | Sets the tone for the week's buying. |

**Common situations:**

- **Ran it during market hours?** You get the previous evening's report again. That's harmless.
- **Ran it on Saturday or Sunday?** You get Friday's data, and the weekly triggers are **final**.
  This is the best run for making decisions.
- **Missed some days?** See [Forgot to run it for a while](#63-forgot-to-run-it-for-a-while) below.
- **Ran it twice in one evening?** Harmless; the second run just rebuilds the same report.
- **Is the data current?** The first line of the Action Plan shows the price date, and the
  Report's "As Of" column flags stale stocks in grey. If NSE hadn't published yet, re-run later.
- **Market holiday?** Nothing new is published; the report repeats the last trading day.

### 6.3 Forgot to run it for a while?

**What you don't lose:** any data or accuracy. Each run downloads *every* trading day since the
last one (NSE keeps its daily files for years) and recalculates everything from the full price
history. The report you get after a two-week gap is exactly the one you'd have had by running
every day.

**What you do lose:** the *moment* when signals fired. Triggers fire on one specific weekly
close; a week later the stock simply shows its new state. For example, a BUY becomes HOLD, and a
SELL becomes EXIT-ZONE or AVOID. Without help you could miss a SELL on a stock you own, or chase a
BUY that has already run up. The program handles this for you:

1. **Catch-up section on the Action Plan.** If the previous report in the folder is 4+ days older
   than today's data, a **"0. CATCH-UP"** section appears at the top. It lists every trigger that
   fired in the gap and whether it still applies today:
   - **Holdings with SELL / TIGHTEN / WARN:** listed first, with today's action.
   - **BUY / ADD:** shown as one of three:
     - **Still valid** (green): still within the buy zone, 0–8% above the line.
     - **Missed the entry** (yellow): it has run more than 8% above the line, so wait for a
       pullback or ADD signal instead of chasing.
     - **No longer valid** (grey): the trend has failed since.
2. **Missed SELLs depend on purchase date.** A recent SELL can carry forward for up to
   eight weeks while the stock stays in Stage 3 or 4 if you owned it then. If the purchase
   date is missing, CHECK-DATE asks you to verify it. A current SELL, Stage 4 or a stop
   breach still takes priority.

**What to do after a gap:**

| Gap | Steps |
|---|---|
| A few days to a few weeks | Run it once (`bash run.sh` / `run.bat`). Read the **CATCH-UP** section first, then the rest of the Action Plan as usual. |
| During results season (mid-Jan to Feb, mid-Apr to May, mid-Jul to Aug, mid-Oct to Nov) | Also run `bash run.sh results`. A normal run checks at most 400 companies for new results, so after a long gap a few may still be pending. |
| More than ~2 months | Run `bash run.sh monthly` (full rebuild), then `bash run.sh results` and `bash run.sh doctor`. |
| More than ~2 years | Same as above. History older than the 2-year window simply isn't kept. |

The catch-up list is based on the date of the newest `Delivery_Report_*.xlsx` in the folder, so
**don't delete your old reports** (or keep at least the last one). It shows only each stock's
*most recent* trigger; the Signals sheet's **Last Trigger / Trigger Wk** columns show the same
for every stock.

**Why weekly decisions?** Daily prices are noisy. A stock can dip below its line on Tuesday and
recover by Friday. The method is designed around weekly closes; acting on daily moves adds
trades, costs and false signals without adding accuracy.

### 6.4 Getting the most value

1. **Start with the sell side.** Weinstein's exit rule (sell on a weekly close below the
   30-week line) protects capital whether or not the buy signals turn out to have an edge.
2. **Paper-trade the buy signals for 2–3 months first.** They have not yet been shown to beat
   the market (see [Honest limits](#9-honest-limits--read-this-once)). Keep a simple log of
   each weekend's BUY and SELL triggers: date, stock, price, action and reason. After a
   few months, compare the results with simply holding the Nifty 500. If the signals hold up,
   start with small positions and scale up gradually.
3. **Use sectors to narrow your search, not as signals in themselves.** Find an EMERGING or
   LEADING sector, then buy only its stocks that have a weekly BUY and positive RS.
4. **Respect the market banner.** When the Nifty 500 is in Stage 4, the usual right action is to
   do nothing new.
5. **Don't trade on the daily view.** Acting on mid-week moves defeats the purpose of a weekly
   method and multiplies costs and mistakes.

### 6.5 Automating the daily run (optional)

You can have the computer run the report every weekday evening so it's ready when you sit
down. The computer must be **awake** at that time.

**Windows: Task Scheduler.** Open Task Scheduler → Create Basic Task → Weekly, Mon–Fri,
7:30 PM → Start a program → Program: `C:\path\to\Research_SM\run.bat` → Start in:
`C:\path\to\Research_SM`. Tick "Run task as soon as possible after a scheduled start is missed".

**Mac / Linux: cron.** Run `crontab -e` and add one line (adjust the path):

```
30 19 * * 1-5 bash /path/to/Research_SM/run.sh >> /path/to/Research_SM/cron_run.log 2>&1
```

This runs at 7:30 pm, Monday to Friday. Check `cron_run.log` and `stock_screener.log` if a
report is missing. On recent macOS you may need to give `cron` "Full Disk Access" in
System Settings → Privacy & Security.

If the computer is asleep at the scheduled time, the run is simply skipped. The next run catches
up all the missed days, so nothing is lost.

Either way, re-run by hand if the HEALTH CHECK shows stale data (for example, NSE was slow
that evening).

---

## 7. Worked examples

*(Illustrative only; the stocks and numbers are made up to show how to read rows.)*

**Example A — a clean BUY**

| Action | Reason | Stage | vs SMA % | RS Nifty 500 % | Vol x | Sector signal |
|---|---|---|---|---|---|---|
| BUY | Stage 2 breakout, RS>0, volume ≥2x | Stage 2 | +4.5% | +12.3% | 2.6 | EMERGING |

Reading: the stock left its base this week, sits just 4.5% above the line (not stretched),
is beating the market by 12%, volume was 2.6× normal, and its sector is attracting money.
This is the textbook setup. The exit idea is the Trail Stop (line −2%), roughly 6–7% below.

**Example B — a blocked breakout**

| Action | Reason | RS Nifty 500 % |
|---|---|---|
| NO-BUY | Stage 2 breakout but lagging benchmark (RS −4.2% ≤ 0) | −4.2% |

Reading: the chart looks like a breakout, but the stock has done worse than the market over
30 weeks. Our rule says skip it. Check again if RS turns positive.

**Example C — a holding to act on**

| STOCK | Action | Reason | P&L % | To Stop % | Stop Hit? |
|---|---|---|---|---|---|
| XYZ | SELL | Stage 2 → 3: SMA flattening… \| close below trailing stop | −4.0% | −1.5% | YES |

Reading: the weekly close fell below the 30-week line − 2%. The uptrend is over by
Weinstein's rules. A small loss now avoids a potentially large one in Stage 4.

**Example D — a sector turning**

| Sector | Signal | Near High % | Δ 20d | New High 5d % | Accum x |
|---|---|---|---|---|---|
| Capital Goods | EMERGING | 22% | +14 | 12% | 1.8 |

Reading: a month ago only 8% of the sector was near highs; now 22% is. 12% made fresh
highs this week, and quality buying is running at 1.8× its recent pace. Money is rotating
in. Go to Sector 52W Highs and look at this sector's non-grey names.

---

## 8. Common mistakes to avoid

- **Acting on mid-week moves.** The "If wk closed today" column is a preview. Triggers count on Friday's close.
- **Buying laggards because the chart looks nice.** RS ≤ 0 = NO-BUY. That's the rule.
- **Chasing.** A stock 20–30% above its line can drop 15% and still be "in an uptrend". Wait for BUY-EXT names to pull back.
- **Ignoring the market banner.** Most stocks fall when the market is in Stage 4, however good they look.
- **Buying in Stage 1 "because it's cheap".** Bases can last a year or more. Wait for Stage 2.
- **Confusing Legacy Stage with the weekly stage.** The legacy value is for comparison only.
- **Ignoring stale data.** Grey "As Of" or STALE means the price is old.
- **Trading illiquid names.** ADV below ~3 cr means you may not get out at the price you expect.
- **Not setting the exit in advance.** Decide the stop before buying.

---

## 9. Honest limits — read this once

1. **Not proven profitable yet.** A test over the ~16 months of history available showed the
   BUY triggers did **not** beat the market, and SELL triggers were followed by gains. Every
   signal type lost in 2025 and gained in 2026, which means the market cycle dominated and the
   sample is too short to judge. Before relying on the triggers with real money, the system
   needs tests on historical membership and independent periods. See [Backtesting](docs/BACKTEST.md).
2. **Rank and eligibility differ.** The weekly stage is shared by default. A strong rank
   alone does not imply a new entry. A completed BUY can move to the watch list when
   the current price leaves the zone. See [backtest assumptions](docs/BACKTEST.md).
3. **Splits, bonuses, rights, demergers** are corrected from NSE's own corporate-actions file
   that you download monthly ([§10](#corporate-actions-splits-bonuses-rights-demergers)). After
   the file's end date, a new split shows as an unexplained big move and the stock is kept off
   the buy lists (`⚠CA-unfixed`) until you refresh the file. Demergers have no ratio in NSE's
   list, so the ratio is taken from the ex-date price move (an approximation).
4. **Sector labels** come from the Kite export (falling back to `ticker_metadata.json` for the
   few stocks it doesn't cover). Broad groups like "Trading" or "Diversified" mean little as sectors.
5. **Data gaps.** If NSE is unreachable, data can be stale. Always check the As Of date. Only
   NSE's main "EQ" series is downloaded, so ~80 mostly small stocks have holes of days to weeks
   while they traded in the trade-for-trade (BE) series, e.g. around a demerger. Their stage and
   signals across such a hole are less reliable; a demerger ratio taken across one (RAYMOND,
   QUESS) is approximate.
6. **Fundamentals are basic.** Quarterly results come from NSE filings, and ROE, debt, cash
   flow and PE from the Kite export (refreshed quarterly by you). One-off gains aren't separated
   out. There's no promoter holding or pledge data and no governance or accounting-quality
   check; do those yourself for anything you buy.

---

## 10. Setup & running

### First time (any computer)

1. Install **Python 3.10 or newer** from python.org. On Windows, tick "Add Python to PATH".
2. Copy the whole `Research_SM` folder. The `data_cache/` folder is optional: without it the
   first monthly run downloads everything again.
3. Run the setup and the first downloads:

| | Windows (Command Prompt in the folder) | Mac / Linux (Terminal in the folder) |
|---|---|---|
| Install | `setup.bat` | `bash setup.sh` |
| Prices (~40–70 min) | `run.bat monthly` | `bash run.sh monthly` |
| Quarterly results (~15–30 min) | `run.bat results` | `bash run.sh results` |
| Check | `run.bat doctor` | `bash run.sh doctor` |

The scripts create a private `.venv` folder with the right packages; nothing else on the
computer is changed.

> **Running the `python …` commands below.** They use the private Python inside `.venv`. Type
> them in a terminal opened in the `Research_SM` folder, replacing `python` with:
> - Mac / Linux: `.venv/bin/python`  (e.g. `.venv/bin/python quarterly_results.py EMCURE`)
> - Windows: `.venv\Scripts\python`  (e.g. `.venv\Scripts\python quarterly_results.py EMCURE`)
>
> The everyday tasks don't need this; `run.sh` / `run.bat` do it for you.

### Optional: local report viewer

To browse every sheet in the latest generated report without changing the workbook or
other data files, run this from the `Research_SM` folder:

```powershell
run.bat viewer  # Mac/Linux: bash run.sh viewer
```

It opens a read-only page at `http://127.0.0.1:8766/` with worksheet tabs, global search,
column filtering, sorting, pagination, section selection, contextual guides and metric tooltips. The expandable dictionary is also keyboard accessible. Use
**Reload report** to refresh the visible sheet. Switching tabs also detects a newer workbook. The viewer only binds to localhost and
reads the report; press Ctrl+C in the terminal to stop it.

Also do the one-time [Kite fundamentals export](#fundamentals--quality-label), download the
[NSE corporate-actions CSV](#corporate-actions-splits-bonuses-rights-demergers) into
`corporate_actions/`, and fill in [holdings.csv](#your-holdings--holdingscsv).

### Optional: Kite Connect local login

For a local Kite Connect app, register the redirect URL as exactly
`http://localhost:8765/` in the Kite developer console. Copy `.env.example` to `.env`,
enter the app's API key and API secret, then run:

```powershell
.\.venv\Scripts\python.exe kite_login.py
```

The script opens the Kite login page, receives the one-time request token on localhost,
verifies the resulting session, and saves the daily access token in `.env`. The token
expires at 6 AM the next day, so run the login again after it expires. `.env` is ignored
by Git; do not share it or commit it. The local login only tests authentication and does
not add historical or live market data to the report.

To see which read-only account APIs your app can access, run:

```powershell
.\.venv\Scripts\python.exe kite_capabilities.py
```

It checks profile, holdings, positions, today's orders and trades, GTT triggers, auctions,
and margins. An expired session or failed endpoint makes the check exit unsuccessfully. It prints availability and record counts only—not holdings, balances, or
order details, and writes no output files. Historical candles and live quotes are not
checked because they require the Connect tier.

> **Moving the cache between computers:** price files (`data_cache/*.pkl`) saved by one pandas
> version may not open in another. The program then quietly uses the Excel copies in
> `data_cache/excel/` (slower). One monthly run re-saves everything for the new computer.

### What the daily run does

The routine (when to run, what to read, when to act) is the
[daily checklist in section 6.1](#61-daily-checklist-the-routine-in-one-place). This part explains what
`bash run.sh` (Windows `run.bat`, same as `python main.py`) does behind the scenes.

Open the newest `Delivery_Report_YYYY-MM-DD.xlsx` (Excel, LibreOffice Calc, Google Sheets
or Numbers all work) and start with **Action Plan**. The date in the file name is the **date of
the prices** inside it, not the day you ran it: a Saturday run produces Friday's report. If NSE
hadn't published yet, the file keeps the previous day's date and the log says **"DATA NOT
CURRENT"**. Re-run later.

The daily run downloads only the new days since the last run. It also re-checks NSE for new
quarterly results, but only for companies whose next result is due (a handful of requests
off-season, a few hundred in results season, capped at 400 per run). The **first** run also
downloads ~500 small Nifty 500 index files (a few minutes, once).

**Check one stock's latest result** (prints a one-line summary, ~10 seconds):

```bash
python quarterly_results.py EMCURE TIMKEN
python quarterly_results.py --show EMCURE      # from the saved cache, no download
python quarterly_results.py --missing          # which stocks have no results / no comparison, and why
python quarterly_results.py --repair           # re-download just those stocks
python quarterly_results.py --debug COALINDIA  # inspect one company's filings (saved to debug_xbrl/)
```

### Monthly (or if something looks off)

```bash
bash run.sh monthly    # Windows: run.bat monthly — rebuilds 2 years of history (~40–70 min); auto-restores if it fails
```

### Your holdings — `holdings.csv`

```
symbol,buy_price,qty,buy_date
AKUMS,532.00,28,
EMCURE,1638.00,127,
```

- One stock per line, using the **NSE symbol** (e.g. `GVT&D`, `MANGLMCEM`).
- `buy_price` = your average cost (from Kite → Holdings → Avg. cost). `qty` and `buy_date` are optional.
  Use YYYY-MM-DD for the date. A missing date produces CHECK-DATE when an earlier
  SELL might predate the position. Current exits and breached weekly stops remain active.
- Lines starting with `#` are ignored. Delete the file to hide the Holdings sheet.
- Update it whenever you buy or sell. **Delete the line when you sell the whole position**
  (a held stock is kept out of the new-buy lists). Keep one line per stock.
- `holdings_template.csv` is a blank copy.

### Fundamentals & Quality label

Fundamentals come from **Zerodha's Kite Screener** (free with a Zerodha account):

1. Kite web → **Screener** tab → universe **All stocks**.
2. Make sure these columns are visible: P/E Ratio, Return on Equity, Debt to Equity, Revenue
   Growth YoY (%), Profit Growth YoY (%), Free Cash Flow, Dividend Yield, Market Cap (Cr), Sector.
   Extra columns are fine. If one of the first five is missing (or Kite renames it), the Quality
   label is switched off for that run with a warning, rather than graded on partial data.
3. Download, then drop the CSV into the **`fundamentals_drop/`** folder. The newest file is used
   automatically.
4. Refresh **once a quarter** after results season (quarterly results themselves update
   automatically; this export is only for ROE, debt, cash flow, PE and sector names). Row 3 of the Signals sheet shows the export
   date, and warns once it's more than 120 days old.

**How the Quality label is decided** (valuation is shown but not scored; strong uptrend
stocks are rarely cheap):

| Check | Pass | Red flag |
|---|---|---|
| Profit growth YoY | ≥ 20% | below 0% (profit falling) |
| Revenue growth YoY | ≥ 10% | below 0% (revenue falling) |
| ROE (return on equity) | ≥ 15% | below 8% |
| Debt ÷ Equity | ≤ 1.0 | above 2.0, or negative (negative equity) |
| Free cash flow | positive | — |

Banks, NBFCs, insurers and other lenders skip the debt and cash-flow checks (borrowing is
their business).

- **STRONG** = no red flags and passes nearly all checks.
- **WEAK** = two or more red flags.
- **OK** = in between.
- **N/A** = too little data.

It appears on the **Signals**, **Holdings** and **Sector 52W Highs** sheets, and as a `Q:STRONG`
tag in the **Shortlist** "Why" column. The Report's PE column is filled from the same export.

**Caveats:** Kite exports missing values as 0, so a 0 for P/E, ROE or growth is read as "unknown"
(a 0 P/E usually means loss-making). One-off events (asset sales, licensing deals) can produce
extreme growth or ROE figures; sanity-check anything that looks too good. By default the label is
informational. Set `fundamentals.block_weak: true` in `config.json` to make a WEAK stock show
NO-BUY instead of BUY/ADD. If a company was renamed and its symbol doesn't match, map it in
`fundamentals.aliases`, e.g. `{"HEG": "HEGRAPHITE"}`.

### Corporate actions (splits, bonuses, rights, demergers)

NSE's daily price files are raw: a 1:1 bonus halves the price overnight and would read as a
50% crash. The tool corrects this from **NSE's own list of corporate actions**, never by
guessing from the size of a fall.

1. nseindia.com → **Companies / Corporate Filings → Corporate Actions → Equity**, choose a date
   range (first time: the last 2 years; afterwards: the last few months), **Download (.csv)**.
   The file looks like `CF-CA-equities-01-08-2024-to-10-12-2026.csv`.
2. Save it in the **`corporate_actions/`** folder. Keep old files: they are merged.
3. Refresh it **once a month** (with the monthly run). `run.sh doctor` warns when it's >35 days old.

What happens on every run (in memory only; the saved prices stay raw NSE data):

| NSE "Purpose" | Example | Prices before the ex-date are multiplied by |
|---|---|---|
| Bonus a:b | Bonus 1:1 · Bonus 1:2 · Bonus 4:1 | b ÷ (a+b): 0.5 · 0.667 · 0.2 |
| Face value split / consolidation | From Rs 10 to Rs 2 | new FV ÷ old FV: 0.2 |
| Rights a:b @ premium | Rights 1:8 @ Premium Rs 358 | theoretical ex-rights price ÷ last close (usually 0.9–0.99) |
| Demerger / scheme of arrangement | Demerger | the ex-date fall (NSE gives no ratio) |
| Dividends, AGMs, buy-backs | — | ignored |

Two actions on the same day (e.g. split + bonus) are combined. A one-day move above 30% that NSE
does **not** list is a **real move** if it falls inside your file's date range (left as is), and
**unexplained** if it is after the file's end (kept off every buy list, `⚠CA-unfixed`, until you
refresh). Tags: `CA-adj` = adjusted (safe), `⚠CA-unfixed` = not explained yet.

**If NSE's file is missing something or a symbol was renamed**, add it yourself, either in
`corporate_actions/manual.csv`:

```
symbol,ex_date,factor,note
XYZ,2026-05-04,0.5,bonus 1:1 missing from NSE file
ABC,2026-07-01,,demerger (blank = take it from the ex-date price)
DEF,2026-03-02,1,real fall - do not adjust
```

or in `config.json` → `"corp_action_overrides": {"XYZ": {"2026-05-04": 0.5}}` (this wins over
everything). NSE's file uses each company's *current* symbol, so a renamed stock (e.g. HEG →
HEGAM) needs a manual line under the old symbol.

### Adding / renaming stocks

- **Add:** put the NSE symbol on a new line in `tickers.txt`. Its history downloads on the next run.
- **Rename** (e.g. after a merger): change it in `tickers.txt`, then rename
  `data_cache/OLD.pkl` → `NEW.pkl` and `data_cache/excel/OLD_historical.xlsx` → `NEW_historical.xlsx`.
- **Delisted names** are listed in the log's health check ("Likely delisted"); remove them from `tickers.txt`.

### Reading the log

`stock_screener.log` ends with a **HEALTH CHECK**: coverage (how many stocks have data),
newest date, stale/missing/duplicate counts. "All clear" = good. Warnings tell you what to fix
(usually: just re-run).

---

### Advanced command-line options

```bash
python main.py --batch-size 100 --max-workers 8  # performance tuning
python main.py --clear-cache                     # wipe cache first (rarely needed)
python main.py --mode monthly --no-backup        # not recommended
python main.py --mode monthly --min-coverage 70  # rollback threshold
python doctor.py --online                        # health check (same as run.sh doctor)
```

---

## 11. Settings you might change (`config.json`)

You don't need to touch these. The ones a user might want:

| Setting | Default | What it does |
|---|---|---|
| `stage_analysis.benchmark_name` | `"Nifty 500"` | The "market" RS is measured against |
| `stage_analysis.rs_timeframe` | `"W"` | `"W"` = RS over 30 weeks (weekly-chart reading). `"D"` = 30 days (daily chart) |
| `stage_analysis.rs_length` / `rs_ma_length` | 30 / 10 | RS look-back and its smoothing |
| `stage_analysis.sma_weeks` | 30 | Length of "the line" |
| `stage_analysis.slope_flat_pct` | 1.0 | How much (in % over 4 weeks) the line must move to count as rising/falling |
| `stage_analysis.max_entry_ext_pct` | 8 | Above this % over the line, a breakout becomes BUY-EXT |
| `stage_analysis.vol_confirm_x` | 2.0 | Volume multiple that counts as "confirmed" |
| `stage_analysis.trail_buffer_pct` | 2.0 | Trailing stop = line minus this % |
| `stage_analysis.require_rs_positive` | `true` | **The core rule.** `false` lets lagging stocks show BUY? / ADD? instead of NO-BUY |
| `stage_analysis.replace_legacy_rs` | `true` | Use the Nifty 500 RS in every sheet |
| `stage_analysis.min_adv_crore` | 3 | Hide stocks trading less than this (₹ cr/day) from Signals |
| `sector_trends.min_stocks` | 5 | Smallest sector that gets ranked |
| `sector_trends.near_high_pct` | 5 | "Near 52-week high" means within this % |
| `sector_trends.leading_near_high_pct` | 30 | % of sector near highs needed for LEADING |
| `sector_trends.emerging_delta_pp` | 10 | Breadth change (points) that marks EMERGING / FADING |
| `sector_trends.emerging_newhigh_pct` | 10 | % new highs in 5 days that marks EMERGING |
| `shortlist.min_adv_crore` / `min_deliv_30d` / `top_n` | 5 / 45 / 100 | Shortlist liquidity, delivery and length |
| `turnaround.*` | — | How beaten-down / near-low a stock must be for the Turnaround sheet |
| `quarterly_results.enabled` | `true` | Turn the Results sheet and daily results check off/on |
| `quarterly_results.max_tickers_per_run` | 400 | Most companies checked per daily run (backfill has no cap) |
| `quarterly_results.strong_rev_yoy` / `strong_pat_yoy` | 10 / 20 | Revenue and profit growth (%) needed for a STRONG verdict |
| `quarterly_results.accel_pp` | 5 | Profit growth must beat last quarter's by this many points to count as accelerating |
| `corp_action_overrides` | `{}` | Fix a missing/wrong corporate action: `{"XYZ": {"2026-05-04": 0.5}}` (1 = real move, don't adjust). Same as `corporate_actions/manual.csv` |
| `fundamentals.block_weak` | `false` | `true` = a WEAK Quality stock shows NO-BUY instead of BUY/ADD |
| `fundamentals.aliases` | `{}` | Map a renamed ticker to its Kite symbol, e.g. `{"HEG": "HEGRAPHITE"}` |
| `sector_source` | `"kite"` | `"kite"` = Kite export sector names everywhere; `"metadata"` = the older names |
| `use_nse_quote_api` | `false` | Try NSE's quote API for 52-week highs before Yahoo (NSE blocks scripts; leave off) |
| `pead.enabled` | `true` | Turn the PEAD sheet off/on |
| `holdings_file` | `"holdings.csv"` | Where your holdings list lives |
| `action_plan.risk_per_trade_inr` | 10000 | **Set to your own risk.** Rupees you accept losing if a new trade's stop is hit; drives the suggested Qty |
| `action_plan.max_positions` | 12 | Offline weekly portfolio simulation slot default only; no discovery limit |
| `action_plan.max_position_inr` | 200000 | **Set to your own limit.** Largest position the Action Plan will suggest |
| `action_plan.min_stop_pct` | 4 | Stops closer than this % are widened (very tight stops get hit by normal noise) |

> To edit `config.json`, open it in any text editor (Notepad, TextEdit), change the number, and
> save. Keep the commas and quotes exactly as they are. `bash run.sh doctor` tells you if the
> file got broken.

---

## 12. Technical reference

### Data flow

```
NSE archives (daily files)                         Yahoo Finance (fallbacks)
 ├─ sec_bhavdata_full_DDMMYYYY.csv  → price, volume, delivery per stock
 ├─ ind_close_all_DDMMYYYY.csv      → Nifty 500 + all NSE indices (cached in data_cache/index_closes.csv)
 └─ NIFTYBEES in the bhav copy      → legacy Nifty-50 proxy
NSE quote API (often blocked) → 52W high/low, PE   ─┐  Yahoo → 52W high/low, ^CRSLDX (Nifty 500)
MarketLens CSV in marketlens_drop/ (optional) → PE  │
NSE Integrated Filing – Financials (XBRL)  → quarterly results (data_cache/quarterly_results.json)
Kite Screener CSV in fundamentals_drop/    → ROE, D/E, FCF, PE, growth, sector names
                                                    ▼
NSE corporate-actions CSV in corporate_actions/ → splits, bonuses, rights, demergers (corp_actions.py)
                                                    ▼
data_cache/ (raw per-stock history, ~2 years)  →  calculations.py  (per-stock daily indicators,
                                                                    corporate-action back-adjustment in memory)
                                                    ▼
             stage_analysis.py  (weekly 30W SMA, stage with memory, RS vs Nifty 500, triggers)
             sector_trends.py   (52W-high breadth, accumulation, sector signals)
             quarterly_results.py (latest quarter vs last year / last quarter, verdict)
             fundamentals.py    (Quality label)
             pead.py            (post-earnings drift; result dates from quarterly_results)
             compounders.py     (Compounders + ★ VERY IMPORTANT BUY; history in data_cache/)
             action_plan.py     (Action Plan + Guide: summarises all of the above)
                                                    ▼
                          excel_generator.py → Delivery_Report_YYYY-MM-DD.xlsx (14 sheets incl. Action Plan, Compounders and Guide, atomic save)
```

### Calculations

```
Delivery %        = delivered qty / traded qty × 100
Volume ratio      = today's volume / 36-day average volume       (high-vol day = ratio > 1.0)

— Signals engine (stage_analysis.py), on COMPLETED weekly bars (week ends Friday) —
30W SMA           = simple average of the last 30 weekly closes
SMA slope %       = (SMA now / SMA 4 weeks ago − 1) × 100;  > +1 Rising, < −1 Falling, else Flat
Stage             = 2 if close ≥ SMA & Rising;  4 if close < SMA & Falling;
                    otherwise 3 if the last trend was up (2), 1 if it was down (4);
                    close < SMA & Rising after Stage 2 = "Stage 2 (Pullback)"
RS (Pine)         = (C / C[30]) / (N500 / N500[30]) − 1     (weekly bars by default)
RS trend          = RS vs SMA(RS, 10)
Vol x (week)      = week volume / mean of previous 10 weeks
Trail stop        = 30W SMA × (1 − 2%)
Triggers          = see section 4; BUY/ADD require RS > 0 when require_rs_positive = true
Daily RS history  = each day carries the last COMPLETED week's RS (no look-ahead)

— Sector Trends (sector_trends.py) —
52W high          = max of daily highs over 252 sessions (needs ≥240 sessions of history)
Near high         = close ≥ 52W high × 0.95
New 52W high      = today's high ≥ the max of the previous 251 sessions
HQ accum day      = delivery ≥ 60% AND volume > 36-day average AND close ≥ previous close
Accum x           = mean HQ days per stock per day (last 5) / (prior 20)
Excess return     = median stock return − Nifty 500 return (1W = 5, 1M = 22, 3M = 66 sessions)

— Quarterly results (quarterly_results.py), ₹ crore, current-quarter figures from the XBRL —
YoY / QoQ growth  = this quarter ÷ same quarter last year (or previous quarter) − 1; blank if base ≤ 0
OPM %             = (PBT + finance cost + depreciation − other income) ÷ revenue
Accelerating      = PAT YoY growth > previous quarter's PAT YoY growth + 5 points
Verdict           = STRONG: revenue YoY ≥ 10% and (PAT YoY ≥ 20% or back to profit)
                    WEAK: a loss, PAT YoY ≤ −20%, or PAT YoY < 0 with revenue YoY < 5%
                    MIXED otherwise;  N/A when there is no year-ago quarter
Since Result %    = latest close ÷ close before the reaction day − 1 (filings after 15:30 react next day)

— Quality label (fundamentals.py) — see "Fundamentals & Quality label"

— Legacy (calculations.py, Report/Shortlist trend columns) —
Weekly WMA        = weighted 30-week average (weights 1..30), slope ±2% over 4 weeks
RSI (14)          = Wilder RSI;  200 DMA = SMA(close, 200)
ROC 1W/1M/3M      = % change over 5 / 22 / 66 sessions
Divergence        = 20-day price change vs change in 10-day delivery average
Squeeze ratio     = ATR(10) / ATR(50); < 0.5 Coiling, < 0.75 Tight
Pivot / Stop      = top of the latest base (52-week window, skipping the last 4 weeks) /
                    max(base low, 30WMA) − 2%
```

### Safety guards

- **Stale/delisted** stocks (data more than 4 days behind the newest) are excluded from all
  ranked sheets and marked STALE on Signals.
- **Corporate actions** come only from NSE's list in `corporate_actions/` (plus `manual.csv` /
  `corp_action_overrides`). Unlisted big moves: real inside the file's range, unexplained (no
  buys anywhere: Signals, Action Plan, ★ list, Shortlist, Turnaround) after it.
- **Holidays / phantom days:** a downloaded file must carry the date that was asked for (on some
  holidays NSE serves the previous day's file). When `nse_holidays.json` changes, the next run
  repairs the cache once: it removes bars dated on holidays and downloads trading days that
  were skipped (fingerprint in `data_cache/.cache_repair.json`). A day NSE has no file for is
  retried on the next 2 runs, then accepted as "no data".
- **Stale holdings** show `STALE` (not HOLD) on Holdings and the Action Plan.
- **Benchmark freshness:** if the Nifty 500 file ends before the stock prices, the Signals
  banner turns red and no new BUY/ADD is issued until it catches up (exits still fire).
- **Incomplete weeks:** if a stock's data stops before the week's last session, that week stays
  provisional instead of firing a trigger on, say, Wednesday's close.
- **Muhurat sessions** (one-hour Diwali trading) are dropped by policy: they are listed as
  holidays, because their thin volume distorts averages and weekly bars.
- **Fail closed on RS:** no benchmark → no BUY/ADD, an empty Shortlist, Turnaround all WATCH.
- **Cache safety:** the monthly rebuild backs up the cache first and restores it if coverage
  ends below 80% or the run is interrupted. Cache files and the report are written atomically.
- **Health check** at the end of every run (coverage, stale, delisted, duplicates, corrupt files),
  plus **"DATA NOT CURRENT"** when the newest prices are older than the last trading day.
- **Gap refill:** a trading day missing across the market (a failed download) is re-fetched on the
  next run. Reports are named by the date of their data.
- **Weekly decisions:** stops and SELLs are judged on completed weekly closes; a mid-week breach
  is shown only as a warning.
- **Results feed:** each filing is downloaded once and cached; revised filings replace the
  original. If NSE refuses the connection, the run continues with cached results.

### Optional: MarketLens PE

NSE's PE data isn't in the free daily files. Export a screen (`Current Market Price > 0`) from NSE
Market Lens to CSV **manually** (don't scrape it) and drop it in `marketlens_drop/`. Each run uses the
newest file to fill the PE column. `python marketlens_augment.py` inspects an export and
cross-checks prices.

### Project files

```
main.py                    Runs everything: fetch, calculate, report, backup/rollback, health check
nse_data_fetcher.py        NSE/Yahoo downloads (bhav copy, index closes, 52W, holidays)
calculations.py            Per-stock daily indicators + corporate-action adjustment
corp_actions.py            Reads NSE's corporate-actions CSV (corporate_actions/) → split/bonus/rights/demerger factors
stage_analysis.py          Weekly Stage Analysis engine (Signals + Holdings sheets)
sector_trends.py           Sector breadth / 52W highs (Sector Trends + Sector 52W Highs sheets)
pead.py                    Post-earnings drift sheet (detachable)
excel_generator.py         Builds the workbook
data_cache.py              Per-stock history cache (pickle + readable Excel copy)
fundamentals.py            Kite Screener export → Quality label (fundamentals_drop/)
quarterly_results.py       NSE quarterly results (Integrated Filing) → Results sheet, Latest Result columns, PEAD dates
probe_nse_api.py           Diagnostic: if the Results sheet stops updating, finds NSE's current results API
action_plan.py             'Action Plan' (first sheet) and 'Guide' (last sheet)
compounders.py             'Compounders' sheet + ★ VERY IMPORTANT BUY (history in data_cache/compounder_history.json)
setup.sh / setup.bat       One-time install (creates .venv with the right packages)
run.sh / run.bat           Launcher: daily (default) | monthly | results | doctor
doctor.py                  Health check: environment, data freshness, NSE reachability, with fixes
nse_holidays.json          NSE trading holidays (add next year each December)
corporate_actions/         NSE corporate-actions CSV(s) you download monthly; optional manual.csv
HANDOVER.md                Maintenance guide: calendar, troubleshooting, how to change things
marketlens_augment.py      Optional PE import from a MarketLens export
config.json                All settings
tickers.txt / fno_tickers.txt   Universe / F&O list
holdings.csv               Your positions (symbol, buy_price, qty, buy_date)
Stock_Information/ticker_metadata.json   Market-cap class + sector per stock
docs/                      REVIEWS.md (all reviews: open items + every fix), Weinstein guide, history/ (original review files), original requirements
```

### Requirements

Python 3.10+, pandas 2.2+ (3.x recommended), numpy, requests, openpyxl, and internet
access to NSE (an Indian internet connection works best). Runs on Windows, macOS and Linux.

### License

Educational and personal use only. Not investment advice.

## Optional POC: Fundamental Intelligence (NSE/BSE + Groq cloud LLM)

**Purpose:** read management's own disclosures and important analyst questions alongside
existing financial/technical evidence. It is not part of the signal score or replacement rule.
The daily report and localhost viewer only read the local cache: no cloud key or API call is
needed to generate or view the report. Only the separate Intelligence command sends public filing
text and its company/document labels to Groq for inference. Holdings quantities, portfolio values,
broker credentials and technical signals stay local. No trading login or order execution is involved.

### Setup on Windows

1. Open [Groq Console](https://console.groq.com/keys), sign in, and create an API key.
   Groq may offer a limited free tier; check your account's current usage limits and charges.
   No local LLM installation or GPU is needed.
2. Open PowerShell in this repository and install/update dependencies
   (`.\.venv\Scripts\python.exe -m pip install -r requirements.txt`, or
   `python -m pip install -r requirements.txt` if no virtual environment).
3. Set the API key in that same PowerShell window, replacing the placeholder with your own key.
   Never paste the key into a chat, configuration file or Git commit.

   ```powershell
   $env:GROQ_API_KEY = "YOUR_API_KEY"
   .\run.bat intelligence --check-model
   ```

   The environment variable is session-only. Set it again when opening a new terminal.
   On macOS/Linux use `export GROQ_API_KEY="YOUR_API_KEY"` followed by
   `bash run.sh intelligence --check-model`.
   The test sends a synthetic disclosure to Groq, checks the returned JSON and supporting evidence,
   and exits with an error if the key/model is unavailable or no valid insight is returned. It does not
   download filings or write to your research cache, but consumes a small amount of API quota.
   This is a connectivity/format test, not a financial-quality benchmark.
4. Run `.\run.bat intelligence` for holdings plus configured `intelligence.watchlist` symbols.
   To test the existing cached RELIANCE filings without repeating exchange discovery:

   ```powershell
   .\run.bat intelligence RELIANCE --cached-only --days 90 --max-documents 1
   ```

   To discover new filings instead:

   ```powershell
   .\run.bat intelligence RELIANCE --days 90 --max-documents 4
   ```

   `--fetch-only` lists and downloads documents without any LLM call or API key.
   `--cached-only` skips announcement discovery (it may still download previously listed PDFs).
   If Groq is unavailable at startup, the command downloads only, reports the problem and returns
   a non-zero exit code. If authentication or quota fails during analysis, it stops cloud calls,
   saves completed chunks, and returns a non-zero exit code. Short HTTP 429 retry windows (up to
   60 seconds) are retried once; otherwise rerun later. There is no automatic switch to another model.

   The default is `openai/gpt-oss-120b`. To test another Groq model that supports strict JSON schema:

   ```powershell
   .\run.bat intelligence --model openai/gpt-oss-20b --check-model
   .\run.bat intelligence RELIANCE --model openai/gpt-oss-20b --cached-only --max-documents 1
   ```

   Each model has its own analysis cache. A temporary `--model` override does not change
   the Excel/viewer selection: edit `intelligence.model` in `config.json` before regenerating the report.
   The cloud provider is Groq only; adding another provider is future work. Previously downloaded
   PDFs are reused; previous local-model analyses and checkpoints are retained on disk but not used
   as cloud results. Run Intelligence again to produce cloud insights.

   **Control usage and resume safely:** start with one newly analyzed chunk:

   ```powershell
   .\run.bat intelligence RELIANCE --cached-only --days 90 --max-documents 1 --max-chunks 1
   ```

   Omit `--max-chunks 1` to process remaining chunks. For more than eight arguments after the mode,
   invoke `.\.venv\Scripts\python.exe fundamental_intelligence.py` directly.
   Defaults in `intelligence.inference`: `chunk_chars=4000`, `max_completion_tokens=2048`,
   `max_insights=3`, `read_timeout_seconds=90`. The token limit includes any model reasoning tokens.
   Logs show page ranges, elapsed time, token usage and errors; successful chunk usage is cached
   and summarized in the Intelligence tab. Failed/retried calls may also consume quota and are not
   included in that summary. Check Groq's dashboard for actual billed usage; the app does not
   enforce a monetary budget. `--max-documents` and `--max-chunks` bound the run.
   Only completed documents appear as evidence-backed rows. Ctrl+C or a failure preserves completed
   chunk checkpoints; changing generation settings starts new checkpoints, and changing the read
   timeout alone reuses them. Already-complete cloud analyses remain cached by model and filing.

5. Run `.\run.bat` to regenerate the workbook, then open **Intelligence** in Excel or
   `.\run.bat viewer` at [localhost](http://127.0.0.1:8766/).

### Which stocks / documents are checked?

Default selection is current non-zero holdings and the manually maintained watchlist; copy any
new shortlist/compounder research candidates into the watchlist or pass their NSE symbols directly.
This selection never restricts universe-wide discovery. NSE uses the exchange's public announcements
website endpoint; BSE uses its public disclosure endpoint with a verified numeric scrip code. In
`config.json`, add a six-digit BSE code for each selected NSE symbol, e.g. `"RELIANCE": "500325"`.
Only that verified sample mapping is included by default; unmapped symbols are explicitly marked
**Not configured** for BSE. Verify each code from official filings before adding it.

The first invocation looks back 450 days (roughly four result seasons, configurable with `--days`),
then successful checks reuse that coverage with a seven-day overlap. It attempts at most 16 documents
per invocation by default (latest first, failed attempts behind new work); rerun to process the backlog.
Identical PDF contents for the same company/model are analyzed once, even if on both exchanges.
Revisions with new filing URLs are processed separately. The first POC does not re-download already
cached URLs to detect in-place revisions. No fixed four-quarter completeness guarantee.

### How to read the Intelligence tab

- **Exchange coverage** rows are the most recent query status, including missing mapping or failures;
  no matching filing is not proof that a company never held a call.
- **Filing date** is the disclosure publication date, not the quarter-end. Read the period in the source.
- **Topic / Research question** include key analyst questions (verbatim when accepted), management's
  growth and margin outlook, order book, expansion, risks, demand and prior commitments where mentioned.
- **Management answer / summary** is the LLM's paraphrase; it is not a forecast generated by the system.
- **Evidence quote / PDF page / Source URL** identify the supporting extract and official filing. Quotes
  are checked for a matching span in extracted text. This does *not* prove that the entire summary or
  number is accurate; verify the full source. The viewer opens the exchange PDF in a new tab.
- **Research status** distinguishes pending, failure, no verified insight, and evidence found. Partial
  text extraction/rejected model rows are marked. A missing topic is unknown, not zero or proof of
  non-disclosure; the model can miss things even when the status says evidence found.
- **Checked / analyzed (UTC)** is the latest relevant processing date. Old cached evidence remains
  visible after a newer exchange check fails. Use the date and coverage records to judge freshness.

Documents and results live in ignored `data_cache/intelligence/` (PDFs and `index.json`). The LLM
uses text extraction per chunk, not images/audio, and may miss chart-only data, scanned or link-only
filings, or questions split across chunk boundaries. It validates literal supporting quotes, not
financial correctness. Exchange web endpoints may change, return partial data, or deny access; use
approved data access and respect service terms. BSE/NSE are not guaranteed APIs. No analyst consensus,
quantitative surprise, automated quarter-over-quarter guidance tracking, OCR, or impact on backtests
in this POC. The default model is an initial candidate, not a validated financial model.

Run `python -m unittest test_fundamental_intelligence` for offline parser, cache, evidence and viewer
payload tests. Test with selected actual companies locally before relying on the data.
