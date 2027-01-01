"""Offline, chronological study of the live weekly technical rules.

Input: local Excel price caches and index_closes.csv, or long CSVs.
No network, account, portfolio, or present-day fundamentals are used.
"""
import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

from calculations import StockCalculator
import stage_analysis as sa
import signal_research as research
from action_plan import position_limit


HERE = Path(__file__).resolve().parent
HORIZONS = (4, 13, 26)


def clean(frame, name, end, holidays):
    """The benchmark defines the sessions. Reject ambiguous daily closes."""
    df = frame.copy()
    df["date"] = pd.to_datetime(df["date"]).dt.normalize()
    df = df[(df.date <= end) & (df.date.dt.weekday < 5) & ~df.date.isin(holidays)]
    df = df.sort_values("date").reset_index(drop=True)
    if df.date.duplicated().any():
        raise ValueError(f"{name}: duplicate dates")
    df["close"] = pd.to_numeric(df.close, errors="coerce")
    if not (np.isfinite(df.close) & df.close.gt(0)).all():
        raise ValueError(f"{name}: missing or nonpositive prices")
    return df


def read_prices(cache, prices):
    if prices:
        raw = pd.read_csv(prices, dtype={"symbol": str}, keep_default_na=False)
        yield from raw.groupby("symbol", sort=True)
        return
    for file in sorted((cache / "excel").glob("*_historical.xlsx")):
        symbol = file.name.removesuffix("_historical.xlsx")
        if symbol != "NIFTY_50":
            yield symbol, pd.read_excel(file)


def replay(symbol, df, market, weeks, cfg, holidays, start, exits=None):
    """Replay trailing windows, never the latest stock grade or latest holding.

    Split adjustments after week t scale the whole prefix uniformly. Ratios,
    volume multiples and turnover are invariant. Undo the common price scale
    before rounding the entry limit on the signal date.
    """
    w = sa.to_weekly(df, market.date.iloc[-1], holidays)
    w = sa._classify(w[w.complete], cfg)
    rs, avg = sa._rs(w, weeks, cfg["rs_length"], cfg["rs_ma_length"])
    by_date = df.set_index("date")
    adv = (by_date.close * by_date.traded_quantity).rolling(20).median() / 1e7
    first = cfg["sma_weeks"] + cfg["slope_weeks"]
    events, eligible = [], []
    # The live classifier uses only trailing history. Skip stock weeks with
    # missing closes or a suspension inside the required lookback.
    aligned = sa.aligned_history(w, weeks, cfg)
    for i in range(first, len(w)):
        week = w.index[i]
        date = w.last_date.iat[i]
        if date < start or week not in weeks.index or weeks.at[week, "last_date"] != date:
            continue
        # Do not let missing RS or low liquidity suppress exits from existing positions.
        if exits is not None:
            stop = w.sma.iat[i] * (1 - cfg["trail_buffer_pct"] / 100)
            if w.close.iat[i] < stop or w.stage.iat[i] == 4:
                exits.setdefault(week, set()).add(symbol)
            elif w.stage.iat[i] != w.stage.iat[i-1] or w.cross_dn.iat[i]:
                action, _ = sa._signal_row(w.iloc[i], w.iloc[i-1], cfg, rs.iat[i], avg.iat[i])
                if action == "SELL":
                    exits.setdefault(week, set()).add(symbol)
        if not aligned.iat[i]:
            continue
        if not weeks.at[week, "stage"] or pd.isna(rs.iat[i]):
            continue
        if not adv.at[date] >= cfg["min_adv_crore"]:
            continue
        if by_date.at[date, "corp_action_unresolved"] == "Yes":
            continue
        eligible.append(week)
        if not (w.stage.iat[i] != w.stage.iat[i-1] or w.cross_up.iat[i] or w.cross_dn.iat[i]):
            continue
        row = w.iloc[i]
        signal, _ = sa._signal_row(row, w.iloc[i-1], cfg, rs.iat[i], avg.iat[i])
        if signal not in ("BUY", "ADD", "SELL"):
            continue
        scale = by_date.at[date, "adj_factor"]
        limit = sa.entry_limit(row.sma / scale, cfg["max_entry_ext_pct"]) * scale
        events.append(dict(symbol=symbol, week=week, signal_date=date, signal=signal,
                           market_stage=int(weeks.at[week, "stage"]), rs_pct=100*rs.iat[i],
                           volume_x=row.vol_x, volume_confirmed=row.vol_x >= cfg["vol_confirm_x"],
                           sma=row.sma, signal_close=row.close, limit=limit))
    return events, eligible


