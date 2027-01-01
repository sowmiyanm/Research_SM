# HANDOVER — running and maintaining this system on your own

**Research-first update:** Discovery is independent of holdings count. Replacement Review is an advisory comparison, not a swap. Data Status records coverage and source dates; the viewer and Excel Guide share column and tab explanations. The 12-slot setting is for offline simulations only. See README.


> Read with: **README.md** (what every sheet and column means, and the daily checklist in §6.1). This file covers what was built, how it fits together, what to do every
> day, quarter and year, and how to fix things when they break.
>
> **First thing to run when anything looks wrong:** `bash run.sh doctor` (Windows: `run.bat doctor`)
>
> **Command cheat-sheet.** The launchers work on any computer. On Windows use `run.bat` instead of
> `bash run.sh`. Any `.venv/bin/python3 X.py` below can be written `python X.py`
> (Windows: `.venv\Scripts\python X.py`).
>
> | Task | Command |
> |---|---|
> | Daily report | `bash run.sh` |
> | Monthly rebuild | `bash run.sh monthly` |
> | Quarterly results backfill/repair | `bash run.sh results` |
> | Health check | `bash run.sh doctor` |
> | One stock's latest result | `python quarterly_results.py EMCURE` |
> | Why results are missing | `python quarterly_results.py --missing` |

---

## 1. What was built (Dec 2026 session)

| # | Change | Why | Where |
|---|---|---|---|
| 1 | Full code review | Find what was wrong before trusting buy/sell signals | `docs/REVIEWS.md` §2.1 |
| 2 | **VC Stage Analysis**: your TradingView Pine script (30-week SMA + RS vs Nifty 500) | The old stage logic confused bases with tops, fired on unfinished weeks and used a weighted MA | `stage_analysis.py` → **Signals** sheet |
| 3 | Nifty 500 history from NSE (`ind_close_all` daily files) | RS needs the real benchmark; old code used a Nifty-50 ETF proxy | `nse_data_fetcher.fetch_index_history` → `data_cache/index_closes.csv` |
| 4 | **Strict RS rule**: only stocks beating the Nifty 500 can be BUY/ADD | Your core rule | `stage_analysis.require_rs_positive` (config) |
| 5 | One RS definition in every sheet | Report, Shortlist and Signals used to disagree | `apply_rs_to_frames` in `stage_analysis.py` |
| 6 | **Holdings** sheet from `holdings.csv` | SELL / TIGHTEN triggers for what you actually own | `excel_generator._build_holdings_sheet` |
| 7 | **Sector Trends** + **Sector 52W Highs**, with top accumulated stocks | Sector rotation and short-term plays | `sector_trends.py` |
| 8 | Kite Screener export → **Quality** label (STRONG/OK/WEAK), Kite sector names | Fundamentals filter; better sectors | `fundamentals.py`, `fundamentals_drop/` |
| 9 | **Quarterly results** from NSE Integrated Filing → **Results** sheet | Latest quarter growth vs last year and last quarter, verdict | `quarterly_results.py` |
| 10 | PEAD sheet fixed | It read a feed that froze in Feb 2025 | `pead.py` now gets dates from `quarterly_results` |
| 11 | Bug fixes | Column widths, atomic report save, NIFTY full re-download every day, XBRL hyphen bug, disabled frozen NSE financials fetch | `excel_generator.py`, `main.py`, `nse_data_fetcher.py` |
| 12 | `README.md` rewritten for a non-expert reader | You can read the report without help | `README.md` |
| 13 | `doctor.py`, `nse_holidays.json`, this file | Self-sufficiency | — |
| 14 | **Action Plan** (first sheet) + **Guide** (last sheet) in every report | The workbook says what to do and explains itself; no other document needed | `action_plan.py` |
| 15 | Runs on any computer: `setup.sh/.bat`, `run.sh/.bat`, works from any folder, Windows-safe output, pandas 2 or 3 | Not tied to one Mac | — |
| 16 | Old reviews/TODO moved to `docs/` | Top folder shows only what you use | `docs/` |
| 17 | Full audit + fixes: weekly stops, slow-breakdown SELL, missed-day gap refill, log file, fast-grower results, etc. | Correctness before relying on it | `docs/REVIEWS.md` §2 |
| 18 | **Compounders** sheet + **★ VERY IMPORTANT BUY** (15%+ revenue & profit growth in each of 3 quarters + weekly BUY/ADD) | Your 15–20% CAGR rule | `compounders.py`, config `compounders` |
| 19 | External review fixes: official holiday lists + self-repairing cache (phantom/missing days), STALE holdings, P/E, FY labels | Signals were being fed wrong price history | `docs/REVIEWS.md` §2.3 |
| 21 | **Corporate actions from NSE's own CSV** (bonus/split/rights/demerger) instead of guessing from the size of a fall; second-review fixes (no buys on unexplained moves anywhere, partial weeks, PEAD on the weekly stage) | Splits must never look like crashes, and crashes never like splits | `corp_actions.py`, folder `corporate_actions/` (refresh monthly), README §10 |
| 20 | Reviews 10–12 merged into one file | One place for open items and every fix | `docs/REVIEWS.md` |

