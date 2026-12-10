# Review 12: external review findings, verified and fixed (10-Dec-2026)

Each finding was checked against the code and the cached data before it was changed.

## High

| # | Finding | Verdict | Fix |
|---|---|---|---|
| 1 | Phantom trading days | **Confirmed, and worse than reported.** The 2026 holiday list was wrong. Six real trading days were never downloaded (20-Mar, 30-Mar, 5-Jun, 17-Aug, 9-Oct, 21-Oct-2026). On 13 holidays, the previous session's file was stored as a new bar: 2-Oct, 1-Nov, 15-Nov, 20-Nov and 25-Dec-2024, 22-Oct-2025, and 15-Jan, 26-Mar, 31-Mar, 28-May, 26-Jun, 14-Sep and 10-Nov-2026. Each hit all ~1,000 stocks. The 31-Mar-2026 bar actually held 30-Mar data. | `nse_data_fetcher`: a file whose own DATE1 differs from the requested date is treated as a holiday (same check for index files). The holiday lists now follow the official NSE circulars (2024–2026). `main._repair_cache`: a one-off self-repair that removes holiday/weekend bars and downloads the skipped days over the full history. It re-runs only when the holiday list changes. |
| 2 | Crashes adjusted as splits | **Confirmed.** NSE's PREV_CLOSE cannot help: it is not restated on an ex-date (AJMERA 14-Jan-2026: PREV_CLOSE 910 vs close 185). | Each >30% drop is looked up once in split/bonus records (Yahoo, `fetch_split_events_yahoo`). The verdict is stored in the cache (`ca_check`/`ca_factor`). On record → adjusted by the exact ratio. No record → real fall, never adjusted. Unchecked → not adjusted and excluded from buys. The turnover-band test and `adjust_turnover_band` are removed. Manual override: `corp_action_overrides`. |

## Medium

| # | Finding | Verdict | Fix |
|---|---|---|---|
| 3 | Stale holdings shown as HOLD | Confirmed | `position_action(stale=True)` → `STALE` on Holdings and the Action Plan |
| 4 | P/E 0 coloured green; old MarketLens beats Kite | Confirmed | Kite P/E wins; P/E ≤ 0 is blanked and never coloured |
| 5 | Benchmark freshness unchecked | Confirmed (not happening yet) | Warning in the log plus a red Signals banner when the index ends before the prices |
| 6 | Renamed Kite column silently changes Quality | Confirmed | Columns are matched leniently; if a core column is missing, Quality is switched off with a warning |
| 7 | Wrong FY labels for Jan–Dec companies | Confirmed | `fy_label(qe, fy_start)` uses the company's own FY |
| 8 | Monthly rebuild can wipe the cache | Confirmed | Refuses to clear the cache without tickers.txt; restores the backup if the run returns nothing |

## Low

- Fake BUY-EXT on the first computable week: fixed (the stage-0 predecessor no longer counts as a breakout).
- Stage-memory seed never applied: fixed (it falls back to the price 26 weeks earlier).
- "If wk closed today" BUY for a WEAK stock (with block_weak on), and for stale stocks: fixed.
- Missing ADV passed the Compounders liquidity check: fixed (unknown fails).
- Catch-up repeated this week's triggers: fixed.
- One JSON typo erased the compounder history: fixed (the broken file is kept aside and a warning logged).
- Growth from a near-zero base: anything above +1,000% now shows as n/a.
- EPS YoY after a split/bonus: blanked when EPS and PAT growth disagree by more than 1.5×.
- `⚠CA` vs `CA-adj`: the Report now uses the Shortlist's labels.
- Failed cache write logged as success: the error now says the data will be re-downloaded, and the repair won't mark itself done.
- Missing index days re-requested silently: they are now listed in the log.
- `stage_analysis.top_n` unused: **not true**. Signals uses it; 0 = show all.
- Fast sequential growth read as YTD: only possible for filings tagged with a >100-day period that grow ≥50% QoQ. Left as is.

## Verified

An offline end-to-end run was done on a copy of the cache (network mocked). It covered the repair (13 holiday dates removed, 6 days refilled, 129 big drops checked) and the full 14-sheet report, with no errors. Holdings actions were unchanged. Synthetic tests: a 40% crash stays −51% below the 52W high (was −20%); a recorded 1:1 bonus is adjusted exactly; an override works; Yahoo down → not adjusted and excluded.