def schedule(weeks, sessions):
    """Trade at the next available benchmark close after each completed week."""
    positions = sessions.searchsorted(weeks.last_date, side="right")
    return pd.Series([sessions[i] if i < len(sessions) else pd.NaT for i in positions],
                     index=weeks.index, dtype="datetime64[ns]")


def net_return(gross, cost):
    return (1 + gross) * (1 - cost) / (1 + cost) - 1


def score(events, closes, benchmark, entries, eligible, cost):
    """Keep all triggers, including missed entries and insufficient future history."""
    e = pd.DataFrame(events).sort_values(["week", "symbol"]).reset_index(drop=True)
    e["entry"] = e.week.map(entries)
    e["entry_close"] = [closes.at[d, s] if pd.notna(d) else np.nan
                        for d, s in zip(e.entry, e.symbol)]
    e["status"] = np.select(
        [e.entry.isna(), e.entry_close.isna(), e.signal.eq("SELL"),
         e.signal_close.gt(e.limit), e.entry_close.gt(e.limit), e.entry_close.lt(e.sma)],
        ["pending", "missing entry", "exit study", "extended signal",
         "above limit", "below SMA"], default="filled")
    # Equal-weight return of all liquid, sufficiently seasoned stocks as of
    # the signal week. Keep exactly the same entry and exit dates as the event.
    pool = pd.DataFrame(False, index=entries.index, columns=closes.columns)
    for symbol, weeks in eligible.items():
        pool.loc[weeks, symbol] = True
    initial = closes.reindex(pd.DatetimeIndex(entries))
    initial.index = entries.index
    for h in HORIZONS:
        dates = entries.shift(-h)
        end = closes.reindex(pd.DatetimeIndex(dates))
        end.index = entries.index
        baseline = net_return(end / initial - 1, cost).where(pool)
        out = e.week.map(dates)
        final = np.array([closes.at[d, s] if pd.notna(d) else np.nan
                          for d, s in zip(out, e.symbol)])
        gross = final / e.entry_close - 1
        market = out.map(benchmark) / e.entry.map(benchmark) - 1
        # SELL describes what the stock did afterwards, not a short trade.
        net = gross.where(e.signal.eq("SELL"), net_return(gross, cost))
        e[f"exit_{h}w"] = out
        e[f"gross_{h}w_pct"] = 100 * gross
        e[f"net_{h}w_pct"] = 100 * net
        e[f"index_{h}w_pct"] = 100 * market
        e[f"excess_{h}w_pp"] = 100 * (net - market)
        e[f"pool_{h}w_pct"] = 100 * e.week.map(baseline.mean(axis=1))
        e[f"pool_count_{h}w"] = e.week.map(baseline.count(axis=1))
    return e


def summarize(events, groups=("signal",)):
    rows = []
    for key, g in events.groupby(list(groups)):
        for h in HORIZONS:
            valid = g.dropna(subset=[f"excess_{h}w_pp"])
            excess = valid[f"excess_{h}w_pp"]
            net = valid[f"net_{h}w_pct"]
            pool = valid[f"pool_{h}w_pct"]
            rows.append(dict(zip(groups, key if isinstance(key, tuple) else (key,)),
                             weeks=h, events=len(g), scored=len(valid),
                             pending=int(g[f"exit_{h}w"].isna().sum()),
                             missing=int(g[f"exit_{h}w"].notna().sum()) - len(valid),
                             mean_net_pct=net.mean(), mean_index_pct=valid[f"index_{h}w_pct"].mean(),
                             mean_excess_pp=excess.mean(), median_excess_pp=excess.median(),
                             beat_index_pct=100 * (excess > 0).mean(),
                             mean_vs_pool_pp=(net - pool).mean(),
                             worst_pct=net.min(), best_pct=net.max()))
    return pd.DataFrame(rows)