**Update, 31 December 2026.** Run `bash run.sh backtest` or `run.bat backtest`
for an offline replay. [Inputs and interpretation](docs/BACKTEST.md) explain the
coverage limits. The ranked sheets share the weekly stage by default.

---

## 2. How the pieces fit

```
main.py  (run daily)
 ├─ nse_data_fetcher.py   downloads: daily price+delivery (bhav copy), Nifty 500 + all indices,
 │                        52-week high/low (Yahoo fallback), holidays (nse_holidays.json)
 ├─ data_cache.py         keeps ~2 years of raw prices per stock in data_cache/*.pkl
 ├─ calculations.py       per-stock daily indicators; split/bonus adjustment (in memory only)
 ├─ quarterly_results.py  checks NSE for new quarterly results (only for companies that are due)
 └─ excel_generator.py    builds Delivery_Report_YYYY-MM-DD.xlsx, calling:
       stage_analysis.py   → Signals, Holdings          (weekly stage, RS, BUY/SELL)
       sector_trends.py    → Sector Trends, Sector 52W Highs
       quarterly_results.py→ Results (+ Latest Result columns)
       fundamentals.py     → Quality columns (from fundamentals_drop/*.csv)
       pead.py             → PEAD
       compounders.py      → Compounders (second) + ★ VERY IMPORTANT BUY list
       action_plan.py      → Action Plan (first), Guide (last)
       (own code)          → Shortlist, Turnaround, Report, Daily Bands, Sector Analysis
```

**Your files (you edit these):**

| File | What | When |
|---|---|---|
| `holdings.csv` | your positions: `symbol,buy_price,qty,buy_date` | after every buy or sell |
| `tickers.txt` | the stock universe, one NSE symbol per line | adding, removing or renaming stocks |
| `fundamentals_drop/*.csv` | Kite Screener export (newest file is used) | once a quarter |
| `nse_holidays.json` | NSE trading holidays by year | every December |
| `config.json` | every threshold and switch (README §11); set `action_plan.risk_per_trade_inr` and `max_position_inr` to your capital | rarely |

**Generated (safe to delete, rebuilt automatically):** `data_cache/` (prices: the monthly
rebuild recreates it), `data_cache/quarterly_results.json` (`quarterly_results.py --backfill`),
`data_cache/index_closes.csv` (next run), `probe_output/`, `debug_xbrl/` (diagnostic output), `__pycache__/`.

---

## 2b. Moving to a new computer

1. Install Python 3.10+ (python.org; on Windows tick "Add Python to PATH").
2. Copy the folder. `data_cache/` is optional; it's large and gets rebuilt. Keep `holdings.csv`,
   `tickers.txt`, `config.json`, `nse_holidays.json`, `fundamentals_drop/` and `Stock_Information/`.
3. `bash setup.sh` (Windows: `setup.bat`), then `run monthly`, `run results`, `run doctor`.
4. Re-create the evening schedule (README §6.5 "Automating the daily run": cron or Task Scheduler).

Nothing depends on a particular user name, folder location or operating system. The report
opens in Excel, LibreOffice Calc, Numbers or Google Sheets.

## 3. Maintenance calendar

