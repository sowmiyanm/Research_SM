# Weekly signal backtest

Use this offline study to check whether the technical triggers add information beyond the Nifty 500. It reads local data only. It does not log in to Kite, place orders, read your holdings, change the cache or generate a new daily report.

The configured `action_plan.max_positions` (default 12) is a simulation assumption only.
It does not restrict the live stock discovery lists or imply recommended portfolio size.

## Run it

After setup and a successful historical download, run `run.bat backtest` on Windows or `bash run.sh backtest` on Linux and macOS. Results go to `backtest_output/`. A repeat run replaces files there. Use a separate output directory to compare assumptions.

With the project's Python environment activated, these examples work on all platforms.

```sh
python backtest.py --help
python backtest.py --cache data_cache --output backtest_output/cache
python backtest.py --prices prices.csv --benchmark nifty500.csv --adjusted --start 2015-01-01 --end 2026-08-14 --output backtest_output/history
python backtest.py --prices prices.csv --benchmark nifty500.csv --adjusted --start 2015-01-01 --end 2026-08-14 --cost-bps 25 --slots 25 --output backtest_output/higher_cost
python -m unittest discover -v
```

### Inputs

- The default stock input is every `data_cache/excel/*_historical.xlsx` except NIFTY_50. It uses the symbol in the filename. A fresh clone does not contain this ignored cache. Review `coverage.csv` for old or renamed symbols left in the folder.
- Alternatively, `--prices` takes one CSV with `symbol,date,close,traded_quantity`. Use one record per symbol and session, YYYY-MM-DD dates, rupees and share counts. Supply at least 35 complete weeks, preferably more for warm-up.
- Raw prices use the project's `corporate_actions/` files and overrides. Update them first. Use `--adjusted` **only** for split-adjusted prices and compatible volumes. It bypasses the raw corporate-action corrections and unresolved-move check. Review prices around demergers, rights and large jumps in either mode.
- The benchmark defaults to `data_cache/index_closes.csv`. Supply `--benchmark` for another CSV with `date,close` and optional `index`. If the index column exists, the name must match the configured benchmark. Use the same session calendar as the stocks. Check for missing trading dates first. A missing entire benchmark week fails the run, but a single missing day can still shift a fill.
- `--start` selects the first permitted signal date. Earlier rows still warm up the indicators. `--end` is the inclusive final data cutoff. The benchmark determines trading dates after weekends and holidays in `nse_holidays.json` are excluded. The calendar is incomplete for older years. A historical week followed by a later week uses its last observed session.

## What the replay tests

The weekly classifier, relative strength (RS), signal rules, history check and entry limit are shared with `stage_analysis.py`. The replay requires weekly analysis and weekly RS. The default rules use a 30-week simple moving average (SMA), four-week slope, positive 30-week RS, and a median daily turnover of at least ₹3 crore over the last 20 observations. A gap in the required series of weekly closes blocks new entries. Stock and index must agree on the last session of each week in the window. A missing day within a week can still affect volume and liquidity.

**BUY** means a new transition into an advancing Stage 2 within the allowed extension. **ADD** means a reclaim of the rising average after a pullback. **SELL** is a weekly breakdown. Volume and market stage are recorded as research categories. The study excludes today's holdings, sector rankings, Kite grades, delivery screens and quarterly results. Reusing current values on historical dates would introduce hindsight. An exact replay of the Action Plan requires dated snapshots of those inputs and holdings.

The study uses two different ways of evaluating the same decisions.

### 1. How did each signal perform?

- Observe the close of the next benchmark session after the signal. Compare it to the close 4, 13 and 26 weekly execution dates later. Stock and index use identical dates. A missing entry or exit stays missing. A horizon past the cutoff stays pending.
- `all_triggers.csv` includes raw BUY, ADD and SELL events, including cases that left the buy zone. SELL measures the stock's subsequent gross return. A positive SELL return is a subsequent rise in the stock.
- `entries.csv` restricts BUY and ADD to signals at or below the buy limit with a next close between the completed SMA and that limit (default 8% above the SMA). This is a **conditional study**. Using the next closing price to decide which stocks qualified at that same price makes this an optimistic execution assumption. Its 13-week rotating portfolio in `portfolio.csv` is a diagnostic.
- For long entries, net return is `(exit / entry) × (1 − cost) / (1 + cost) − 1`. Default cost is 10 basis points per side (0.10%), an illustrative assumption. Index returns are cost-free. Excess in percentage points is the difference between the two returns. The hit rate is the fraction with positive excess. The comparison pool gives equal weight to all stocks passing the history, turnover and data checks that week with usable endpoint prices, charging the same stock costs.
- The diagnostic portfolio rotates 13 equal starting cash allocations. Each invests in that week's qualifying stocks at equal weights and rolls its own proceeds 13 weeks later. Unused cash earns zero. Its matched index follows the same investment dates. It carries the latest available mark through data gaps and counts unavailable exit quotes as estimated exits.

### 2. What happened when exits and limited capital mattered?

`weekly_portfolio.csv` and `weekly_trades.csv` implement a separate long-only portfolio. The default maximum is 25 concurrent positions. These are research assumptions, separate from the workbook's stop-based quantity calculation.