def portfolio(fills, closes, benchmark, entries, cost, hold=13):
    """Rotate one of H equal starting cash sleeves each week. Reinvest each
    sleeve's own proceeds. No leverage, no intraweek stops, no future filters.
    Mark gaps at the last close, and report every estimated exit explicitly.
    """
    dates = entries.dropna()
    if dates.empty:
        raise ValueError("No execution dates")
    days = benchmark.loc[dates.iloc[0]:].index
    equity = np.zeros(len(days))
    matched = np.zeros(len(days))
    turnover = np.zeros(len(days))
    estimated = 0
    baskets = fills.groupby("week").symbol.apply(list).to_dict()
    for slot in range(hold):
        capital = index_capital = 1 / hold
        slots = dates.iloc[slot::hold]
        first = days.get_loc(slots.iloc[0]) if len(slots) else len(days)
        equity[:first] += capital
        matched[:first] += index_capital
        for j, (week, day) in enumerate(slots.items()):
            left = days.get_loc(day)
            mature = j + 1 < len(slots)
            right = days.get_loc(slots.iloc[j+1]) if mature else len(days) - 1
            window = days[left:right+1]
            names = baskets.get(week, [])
            # The next sleeve cycle owns the shared rollover day.
            use = slice(left, right if mature else right + 1)
            count = use.stop - left
            if not names:
                equity[use] += capital
                matched[use] += index_capital
                continue
            prices = closes.loc[window, names]
            if mature:
                estimated += int(prices.iloc[-1].isna().sum())
            path = (prices.ffill() / prices.iloc[0]).mean(axis=1) * capital / (1 + cost)
            idx = benchmark.loc[window] / benchmark.at[day] * index_capital
            equity[use] += path.to_numpy()[:count]
            matched[use] += idx.to_numpy()[:count]
            turnover[left] += capital / (1 + cost)
            if mature:
                turnover[right] += path.iloc[-1]
                capital = path.iloc[-1] * (1 - cost)
                index_capital = idx.iloc[-1]
    nav = pd.DataFrame(dict(strategy=equity, matched_index=matched,
                            buy_hold_index=benchmark.loc[days]/benchmark.at[days[0]],
                            traded_value=turnover), index=days)
    nav.index.name = "date"
    for k in ("strategy", "matched_index", "buy_hold_index"):
        nav[k+"_drawdown_pct"] = 100 * (nav[k]/nav[k].cummax().clip(lower=1) - 1)
    return nav, estimated