| When | Task | Command / where |
|---|---|---|
| **Every weekday evening** (after ~7 pm IST) | Run the report; glance at the health check | `.venv/bin/python3 main.py` |
| **Weekend** | Decide trades (README §6.1 daily checklist); update `holdings.csv` after trading | — |
| **Monthly** | Full price rebuild (catches drift and bad days) | `.venv/bin/python3 main.py --mode monthly` |
| **Monthly** | Health check | `.venv/bin/python3 doctor.py --online` |
| **Monthly** | Fresh NSE corporate-actions CSV into `corporate_actions/` (splits/bonuses after the old file's end are otherwise kept off the buy lists) | nseindia.com → Corporate Filings → Corporate Actions → Equity → Download |
| **After each results season** (mid-Feb, mid-May, mid-Aug, mid-Nov) | New Kite Screener export → `fundamentals_drop/`; then `quarterly_results.py --repair` | README "Fundamentals & Quality label" |
| **Every December** | Add next year's NSE holidays to `nse_holidays.json` | nseindia.com → Resources → Holidays |
| **When a stock goes STALE** | Check on nseindia.com: renamed → rename it, delisted → remove it | README "Adding / renaming stocks" |
| **Optional, once** | Put the folder under git so every change can be undone (§7) | — |

---

## 4. Troubleshooting by symptom

Run `doctor.py --online` first; most of these show up there with a suggested fix.

| Symptom | Likely cause | Fix |
|---|---|---|
| Report not created / old date | Run failed or wasn't run | Look at the end of `stock_screener.log`; re-run `main.py` |
| Log says **"DATA NOT CURRENT"** | NSE hadn't published today's file yet, or was unreachable | Re-run after 8 pm. The report is named by the date of its data, so it isn't mistaken for a fresh one |
| Log says "Re-fetching N trading day(s) missing from the cache" | A day failed to download on an earlier run | Nothing to do: it's being filled in automatically |
| Today's report file couldn't be replaced (Windows) | The old copy is open in Excel | It's saved as `..._HHMM.xlsx` instead; close Excel before the next run |
| `Signals` banner: **"Nifty 500 history UNAVAILABLE"**, no BUYs at all | Index download failed (NSE + Yahoo) | Re-run later. Check `data_cache/index_closes.csv` exists and has recent "Nifty 500" rows |
| Shortlist empty with red "RS UNAVAILABLE" | Same as above (strict rule fails closed by design) | Same |
| Many stocks **STALE** / old "As Of" | NSE didn't publish yet, or a holiday, or blocked | Run again after 7–8 pm; check `doctor.py --online` |
| One stock STALE for weeks | Renamed, delisted or suspended | Fix `tickers.txt` |
| A sheet is missing | That step crashed (the rest still builds) | Search the log for `skipped`; the line says which sheet and why |
| `pandas` / pickle warnings, slow start | Cache saved by a different pandas version | Harmless (falls back to the Excel copies). Fix: run `bash run.sh monthly` once on this machine. Python 3.11+ recommended |
| **Results** sheet empty / old quarters | NSE results feed changed, or cache missing | `quarterly_results.py EMCURE` to test; if it fails run `probe_nse_api.py` (§6) |
| One company has no result / N/A | Filing format not recognised | `quarterly_results.py --missing`, then `--debug SYMBOL` (§5c) |
| Quality column blank | No CSV in `fundamentals_drop/`, or Kite renamed a column | Re-export from Kite; check the columns listed in README match |
| Sector names look wrong | Kite sector names changed | `config.json` → `sector_merge` to fold duplicates, or `"sector_source": "metadata"` |
| Run takes much longer than usual | Results season (many filings) or NSE slow | Normal: results checks are capped at 400 companies per run |
| Didn't run for days or weeks | Nothing lost; the next run fills the gap | Run once; read the Action Plan's **CATCH-UP** section (README §6.3 "Forgot to run it for a while?"). Long gap: `run monthly`, then `run results` |
| Everything 403 from NSE | NSE anti-bot is blocking your network | Wait and retry; try another network; turn off any VPN |

---

## 5. Making common changes yourself

**a) Change a threshold.** Everything is in `config.json`, with a `_comment` in each block.
README §11 lists the useful ones. After editing, run `.venv/bin/python3 -c "import json;json.load(open('config.json'))"`;
no error means the JSON is valid. Then run `main.py`.

**b) Add, rename or remove a stock.** README "Adding / renaming stocks". For a holding, also update `holdings.csv`.

**c) A company's results aren't being read** (new XBRL label). This is the most likely thing to
need fixing as NSE formats evolve:
1. `.venv/bin/python3 quarterly_results.py --debug SYMBOL`
2. Look at "revenue/profit-like" names in the output, e.g. `in-capmkt:NetPremiumWritten`.
3. Open `quarterly_results.py` and find `TAGS = {`. Add the name without the prefix to the
   right list. The lists are tried in order, so put it at the end:
   ```python
   "revenue": [..., "NetPremiumWritten"],
   ```
