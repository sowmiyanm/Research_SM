# Review #10 — Buy/Sell Trigger Readiness + VC Stage Analysis

9 Dec 2026. Measured on the cached universe (1,031 tickers, last bar 18-Nov-2026, a Wednesday). The sandbox couldn't reach NSE, so NIFTYBEES stood in for the Nifty 500 in the tests. Run it locally to get the real Nifty 500 numbers.

---

## Summary

The data plumbing is solid. Coverage, deduplication, corporate-action adjustment, atomic cache writes and health checks all held up. **The signal layer isn't ready to drive buy/sell decisions.** The stage classifier mislabels about half of all Stage 1 and Stage 3 names. Triggers fire on unfinished weeks. There's no market filter. Nothing turns ~50 columns of state into a BUY or SELL decision for the stocks you actually own.

I've added the Pine logic as a separate engine that fixes these issues. It writes a new **Signals** sheet and an optional **Holdings** sheet. The legacy sheets are unchanged.

---

## A. Deficiencies that affect trigger correctness

| # | Issue | Evidence (measured) | Status |
|---|---|---|---|
| 1 | **Stage has no memory.** Stage 1 and Stage 3 are told apart only by whether the price is above or below a flat MA, on the current bar alone. A flat MA after an advance is a *top*. After a decline it's a *base*. | Of 221 "Stage 1" names, **158** spent the prior 6 months mostly in Stage 2 (they're really tops). Of 200 "Stage 3" names, **94** came out of Stage 4 (they're really bases). | Fixed in the new engine. Legacy `calculate_weinstein_metrics` unchanged. |
| 2 | **Signals fire on unfinished weeks.** The weekly WMA, Cross↑ and stage all include the partial current week, so a Wednesday cross can be gone by Friday. | **35** Cross↑ flags in the 18-Nov report were on a Mon–Wed partial week. | Fixed in the new engine: completed weeks only, plus a separate "If wk closed today" provisional column. |
| 3 | **WMA instead of SMA.** Weinstein and your Pine script both use a simple 30-week MA. A weighted MA reacts faster, so crosses and stages shift. | **79/1,031** stocks sit on opposite sides of the 30W SMA and the 30W WMA today. | New engine uses SMA. |
| 4 | **Stage whipsaw.** Stages are re-classified every *day* against a weekly MA. | Median **9** stage changes in 120 trading days (p90 16). The new weekly engine: median **3** per 26 weeks. | Fixed in the new engine. |
| 5 | **Wrong benchmark.** RS is measured against NIFTYBEES (a Nifty 50 ETF) for a universe that's mostly mid and small caps, using a 52-week Mansfield baseline. | — | New engine uses the Nifty 500 with your Pine RS formula. |
| 6 | **No market-regime filter.** Weinstein's first rule is to check the market before the stock. Nothing checks the market itself. | — | Added: the Nifty 500 is run through the same engine and shown in a banner. BUYs are tagged when the market is in Stage 3/4. |
| 7 | **No action or position layer.** The Report shows exit columns for 1,000 stocks but doesn't know what you hold, and no column says BUY / HOLD / SELL. | — | Added an `Action` column and a `holdings.csv` → **Holdings** sheet with a trailing stop at the 30W SMA. |
| 8 | **No evidence of an edge (yet).** See section C. | — | **Open.** You need more history to test this. |

## B. Engineering deficiencies

| # | Issue | Status |
|---|---|---|
| 9 | Every daily run re-downloaded the **whole 730-day NIFTYBEES window** (~500 bhav copies) before processing a single ticker. | **Fixed.** Now fetches only the days after the cached tail (`main.py`). |
| 10 | Report sheet: after `delete_cols`, column widths stayed on the old letters, so the 28-wide "Why" width landed 3 columns to the right. | **Fixed.** |
| 11 | The final report `wb.save()` wasn't atomic. An interrupted save left a corrupt `.xlsx`. | **Fixed:** temp file + `os.replace`. |
| 12 | **The cache pickles need pandas 3.x** (Python ≥3.11), but `requirements.txt` says `pandas>=2.0`. A fresh install on pandas 2.x can't read the cache (`NotImplementedError ... M8[us]`). I hit this. | Open. Pin `pandas>=3.0`, or store the cache as parquet/CSV. |
| 13 | Calculations take ~19 CPU-minutes per 1,030 tickers, because of row-by-row `iloc` loops (stage, RS trend, divergence, exit signals, base levels, stage-1 alert). | Open. Vectorising these would cut it roughly 10x. The new engine is vectorised (~35 s including the whole workbook). |
| 14 | `is_high_vol` uses 1.0× the 36-day average, so **28%** of all days count as "high volume". That dilutes every `N≥50%+HV` count. | Open. Consider 1.5×. |
| 15 | The Yahoo 52W overlay (last row only) is redundant now that prices are back-adjusted in memory, and it reintroduces the mixed-basis problem from Review 9. | Open. Recommend dropping it and using the rolling 252-day value on adjusted data. |
| 16 | `fetch_52week_batch_yahoo` shares one `requests.Session` across 5 threads (the same issue fixed for the bhav path). | Open, low. |
| 17 | Shortlist and Turnaround filter on the **legacy** stage, so they inherit issues 1–4. Turnaround's "Stage 1" pool is mostly tops. | Open for **stage**. **RS is fixed:** see section F. |

## F. Strict RS rule (added after review)

One RS definition now applies everywhere. Pine RS vs the Nifty 500 replaces the old Nifty-50 Mansfield RS in the `rs_ratio`, `rs_trend` and `rs_signal` columns, so the Report, Shortlist, Turnaround and PEAD sheets all read the same number as the Signals sheet. The history is mapped from completed weeks, with no look-ahead. Controlled by the config key `stage_analysis.replace_legacy_rs`.

"Only play stocks outperforming the Nifty 500" is enforced (`stage_analysis.require_rs_positive`):

- **Signals:** BUY and ADD require RS > 0. A Stage 2 breakout or reclaim with RS ≤ 0 is labelled **NO-BUY**. The old BUY? / ADD? labels are no longer produced.
- **Shortlist:** RS ≥ 0 vs the Nifty 500. If the Nifty 500 history is missing, the sheet is **empty with a red banner**. It no longer drops the RS filter.
- **Turnaround:** CONFIRMED / PULLBACK also require RS > 0. Otherwise the stock stays WATCH.
- **Holdings:** for a stock you already own, NO-BUY shows as HOLD-WEAK (don't add to it).

Verified on the 18-Nov data: Report, Shortlist and Signals RS match for all 855 stocks. No BUY/ADD and no Shortlist or Turnaround buy-tier row has RS ≤ 0.

---

## C. Event study — the uncomfortable result

I replayed the new engine week by week over the cached history: 13-week forward return minus the benchmark, ~68k stock-weeks.

| Trigger | n | Mean excess | Median excess | Hit rate |
|---|---|---|---|---|
| All stock-weeks | 68,064 | +1.7% | −1.3% | — |
| BUY | 305 | −1.1% | −3.9% | 39% |
| ADD | 358 | +0.8% | −2.0% | 43% |
| SELL | 739 | +4.4% | +1.7% | 54% |

Split by year, **every** trigger was negative in 2025 and positive in 2026, including SELLs. The result is driven by the market regime, not by the signals. Only about 70 weeks of signal history exist after the 30W SMA and 30W RS warm up, and that's one market cycle. **This doesn't show the method fails. It shows the system can't yet show it works.** Before you put money on these triggers, backfill 5+ years of bhav copies and re-run the study across several regimes (2018, 2020, 2022 corrections). The engine is already vectorised for that.

---

## D. What was added

**`stage_analysis.py`** (new, self-contained):

- Your Pine logic exactly. `weeklySMA = sma(close, 30)` on weekly bars. `res = (C/C[30]) / (N500/N500[30]) − 1`. `smaRS = sma(res, 10)`. The benchmark is forward-filled, matching `gaps_off`. Hand-checked against RELIANCE: identical to the last decimal.
- RS timeframe: `rs_timeframe: "W"` (30 weeks, the weekly-chart reading) by default. Use `"D"` for a daily-chart reading. Both values are shown on the sheet (`RS Nifty 500 %` and `RS 30D %`). **Confirm which chart you use the indicator on.**
- Stage with memory:
  - Stage 2 = price above a rising SMA.
  - Stage 4 = price below a falling SMA.
  - Flat or conflicting after Stage 2 = Stage 3. A dip below a still-rising SMA = Stage 2 (Pullback).
  - Flat or conflicting after Stage 4 = Stage 1.
  - Rising/falling means more than ±1% over 4 weeks (configurable).
- Triggers, on completed weekly closes:
  - **BUY**: Stage 1/3/4 → 2, with RS > 0 and price ≤ 8% above the SMA. Volume ≥ 2× the 10-week average is noted in the reason.
  - **BUY?**: same breakout but RS ≤ 0.
  - **BUY-EXT**: the breakout is too extended. Wait for a pullback.
  - **ADD**: price reclaims a rising SMA after a pullback.
  - **SELL**: weekly close below the SMA out of Stage 2, or entry into Stage 4.
  - **TIGHTEN**: Stage 2 → 3.
  - **WARN**: closed below a rising SMA.
  - Otherwise a state: HOLD / WATCH / BASE / EXIT-ZONE / AVOID. Stale tickers show **STALE**.

**`nse_data_fetcher.fetch_index_history()`** pulls Nifty 500 closes from NSE's daily `ind_close_all_DDMMYYYY.csv`, which I confirmed contains "Nifty 500" plus every sector index. It stores **all** indices in `data_cache/index_closes.csv` and only fetches new days after the first ~500-file backfill. Falls back to Yahoo `^CRSLDX`.

**Excel:**

- **Signals** is now the first sheet. It has a market banner, action counts, and one row per stock (ADV ≥ 3 cr) sorted SELL → BUY → … → AVOID. Columns include Action, Reason, the provisional read, last trigger and week, stage and weeks in stage, 30W SMA, RS (Pine colouring: green ≥ 0), trailing stop, base stop, pivot, and the legacy stage for comparison.
- **Holdings** appears if `holdings.csv` exists (see `holdings_template.csv`). Each position gets HOLD / TIGHTEN / SELL, P&L, the 30W-SMA trailing stop and a stop-hit flag.

**Config:** a new `stage_analysis` block (all keys optional) and `holdings_file`.

---

## E. Suggested next steps (in order)

1. Run `python main.py --mode daily` locally. The first run backfills about 500 index files (a few minutes).
2. Spot-check 5–10 names on the Signals sheet against your TradingView indicator (30W SMA level and RS %).
3. Pin `pandas>=3.0` (#12).
4. Backfill 5+ years and re-run the event study (section C) before trading on the triggers.
5. Switch Shortlist and Turnaround to the VC stage (#17). Vectorise the legacy loops (#13).

## G. Sector trends + holdings (added after review)

**Holdings:** `holdings.csv` now lists your 10 positions. `buy_price` is blank, so the P&L column is empty until you fill it in.

**Existing "Sector Analysis" sheet: weak for sector rotation.** It counts raw delivery-colour days over the **last 5 days only**:

- The counts aren't divided by sector size, so a big sector like Pharma (77 stocks) always outranks a small one.
- Its trend label compares only days 1–2 against days 4–5, with a ±1-stock threshold.
- It has no price, 52-week or relative-strength (RS) dimension.

It's kept for continuity but superseded.

**New: `sector_trends.py` adds two sheets:**

- **Sector Trends** — one row per sector (≥ 5 stocks). Columns:
  - % of stocks within 5% of their 52-week high, and its change over 5 and 20 days
  - % making new 52-week highs (last 5 and 20 days) and new 52-week lows (last 20 days)
  - high-quality accumulation days per stock, last 5 days vs the prior 20 (Accum x)
  - % of stocks in Stage 2 and % with RS > 0 vs the Nifty 500
  - median stock return minus the Nifty 500 over 1 week, 1 month and 3 months
  - a **LEADING / EMERGING / LAGGING / FADING** label, based on how many stocks are near highs
  - a 20-session heat-map of each sector's % near its 52-week high
- **Sector 52W Highs** — every stock that made a new 52-week high in the last 5 sessions (ADV ≥ 3 cr), grouped by its sector's label, with RS, VC Action and liquidity. Rows with RS ≤ 0 are greyed (strict rule).

Everything is recomputed from the price history each run, so a daily run shows the trend without storing extra files.