def weekly_positions(scored, exits, closes, benchmark, entries, cost, slots, priority=None):
    """One position per symbol, next-session close, with a pre-set buy ceiling.
    Select orders using only information available on the decision day.
    Unlike the fixed-horizon study this cannot reject a gap down at the fill.
    """
    orders = scored[scored.signal.isin(["BUY", "ADD"]) & scored.signal_close.le(scored.limit)]
    # Both experiments share fills, sizing and exits. Only the ordering of
    # candidates competing for a slot changes. Never sort on an outcome.
    if priority is not None:
        orders = orders.assign(points=priority.reindex(orders.index))
        if orders.points.isna().any():
            raise ValueError("Missing research score for a weekly order")
        orders = orders.sort_values(["week", "points", "rs_pct", "symbol"],
                                    ascending=[True, False, False, True])
    else:
        orders = orders.sort_values(["week", "rs_pct", "symbol"], ascending=[True, False, True])
    baskets = {w: list(g.itertuples()) for w, g in orders.groupby("week")}
    decision = {date: week for week, date in entries.dropna().items()}
    cash, positions, pending, trades, history = 1., {}, set(), [], []
    marks = closes.ffill()
    for day in benchmark.loc[min(decision):].index:
        week = decision.get(day)
        if week is not None:
            pending.update(exits.get(week, set()).intersection(positions))
        turnover = 0.
        for symbol in sorted(pending.copy()):
            price = closes.at[day, symbol]
            if pd.isna(price):
                continue
            trade = positions.pop(symbol)
            pending.remove(symbol)
            proceeds = trade["units"] * price
            turnover += proceeds
            cash += proceeds * (1 - cost)
            trade.update(exit_date=day, exit_close=price, status="closed",
                         net_pct=100 * (proceeds * (1 - cost) / trade["capital"] - 1),
                         index_pct=100 * (benchmark.at[day] / benchmark.at[trade["entry"]] - 1))
        free = slots - len(positions)
        if week is not None and free > 0:
            budget = cash / free
            # Reserve before checking fills. Do not promote other names
            # based on the execution day's close.
            choices = [r for r in baskets.get(week, []) if r.symbol not in positions][:free]
            for order in choices:
                price = closes.at[day, order.symbol]
                if pd.isna(price) or price > order.limit or budget <= 0:
                    continue
                units = budget / ((1 + cost) * price)
                turnover += units * price
                cash -= budget
                trade = dict(symbol=order.symbol, signal=order.signal, decision=order.signal_date,
                             entry=day, entry_close=price, capital=budget, units=units,
                             below_line=bool(price < order.sma), status="open")
                trades.append(trade)
                positions[order.symbol] = trade
        invested = sum(t["units"] * marks.at[day, sym] for sym, t in positions.items())
        history.append((day, cash + invested, cash, turnover, len(positions), len(pending)))
    nav = pd.DataFrame(history, columns=["date", "nav", "cash", "traded_value", "held", "pending_exits"])
    nav["drawdown_pct"] = 100 * (nav.nav / nav.nav.cummax().clip(lower=1) - 1)
    # Apply yesterday's invested fraction to today's benchmark move. The
    # comparison carries the same cash weight, with no index trading costs.
    exposure = (1 - nav.cash / nav.nav).shift(1, fill_value=0.)
    changes = benchmark.reindex(nav.date).reset_index(drop=True).pct_change(fill_method=None)
    nav["matched_index"] = (1 + exposure * changes.fillna(0.)).cumprod()
    nav["matched_drawdown_pct"] = 100 * (nav.matched_index / nav.matched_index.cummax() - 1)
    columns = ["symbol", "signal", "decision", "entry", "entry_close", "capital",
               "units", "below_line", "status", "exit_date", "exit_close", "net_pct", "index_pct"]
    return nav, pd.DataFrame(trades, columns=columns)


