# Reviews and fixes: one record (Dec 2026)

This file replaces the separate Review 10, 11, 12 (and 13, below) documents (originals in `docs/history/`).
It has three parts:

1. **Open items:** what is still not done or knowingly accepted. Read this first.
2. **What was fixed:** every finding from the three reviews, grouped by area, with its fix.
3. **Evidence:** the event study behind the main open item.

Older reviews (1–9, Aug–Nov 2026) are in `docs/history/` and describe the pre-December system.

| Review | Date | Scope |
|---|---|---|
| 10 | 9-Dec-2026 | Are the buy/sell triggers ready? Adds the VC Stage Analysis engine (Pine 30W SMA + RS vs Nifty 500) |
| 11 | 10-Dec-2026 | Full audit in three parts: trading logic, data parsing, pipeline/portability. Plus a stale-code cleanup |
| 12 | 10-Dec-2026 | External review: phantom holiday bars, crashes adjusted as splits, and 6 medium items |
| 13 | 10-Dec-2026 | Second external review of the Review 12 fixes: corporate actions moved to NSE's own list; repair loop, buy-list enforcement, partial weeks |

---

## Update on 31 December 2026

The weekly stage now feeds the ranked sheets by default. See the [offline backtest](BACKTEST.md)
for the new replay, its assumptions and the data needed to repeat it. The earlier event
study below predates the fixes. Keep it for historical context.

## 1. Open items

### Main open item

**The strategy still needs independent validation.** The original study in §3 had about
70 weeks after warm-up. The longer replay uses a sample of current tickers, which can omit
failed and delisted companies. Test on historical membership and a separate period before
drawing conclusions. See [Backtest](BACKTEST.md) and README §6.4.

### Known limits (accepted, with workaround)