4. `.venv/bin/python3 quarterly_results.py --repair`

**d) A company is renamed in Kite but not NSE** (Quality blank). In `config.json` → `fundamentals.aliases`:
`{"OURSYMBOL": "KITESYMBOL"}`.

**e) Turn a feature off** (all in `config.json`): `stage_analysis.enabled`, `sector_trends.enabled`,
`quarterly_results.enabled`, `fundamentals.enabled`, `pead.enabled`. The report still builds without them.

**f) Make WEAK fundamentals block buys:** `fundamentals.block_weak: true`.

---

## 6. External data sources (what to check if NSE changes something)

| Data | URL pattern | If it breaks |
|---|---|---|
| Daily prices + delivery | `archives.nseindia.com/products/content/sec_bhavdata_full_DDMMYYYY.csv` | Core data. If NSE moves it, the whole run shows 0 new records. Check NSE "All Reports" page for the new name |
| Nifty 500 + all indices | `nsearchives.nseindia.com/content/indices/ind_close_all_DDMMYYYY.csv` | Falls back to Yahoo `^CRSLDX` automatically |
| Quarterly results list | `www.nseindia.com/api/integrated-filing-results?index=equities&symbol=X&type=Integrated Filing- Financials` (warm-up: `/companies-listing/corporate-integrated-filing`) | Run `probe_nse_api.py`. It scans NSE's page scripts for the current `/api/` names and prints them. Update `LIST_URL` / `FIN_TYPE` at the top of `quarterly_results.py` |
| Result figures | the `xbrl` link in each list record | §5c |
| 52-week high/low | NSE quote API, else Yahoo chart API | Cosmetic; the report falls back to its own calculation |
| Fundamentals | your manual Kite Screener export | Re-export |

**History of breakages so far:** NSE's old results feeds (`corporates-financial-results`,
`results-comparision`) froze at the Dec-2024 quarter when SEBI moved companies to
"Integrated Filing". The NSE homepage returns 403 to scripts, so warm up on the
integrated-filing page instead. Some filings tag only year-to-date figures, or tag quarterly
numbers as year-to-date; `quarterly_results.summarize` handles both.

---

## 7. Safety net: undoing changes

Before editing any `.py` file, copy it (`cp quarterly_results.py quarterly_results.py.bak`).
Better, set up git once so every change can be undone:

```bash
cd ~/Desktop/Research_SM
git init && git add -A && git commit -m "Working version Dec 2026"
# later, after any change you want to keep:
git add -A && git commit -m "what I changed"
# undo uncommitted changes to one file:
git checkout -- quarterly_results.py
```

`.gitignore` already excludes the cache and the generated reports.

---

## 8. Known limitations / open items

1. **The buy signals are unproven.** About 16 months of history showed no edge, but the sample
   was dominated by one market phase (docs/REVIEWS.md §3). Paper-trade first (README §6.4), and ideally
   backfill 5+ years and re-test.
2. **The ranking indicators differ.** Stage is shared by default, while weighted averages and
   delivery filters are specific to individual rankings.
3. **8 stocks without quarterly results:** ABBOTINDIA, ICICIPRULI, BAYERCROP, MAHSCOOTER,
   GUJGASLTD, HEG and MCX (nothing on NSE's feed; check whether renamed or delisted) and
   NIVABUPA (format not yet recognised; use §5c).
4. **Speed:** the legacy per-stock calculations take ~15–20 CPU-minutes; that's normal.
5. **One-off items** in results (asset sales, write-offs) aren't separated out. Read the filing
   before acting on an extreme number.

---

## 9. Getting help from any AI assistant (or a person)

Paste these four things, and most problems can be diagnosed in one go:

1. Output of `.venv/bin/python3 doctor.py --online`
2. The last ~60 lines of `stock_screener.log` (`tail -60 stock_screener.log`)
3. What you expected vs what you saw (sheet name + stock + column)
4. The relevant file. Use §2 to find which module owns the sheet in question

**Prompt template:**

> I maintain an NSE stock screener (Python 3.11, pandas 3, openpyxl). HANDOVER.md and
> README.md describe it. Problem: <describe>. doctor.py output: <paste>. Log tail: <paste>.
> The relevant module is <file.py> (attached). Please give the smallest change that fixes it,
> as an exact before/after snippet, and tell me how to verify it.

Ask for **small, exact before/after edits**, keep a backup (§7), and run `doctor.py` afterwards.