def run(args):
    config = json.loads((HERE / "config.json").read_text(encoding="utf-8"))
    cfg = sa._cfg(config)
    if cfg["rs_timeframe"].upper() != "W" or not cfg["enabled"]:
        raise ValueError("This replay requires enabled weekly stage analysis and weekly RS")
    if not 0 <= args.cost_bps < 10000:
        raise ValueError("Invalid one-way cost in basis points")
    if args.slots is None:
        args.slots = position_limit(config)
    if args.slots < 1:
        raise ValueError("Need at least one position slot")
    cost = args.cost_bps / 10000
    start = pd.Timestamp(args.start) if args.start else pd.Timestamp.min
    end = pd.Timestamp(args.end) if args.end else pd.Timestamp.max
    if start >= end:
        raise ValueError("Start must precede end")
    hol = json.loads((HERE / "nse_holidays.json").read_text(encoding="utf-8"))
    holidays = {pd.Timestamp(d) for k, dates in hol.items() if k.isdigit() for d in dates}
    market = pd.read_csv(args.benchmark or args.cache / "index_closes.csv")
    if "index" in market:
        market = market[market["index"].str.strip().str.lower() == cfg["benchmark_name"].lower()]
    market = clean(market, "benchmark", end, holidays)
    if market.empty:
        raise ValueError("No matching index history. Supply --benchmark with daily date,close.")
    sessions = pd.DatetimeIndex(market.date)
    benchmark = market.set_index("date").close
    weeks = sa.to_weekly(market, sessions[-1], holidays)
    weeks = sa._classify(weeks[weeks.complete], cfg)
    if len(weeks) < cfg["sma_weeks"] + cfg["slope_weeks"] + 1:
        raise ValueError("Not enough completed benchmark weeks")
    if weeks.index.to_series().diff().gt(pd.Timedelta(days=7)).any():
        raise ValueError("Whole weeks missing in benchmark history")
    orders = schedule(weeks, sessions)
    calc = StockCalculator(config)
    prices, eligible, events, audit, exits = {}, {}, [], [], {}
    volumes, deliveries, peer_prices = {}, {}, {}
    study = research.settings(config)["enabled"] and not args.no_research
    for symbol, raw in read_prices(args.cache, args.prices):
        if not str(symbol).strip():
            raise ValueError("Blank stock symbol")
        df = clean(raw, symbol, end, holidays)
        outside = int((~df.date.isin(sessions)).sum())
        df = df[df.date.isin(sessions)].reset_index(drop=True)
        if df.empty:
            audit.append(dict(symbol=symbol, sessions=0, outside_index=outside))
            continue
        df["traded_quantity"] = pd.to_numeric(df.traded_quantity, errors="coerce")
        if "delivery_quantity" in df:
            df["delivery_quantity"] = pd.to_numeric(df.delivery_quantity, errors="coerce")
        if args.adjusted:
            df["adj_factor"] = 1.
            df["corp_action_unresolved"] = "No"
        else:
            df = calc.apply_corporate_actions(df, symbol)
        triggers, pool = replay(symbol, df, market, weeks, cfg, holidays, start, exits)
        daily = df.set_index("date")
        prices[symbol] = daily.close
        if study:
            peer_prices[symbol] = daily.close.where(daily.corp_action_unresolved.ne("Yes"))
            volumes[symbol] = daily.traded_quantity
            if "delivery_quantity" in daily:
                deliveries[symbol] = daily.delivery_quantity
        eligible[symbol] = pool
        events.extend(triggers)
        audit.append(dict(symbol=symbol, sessions=len(df), outside_index=outside,
                          first=df.date.iloc[0], last=df.date.iloc[-1],
                          possible_discontinuities=int(df.close.pct_change().abs().gt(.30).sum()),
                          eligible_weeks=len(pool), signals=len(triggers)))
    if not prices or not events:
        raise ValueError("No weekly triggers. Check prices, benchmark dates and liquidity coverage.")
    closes = pd.DataFrame(prices, index=sessions)
    scored = score(events, closes, benchmark, orders, eligible, cost)
    scored["year"] = scored.signal_date.dt.year
    filled = scored[scored.status == "filled"]
    valid_weeks = weeks.last_date.ge(start) & weeks.stage.gt(0)
    nav, estimated = portfolio(filled, closes, benchmark, orders[valid_weeks], cost)
    positions, trades = weekly_positions(scored, exits, closes, benchmark,
                                         orders[valid_weeks], cost, args.slots)
    out = args.output
    out.mkdir(exist_ok=True, parents=True)
    if study:
        v = pd.DataFrame(volumes, index=sessions)
        d = pd.DataFrame(deliveries, index=sessions, columns=closes.columns, dtype=float)
        study_closes = pd.DataFrame(peer_prices, index=sessions)
        points = research.run_study(scored, study_closes, v, d, benchmark, config, args, HORIZONS)
        ranked_nav, ranked_trades = weekly_positions(
            scored, exits, closes, benchmark, orders[valid_weeks], cost, args.slots, priority=points)
        ranked_nav.to_csv(out / "research_portfolio.csv", index=False, float_format="%.8f")
        ranked_trades.to_csv(out / "research_trades.csv", index=False, float_format="%.8f")
        comparison = {
            "slots": args.slots,
            "baseline_return_pct": 100*(positions.nav.iat[-1] - 1),
            "ranked_return_pct": 100*(ranked_nav.nav.iat[-1] - 1),
            "ranked_minus_baseline_pp": 100*(ranked_nav.nav.iat[-1] - positions.nav.iat[-1]),
            "baseline_drawdown_pct": positions.drawdown_pct.min(),
            "ranked_drawdown_pct": ranked_nav.drawdown_pct.min(),
            "baseline_entries": len(trades), "ranked_entries": len(ranked_trades),
            "ranked_open": int(ranked_nav.held.iat[-1]),
            "ranked_mean_exposure_pct": 100*(1 - ranked_nav.cash/ranked_nav.nav).mean(),
        }
        (out / "research_portfolio.json").write_text(
            json.dumps(comparison, allow_nan=False, indent=2), encoding="utf-8")
        print(f"Ranked portfolio vs RS: {comparison['ranked_minus_baseline_pp']:+.2f} pp cumulative")
    for filename, data in [
        ("coverage", pd.DataFrame(audit)), ("events", scored),
        ("all_triggers", summarize(scored)), ("entries", summarize(filled)),
        ("by_market_stage", summarize(filled, ("signal", "market_stage"))),
        ("by_volume", summarize(filled, ("signal", "volume_confirmed"))),
        ("by_year", summarize(filled, ("year", "signal"))),
        ("portfolio", nav.reset_index()), ("weekly_portfolio", positions),
        ("weekly_trades", trades)
    ]:
        data.to_csv(out / (filename + ".csv"), index=False, float_format="%.8f")
    report = dict(first_day=str(sessions[0].date()), last_day=str(sessions[-1].date()),
                  signal_start=str(nav.index[0].date()), sessions=len(sessions), symbols=len(prices),
                  universe="supplied symbols, no historical index membership",
                  unadjusted_input=not args.adjusted, benchmark=cfg["benchmark_name"],
                  settings={k: v for k, v in cfg.items() if not k.startswith("_")},
                  one_way_cost_bps=args.cost_bps,
                  weekly_exit_strategy=dict(slots=args.slots, entries=len(trades),
                                            still_open=int(positions.held.iloc[-1]),
                                            return_pct=100 * (positions.nav.iloc[-1] - 1),
                                            max_drawdown_pct=positions.drawdown_pct.min(),
                                            matched_return_pct=100*(positions.matched_index.iloc[-1] - 1),
                                            matched_drawdown_pct=positions.matched_drawdown_pct.min(),
                                            mean_exposure_pct=100*(1-positions.cash/positions.nav).mean()),
                  status_counts=scored.status.value_counts().to_dict(),
                  estimated_exits=estimated,
                  traded_value_over_mean_nav=float(nav.traded_value.sum()/nav.strategy.mean()),
                  performance={k: {"return_pct": 100*(nav[k].iloc[-1]-1),
                                   "max_drawdown_pct": nav[k+"_drawdown_pct"].min()}
                               for k in ("strategy", "matched_index", "buy_hold_index")})
    (out / "summary.json").write_text(json.dumps(report, indent=2, allow_nan=False), encoding="utf-8")
    print(summarize(filled).round(2).to_string(index=False))
    print(f"Saved {len(scored)} triggers and {len(filled)} in-zone observations to {out}")
    print(f"Weekly exit portfolio: {len(trades)} entries, "
          f"{report['weekly_exit_strategy']['return_pct']:+.2f}% cumulative vs "
          f"{report['weekly_exit_strategy']['matched_return_pct']:+.2f}% exposure-matched index")
    print(f"Estimated exits using carried marks: {estimated}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache", type=Path, default=HERE / "data_cache")
    parser.add_argument("--prices", type=Path, help="CSV with symbol,date,close,traded_quantity")
    parser.add_argument("--benchmark", type=Path, help="CSV with date,close and optional index")
    parser.add_argument("--sectors", type=Path, help="CSV with symbol,known_from,sector")
    parser.add_argument("--filings", type=Path, help="Quarterly cache JSON or dated filing CSV")
    parser.add_argument("--split", help="Optional first date of the later comparison period")
    parser.add_argument("--no-research", action="store_true", help="Run only the technical baseline")
    parser.add_argument("--adjusted", action="store_true", help="Prices and volumes already split adjusted")
    parser.add_argument("--slots", type=int, help="Override action_plan.max_positions for this simulation")
    parser.add_argument("--cost-bps", type=float, default=10., help="Illustrative cost per side")
    parser.add_argument("--start", help="Earliest signal date (earlier rows warm up the indicators)")
    parser.add_argument("--end", help="Last allowed observation, inclusive")
    parser.add_argument("--output", type=Path, default=HERE / "backtest_output")
    try:
        run(parser.parse_args())
    except (OSError, ValueError, KeyError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