| # | Item | Workaround / note |
|---|---|---|
| 1 | Resolved for weekly stage analysis. Weighted indicators still contribute to the research rankings. | Read the weekly stage separately from the ranking. |
| 2 | Legacy per-stock calculations take ~15–20 CPU-minutes per run (row-by-row Python) | Acceptable for an evening run; vectorising would cut it ~10× |
| 3 | Pickles saved by pandas 3 can't be read by pandas 2 / Python 3.10 | Use Python 3.11+; otherwise it falls back to the slower Excel copies |
| 4 | A delisted or never-cached symbol in `tickers.txt` is re-downloaded every run | Remove dead symbols (`doctor.py` lists them) |
| 5 | Corporate actions are only as current as the NSE file in `corporate_actions/`. After its end date a new split shows as an unexplained move (kept off buy lists). Demergers have no ratio in NSE's list: the ex-date fall is used. Renamed symbols (HEG → HEGAM) aren't matched | Refresh the file monthly (`doctor` warns at 35 days); `manual.csv` or `corp_action_overrides` for gaps |
| 6 | `Result Date` is the latest filing time (a revision can move it later) | — |
| 7 | Sector breadth counts only stocks with a full year of history each day | Small nudges in the 20-day change |
| 8 | Resolved. Daily mode freezes Last Trigger and Action at the completed close. | The offline replay requires weekly RS. |
| 9 | A loss that narrows sharply is still WEAK (no "loss narrowing" verdict) | — |
| 10 | Stocks with less than ~34 weeks of history get no stage, stop or signal | — |
| 11 | A filing tagged as a >100-day period that grows ≥50% QoQ could be read as year-to-date | Very unlikely; not changed |
| 12 | Diwali Muhurat sessions are dropped (listed as holidays) | Policy: one thin hour distorts volume averages and weekly bars |
| 13 | Some stocks have multi-week holes (e.g. moved to the BE/trade-to-trade series, which isn't downloaded). A big move across the hole is treated as real | — |
| 14 | Resolved. The optional weak-grade block covers the featured entries and watch list. | Off by default. |

### Small engineering items still open

| # | Item |
|---|---|
| 15 | `is_high_vol` uses 1.0× the 36-day average, so ~28% of days count as high volume. Consider 1.5× (`volume_ma_multiplier`) |
| 16 | The Yahoo 52-week overlay on the last row mixes bases with the back-adjusted history; the rolling 252-day value on adjusted data would be cleaner |
| 17 | `fetch_52week_batch_yahoo` shares one HTTP session across threads (low risk) |

---

## 2. What was fixed

### 2.1 Signal engine (Review 10)

The old system labelled about half of Stage 1/3 names wrongly, fired on unfinished weeks, had no market check and no BUY/SELL decision. A new engine, `stage_analysis.py`, replaces it for decisions. It drives the Signals, Holdings and Action Plan sheets.

| Problem (measured on 18-Nov-2026 data) | Fix |
|---|---|
| **Stage had no memory.** 158 of 221 "Stage 1" names were really tops, and 94 of 200 "Stage 3" names were really bases | Stage with memory: a flat line after an advance = Stage 3, after a decline = Stage 1, a dip below a rising line = Stage 2 (Pullback) |
| **Signals fired on unfinished weeks** (35 Cross↑ flags were mid-week) | Completed weekly closes only, plus a separate "If wk closed today" column |
| 30W **WMA** instead of the SMA (79 stocks on opposite sides) | 30-week **SMA**, as in Weinstein and the Pine script |
| Stage whipsaw: a median of 9 changes in 120 days | Weekly engine: a median of 3 per 26 weeks |
| Wrong benchmark (NIFTYBEES, Mansfield 52-week) | Nifty 500, Pine formula `(C/C[30])/(N500/N500[30]) − 1`, smoothed by a 10-period SMA. Matches TradingView to the last decimal on RELIANCE |
| No market-regime check | The Nifty 500 runs through the same engine and appears as a banner |
| No action/position layer | Action column, plus `holdings.csv` → Holdings sheet with a 30W-SMA trailing stop |

**Strict RS rule.** One RS (Pine vs Nifty 500) appears on every sheet (`replace_legacy_rs`). BUY/ADD require RS > 0, otherwise NO-BUY (`require_rs_positive`). The Shortlist is empty with a red banner if the Nifty 500 is missing. Turnaround CONFIRMED needs RS > 0. A held stock showing NO-BUY reads HOLD-WEAK.

**Triggers:** BUY (Stage 1/3/4 → 2, RS > 0, ≤ 8% above the SMA), BUY-EXT (too extended), ADD (reclaims a rising SMA), SELL (weekly close below the SMA out of Stage 2, or entry into Stage 4), TIGHTEN (2 → 3), WARN (closed below a rising SMA). Otherwise a state: HOLD, WATCH, BASE, EXIT-ZONE, AVOID, STALE.

**Added the same week:** the Nifty 500 and all sector indices from NSE's `ind_close_all` (Yahoo fallback); the Sector Trends and Sector 52W Highs sheets (`sector_trends.py`, which supersede the old 5-day Sector Analysis); Kite fundamentals (Quality flag); quarterly results; Compounders / ★ VERY IMPORTANT BUY; the Action Plan and Guide sheets.

### 2.2 Trading rules and sheets

| Problem | Fix | Review |
|---|---|---|
| Holdings said SELL / Stop Hit on a single day's close | Judged on the last completed week's close; a mid-week breach shows "SELL if Friday closes below ₹X" | 11 |
| Action Plan listed buys that had already slipped below the line | Moved to "ON HOLD: buy only if Friday closes above ₹X" | 11 |
| A slow breakdown never became SELL (only TIGHTEN) | Stage 2 → 3 with a weekly close below the line = SELL | 11 |
| ADD on a held stock was hidden | Shown as ADD (optional top-up) | 11 |
| Action Plan ignored liquidity and `block_weak` | Same filters as Signals | 11 |
| `buy_date` 2026-03-04 read as 3 April | YYYY-MM-DD first | 11 |
| "Watch this week" used last week's line | Uses the line including the forming week | 11 |
| **A stale holding still read "HOLD: trend healthy"** | Shows **STALE** on Holdings and the Action Plan | 12 |
| First computable week could show a fake BUY-EXT | Not counted as a breakout | 12 |
| Stage-memory seed never took effect | Falls back to the price 26 weeks earlier | 12 |
| "If wk closed today" could say BUY for a WEAK (block_weak) or stale stock | Shows NO-BUY / blank | 12 |
| Catch-up repeated this week's triggers | Shown once, in sections 1–2 | 12 |
| Compounders: missing liquidity data passed | Unknown ADV fails | 12 |
| One JSON typo erased the compounder history | Broken file kept aside, with a warning | 12 |
| P/E 0 shown green as cheap; the older MarketLens P/E beat Kite | Kite wins; P/E ≤ 0 blanked | 12 |
| Report said "⚠CA", Shortlist said "CA-adj" for the same stock | Same labels everywhere: `CA-adj` / `⚠CA-unfixed` | 12 |
| One failing sheet could lose the workbook | Every sheet builder isolated | 11 |

### 2.3 Price data integrity

| Problem | Fix | Review |
|---|---|---|
| **Phantom holiday bars.** On some holidays NSE serves the previous day's file, and it was stored as a new day. 13 dates in 2024–26, every stock | A file must carry the date that was asked for | 12 |
| **Wrong 2026 holiday list.** 6 real trading days were never downloaded (20-Mar, 30-Mar, 5-Jun, 17-Aug, 9-Oct, 21-Oct-2026) | Lists follow the official NSE circulars. When `nse_holidays.json` changes, the next run repairs the cache once (removes holiday bars, downloads skipped days) | 12 |
| **Crashes adjusted away as splits.** The turnover test passed 119 of 133 big drops (22 on panic volume) | Replaced (Review 13): adjustments come only from **NSE's corporate-actions CSV** (`corp_actions.py`, folder `corporate_actions/`): bonus, split, consolidation, rights (theoretical ex-rights price), demerger/scheme (ex-date fall). Same-day actions combined. An unlisted >30% move is real inside the file's range and unexplained (no buys) after it. Overrides: `manual.csv`, `corp_action_overrides`. Checked on the cache: 166 actions applied with a median leftover move under 2%; the Yahoo lookup (Review 12) is removed | 12, 13 |
| A day that failed during catch-up left a permanent hole | Market-wide missing days in the last 6 weeks are re-fetched each run | 11 |
| Re-fetched data could lose to old cached rows | Stable sort: new data wins | 11 |
| A failed date was re-requested by ~1,000 tickers | Remembered for the run | 11 |
| Nifty 500 freshness never checked | Log warning plus red Signals banner if the index ends before the prices | 12 |
| Missing index days re-requested silently | Listed in the log | 12 |
| Full 730-day NIFTYBEES re-download every run | Only new days | 10 |

### 2.3b Review 13 (second external review)

| Finding | Verdict | Fix |
|---|---|---|
| Repair verified only on a copy; real cache still has phantom bars | True (not a bug) | Applied on the next `main.py` run; `doctor` now reports holiday bars / missing days |
| Repair could re-run forever if NSE has no file for a day | Real | A day still missing after 3 runs is accepted as "no data" |
| "Real fall" verdict permanent; demergers/rights counted as crashes; small bonuses never checked; crash near a bonus adjusted away; save error on Excel-loaded data | Real | All removed by switching to NSE's corporate-actions list (above) |
| "Unexplained" only enforced on Shortlist/Turnaround | Real | Signals, Action Plan and ★ list too (NO-BUY) |
| +1,000% growth cutoff dropped real compounders | Real (Review 12 regression) | Value kept for ratings; shown grey/italic on Results |
| PEAD used the legacy stage | Real | Uses the weekly VC stage |
| A partial week could fire triggers; lagging benchmark only warned | Real | Week stays provisional if a series stops early inside it; no new BUY/ADD while the Nifty 500 lags |
| Muhurat reason recorded wrongly | Real | Policy recorded (§1 #12): 1-Nov-2024 was a real Muhurat session, 22-Oct-2025 a copy of that year's Muhurat file |
| Date check silent on a new NSE date format; index guard silent; non-core Kite columns silent; EPS fake drop after small bonus; non-dict history crashes | Real | Day skipped with a warning; logged; warned; EPS band tightened to 0.85–1.18; treated as broken file |
| `stage_analysis.top_n` unused; refresh queue assumes April FY | Not real | Used by Signals; the queue is quarter-end based |

### 2.4 Quarterly results and fundamentals

| Problem | Fix | Review |
|---|---|---|
| Fast growers mis-read (year-to-date taken as one quarter) | Compared with the previous quarter | 11 |
| A failed newest download made a company vanish | Retried; previous quarter shown meanwhile | 11 |
| Jan–Dec / Jul–Jun companies: wrong derived quarters | FY start read from the filing | 11 |
| …and wrong labels (ABB Sep-2026 shown as "Q2 FY27") | Labels in the company's own FY ("Q3 FY26") | 12 |
| An empty NSE answer could wipe saved filings | History kept | 11 |
| Profit included minority interest; margin included one-offs | Owners' profit; pre-exceptional PBT | 11 |
| Per-run cap ignored due dates | Due results first | 11 |
| "Accelerating" on falling profit | Needs positive growth | 11 |
| Parser changes mixed old and new readings | Parser version; old filings re-read once | 11 |
| Growth from a near-zero base (METROBRAND PAT +11,094%) | Above +1,000% shows n/a | 12 |
| EPS growth after a split/bonus (KOTAKBANK EPS −75% vs PAT +26%) | EPS YoY blanked when it disagrees with PAT growth | 12 |
| A renamed Kite column silently changed Quality (WEAK 132 → 38) | Lenient matching; Quality switched off if a core column is missing | 12 |
| Gold-loan/AMC/fintech got the debt test; Kite suffixes; D/E 0 on empty rows | Fixed | 11 |

### 2.5 Pipeline, safety and portability

| Problem | Fix | Review |
|---|---|---|
| `stock_screener.log` was never written | Fixed | 11 |
| "All clear" when NSE was unreachable | "DATA NOT CURRENT" check | 11 |
| Report named by run date | Named by the data date | 11 |
| Monthly rebuild wiped the cache when the backup failed | Aborts | 11 |
| …or when `tickers.txt` was missing (no restore) | Refuses to clear; restores if the run returns nothing | 12 |
| Holiday file could only add dates; one bad date broke it | The file is the source of truth per year; bad dates skipped | 11 |
| Final save not atomic; Windows save failed with Excel open | Atomic; falls back to `…_HHMM.xlsx` | 10, 11 |
| Encoding issues on Windows; `run.bat` ran repair after a failed backfill | UTF-8 everywhere; fixed | 11 |
| Sector Trends: one stock a day ahead hid sectors; duplicate dates crashed it | Fixed | 11 |
| A failed cache write still looked like success | Says the data will be re-downloaded; repair not marked done | 12 |
| Report column widths shifted after deleting columns | Fixed | 10 |

**Cleanup (Review 11):**
- **~2.5 min saved per run:** stopped calling the NSE quote API (403) and the promoter API (404).
- **Dead code removed:** old results fetcher, score stubs, unused imports (pyflakes: 0 issues).
- **Probes merged** into `probe_nse_api.py`.
- **Docs:** the old runbook moved to history.
- **Compatibility:** `--skip-financials` kept as a no-op.

---

## 3. Evidence: event study (Review 10)

The new engine was replayed week by week over the cached history. Each trigger is scored by its 13-week forward return minus the benchmark, over about 68,000 stock-weeks.

| Trigger | n | Mean excess | Median excess | Hit rate |
|---|---|---|---|---|
| All stock-weeks | 68,064 | +1.7% | −1.3% | — |
| BUY | 305 | −1.1% | −3.9% | 39% |
| ADD | 358 | +0.8% | −2.0% | 43% |
| SELL | 739 | +4.4% | +1.7% | 54% |

Split by year, **every** trigger was negative in 2025 and positive in 2026, SELLs included. The result is driven by the market regime, not the signals. This doesn't show the method fails; it shows the system can't yet show it works (see §1, main open item).

Caveat: the sandbox used NIFTYBEES in place of the Nifty 500, on data that was later found to contain phantom holiday bars (§2.3). Re-run the study after the cache repair and a longer backfill.