1. On a completed close, rank BUY and ADD candidates inside the ceiling by descending RS, breaking ties by symbol. Skip held stocks. ADD opens a new position only for an unheld stock. Never average up.
2. After processing exits, split cash equally across available slots. Reserve the top candidates before checking entry prices. Use fractional shares at the next session close subject to the preset ceiling. A gap below the SMA can fill (`below_line`). An unfilled slot stays in cash. The simulation assumes exit proceeds can be reused at the same close.
3. Exit on a weekly SELL, Stage 4 or a weekly close below the completed SMA minus the configured buffer (default 2%). Use the next session close and retry missing exit quotes on later sessions. There are no intraday stops. Mark open positions to the last available price without charging a hypothetical final sale.
4. The exposure-matched index earns the daily benchmark return times the previous close's invested fraction. Compare this with the fully invested price index in `portfolio.csv`. Matching exposure does not match risk. Both comparisons assume zero interest on cash.

## Reading the output

| File | Use |
|---|---|
| `summary.json` | Settings, sessions, status counts, portfolio returns, drawdowns and estimated exits. The weekly model is under `weekly_exit_strategy`. The rotating model is under `performance`. |
| `coverage.csv` | Check usable weeks, dates outside the benchmark and absolute close-to-close jumps above 30%. A jump is a review flag, not automatic proof of a data error. |
| `events.csv` | Every technical trigger, dates, prices, status, forward returns and benchmark comparisons. Prices can be on an adjusted scale. |
| `all_triggers.csv`, `entries.csv` | Raw signal and conditional summaries. Check scored, missing and pending counts together. |
| `by_year.csv`, `by_volume.csv`, `by_market_stage.csv` | Conditional summaries by signal year, volume confirmation and benchmark stage. Small groups are exploratory. |
| `weekly_trades.csv`, `weekly_portfolio.csv` | Position ledger and daily portfolio values for the weekly exit model. |
| `portfolio.csv` | Daily values for the 13-week rotating study and the fully invested price index. |

## Research limits

The supplied symbols determine the universe. Using a current list can omit delisted companies and overstate returns. Overlapping observations share market moves and individual stocks can recur. A few large winners can dominate the average. Inspect the median, hit rate, years, turnover and drawdown before interpreting the mean. Results exclude dividends, taxes, market impact, cash yield and costs beyond the stated assumptions. Check stability at higher costs. Preserve a separate test period and use historical membership and delisting outcomes before treating any filter as validated.

## Reference run inputs, 31 December 2026

These historical snapshots are separate from the default local cache. The examples below document the reference run. They are not downloaded by the program. Follow each data provider's terms. No raw market files or generated results are added to the repository.

- **Repository archive.** The [archived Excel files](https://github.com/sowmiyanm/Research_SM/tree/dbddf27ee73de77a662a27a8df06a5b18280a8c1/data_cache/excel) cover 572 symbols from 19 August 2024 to 14 August 2026. Concatenate the four input columns, using the filename for the symbol. Three missing sessions were supplemented in a research copy using only matching EQ rows from the [first](https://github.com/CGK0101/Smart-Money-Screener/tree/e45267437b955338ece220f305f4e9da472e3955/data/bhav) and [second](https://github.com/ps3sep1995-collab/nse-data-store/tree/da872b5d86821d259a184478bd094ba69767d08c/data) daily archives. Dates and added row counts were 20 March 2026 (562), 30 March (563) and 5 June (553). Use CLOSE_PRICE and TTL_TRD_QNTY. Use the Nifty 500 [price series](https://github.com/ameetst/code/blob/d8ec6757ebbd864d0eecfbaed0d08f962d687ec3/momentum/ETFs/ets/data/index_prices/NIFTY_500.csv) for that range, cross-checked against [a second series](https://github.com/ankit-srivastava-vertex/Analysis/blob/8a9f9452bf7183451ad79f0890306c12449b7146/data/nse_index_history/nifty_500.csv). Run without `--adjusted`.
- **Longer sample.** Strip blank and comment lines from [tickers.txt](https://github.com/sowmiyanm/Research_SM/blob/e114f26ba0e538b9d20346bc532080c553ca352c/tickers.txt), sort the 1,032 symbols and select every fifth starting at the first (207 selected). Use [Aswin V's historical data](https://github.com/aswinv90/indian-market-historical-data/tree/0ab89685b0fec019dde1132f040367679d5bb88b/data) for personal, non-commercial research under its [license](https://github.com/aswinv90/indian-market-historical-data/blob/0ab89685b0fec019dde1132f040367679d5bb88b/LICENSE). Map NSE symbol files' Close and Volume to close and traded_quantity and use INDICES/NIFTY_500 Close. Start input in January 2014 for warm-up. Add only the missing index dates from the price series above (2019-02-13, 2019-03-29, 2021-01-01, 2022-12-26, 2024-01-01, 2024-02-19, 2025-01-01, 2026-01-01). Missing equity sessions remain missing, which reduces later eligibility. Use the history command above. Both samples end on 14 August 2026 and overlap.
