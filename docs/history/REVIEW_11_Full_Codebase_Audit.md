# Review 11: full codebase audit (10 Dec 2026)

Three independent reviews covered (a) trading logic, (b) data parsing and enrichment and
(c) the pipeline and portability. Every finding below was checked against the code, and
the fixes were re-tested on the cached data and on your saved NSE filings.

## Fixed

### Trading logic (affects what you'd do)

| # | Problem | Fix |
|---|---|---|
| T1 | Holdings showed **SELL / Stop Hit on a single day's close**; the rule is a *weekly* close | Stops are judged on the last completed week's close. A mid-week breach shows "SELL if Friday closes below ₹X" |
| T2 | Action Plan listed **buy candidates that had already slipped back below the line** this week | They move to section 3 as "ON HOLD: buy only if Friday closes above ₹X" |
| T3 | **A slow breakdown never produced SELL** (pullback below the line, then the line flattens → only TIGHTEN) | New rule: Stage 2 → 3 with a weekly close below the line = SELL. 32 stocks in the test data moved from TIGHTEN to SELL |
| T4 | ADD on a stock you hold was hidden (shown as HOLD) | Holdings and the Action Plan show **ADD (optional top-up)** |
| T5 | Action Plan ignored the liquidity filter and `block_weak` | Same filters as the Signals sheet |
| T6 | `buy_date` like 2026-03-04 was read as 3 April | Parsed as YYYY-MM-DD first; DD-MM-YYYY also accepted |
| T7 | One failing legacy sheet could lose the whole workbook | Every sheet builder is isolated |
| T8 | "Watch this week" used last week's line | Uses the line including the forming week (what Friday will be measured against) |

### Quarterly results

| # | Problem | Fix |
|---|---|---|
| Q1 | **Fast growers (>~40% YoY) were mis-read**: genuine year-to-date treated as one quarter (e.g. +45% shown as −25%) | The YTD/mislabel test compares with the *previous quarter*, not a fixed 1.4× of a median |
| Q2 | A failed download of the newest filing made the company **disappear for weeks** | Retried after a day; meanwhile the previous quarter is shown |
| Q3 | Companies with a Jan–Dec or Jul–Jun financial year got wrong derived quarters | Financial-year start read from the filing's own start date |
| Q4 | An empty answer from NSE could wipe a company's saved filings | Saved history kept |
| Q5 | Consolidated profit included minority interest | Profit attributable to the company's own shareholders is used where filed (banks too) |
| Q6 | Operating margin included one-off exceptional items | Uses profit *before* exceptional items |
| Q7 | Per-run cap didn't prioritise companies whose result is due | Due results first |
| Q8 | "Accelerating" shown on falling profit | Requires positive profit growth |
| Q9 | Parser changes would mix old and new readings | Figures carry a parser version; `run results` re-reads old ones once |

### Pipeline and data integrity

| # | Problem | Fix |
|---|---|---|
| P1 | **A day that failed during catch-up left a permanent hole** in every stock's history | Each run looks for trading days missing across the market in the last 6 weeks and re-fetches them |
| P2 | **`stock_screener.log` was never written** (logging set up too early in another module) | Fixed; the log file now records every run |
| P3 | Health check said "All clear" when NSE was unreachable for everyone | Compares with the expected last trading day: "DATA NOT CURRENT" |
| P4 | Report named by run date, so a stale run looked fresh (and broke the catch-up) | Named by the **date of the data** |
| P5 | A missing or failed date was re-requested by ~1,000 tickers | Remembered for the run |
| P6 | Re-fetched data could be ignored in favour of old cached rows (unstable sort) | Stable sort: new data wins |
| P7 | Monthly rebuild wiped the cache even when the backup failed | Aborts instead |
| P8 | Holiday file could only add dates; one bad date stopped the rest loading | The file is the source of truth for the years it lists; bad dates are skipped. 26-Feb-2025 added |
| P9 | Text files read without an encoding (fails on some Windows locales) | UTF-8 everywhere |
| P10 | Windows: report open in Excel made the save fail | Saved as `…_HHMM.xlsx` with a warning |
| P11 | `run.bat` ran repair even if backfill failed; unknown modes silent; LF line endings | Fixed |
| P12 | Sector Trends: one stock a day ahead made whole sectors vanish; duplicate dates crashed it | "Today" = the latest date most stocks have; duplicates dropped; heat-map exactly 20 days |
| P13 | Gold-loan, AMC, fintech and similar firms got the debt test; some Kite suffixes not stripped; D/E 0 on empty rows counted as debt-free | Fixed in `fundamentals.py` |

## Known and accepted (not fixed)

1. **Signals not yet proven** over a long history (see REVIEW_10). This is the main open item.
2. Shortlist, Turnaround and Report still use the old daily stage. Use Signals.
3. Speed: legacy per-stock calculations take ~15–20 CPU-minutes per run (row-by-row Python).
   Linear in size; acceptable for a daily evening run.
4. Pickles saved by pandas 3 can't be read by pandas 2 / Python 3.10. Falls back to the Excel
   copies (slow). Use Python 3.11+.
5. A delisted or never-cached symbol in `tickers.txt` makes every run re-download its history.
   Remove dead symbols (doctor lists them).
6. EPS growth can be wrong in the quarter after a bonus or split when that quarter is derived
   from year-to-date figures. Revenue and profit growth are unaffected.
7. `Result Date` is the latest filing time (a revision can move it later than the original
   announcement).
8. Sector breadth counts only stocks with a full year of history on each day, so a stock
   reaching one year can nudge the 20-day change.
9. With `rs_timeframe: "D"` (not the default), "Last Trigger" uses weekly RS while "Action" uses
   daily RS.
10. A loss that narrows sharply is still WEAK (no "loss narrowing" verdict).
11. Recently listed stocks with less than ~34 weeks of history get no stage, stop or signal.

## Cleanup pass (stale code and confusion)

- **~2.5 min saved per run:** the NSE quote API (403 for every stock) is no longer tried by
  default (`use_nse_quote_api`: false; Yahoo supplies 52-week highs directly). The promoter-holding
  API (404 for every stock) is no longer called.
- **Removed dead code:** the old NSE financial-results fetcher (feed frozen since Dec-2024), the
  promoter fetcher, the retired Accumulation/Exit score stubs and their unused columns, an
  unused cache-info function, and unused imports and variables (pyflakes now reports 0 issues).
- **Diagnostics merged:** `probe_results.py` + `probe_results2.py` → one `probe_nse_api.py` (scans
  NSE's page for the current results API). Old probe/debug output folders deleted.
- **Stale docs:** `RUNBOOK.md` (Aug-2026; "run weekday mornings, go to the Shortlist") moved to
  `docs/history/`. The README daily checklist and HANDOVER replace it. Module headers and comments
  updated (calculations.py, main.py description, sheet order).
- **pandas 3:** fixed a silent object→bool conversion in the legacy cross-over columns.
- `.gitignore` covers caches, diagnostics and backups, but keeps `compounder_history.json`.
- `--skip-financials` still works (now a no-op) so old command lines and schedules don't break.
