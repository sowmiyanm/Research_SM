"""Point-in-time evidence for weekly candidates. No order or account access."""
from itertools import combinations
from pathlib import Path
import json

import numpy as np
import pandas as pd

import quarterly_results as qr


FACTORS = ("acceleration", "accumulation", "leadership")
DEFAULTS = dict(enabled=True, max_quarter_age_days=185, delivery_multiple=1.25,
                min_peer_count=4, min_peer_breadth_pct=60, save_snapshots=True)


def settings(config):
    cfg = {**DEFAULTS, **config.get("signal_research", {})}
    if (cfg["min_peer_count"] < 1 or cfg["delivery_multiple"] <= 0
            or not 0 <= cfg["min_peer_breadth_pct"] <= 100 or cfg["max_quarter_age_days"] < 1):
        raise ValueError("Invalid signal_research thresholds")
    return {k: cfg[k] for k in DEFAULTS}


def read_filings(path):
    """Load local NSE cache or one version per CSV row, in local exchange time."""
    path = Path(path)
    if path.suffix.lower() == ".json":
        cache = json.loads(path.read_text(encoding="utf-8"))
        if not all(isinstance(cache.get(k), dict) for k in ("tickers", "figures")):
            raise ValueError("Invalid quarterly cache")
        return cache
    df = pd.read_csv(path, dtype={"symbol": str}, keep_default_na=False)
    df["symbol"] = df.symbol.str.strip()
    df["qe"] = pd.to_datetime(df.qe, format="%Y-%m-%d")
    df["bc"] = pd.to_datetime(df.bc, format="ISO8601")
    if (df.bc.dt.tz is not None or df.symbol.eq("").any() or df.bc.isna().any()
            or not df.qe.dt.is_quarter_end.all() or (df.qe >= df.bc.dt.normalize()).any()
            or not df.basis.isin(["C", "S"]).all()
            or df.duplicated(["symbol", "qe", "basis", "bc"]).any()):
        raise ValueError("Invalid filing dates, basis, symbol or duplicate revision")
    for name in ("revenue", "pat"):
        df[name] = pd.to_numeric(df[name].replace("", np.nan), errors="raise")
        if np.isinf(df[name]).any():
            raise ValueError("Nonfinite filing amount")
    cache = {"tickers": {}, "figures": {}}
    for i, row in enumerate(df.itertuples()):
        f = dict(qe=row.qe.date().isoformat(), bc=row.bc.isoformat(),
                 basis=row.basis, xbrl=str(i))
        cache["tickers"].setdefault(row.symbol, {"filings": []})["filings"].append(f)
        cache["figures"][str(i)] = {k: getattr(row, k) for k in ("revenue", "pat")
                                    if pd.notna(getattr(row, k))}
    return cache


def read_sectors(path):
    # A blank sector explicitly removes a mapping from that point forward.
    df = pd.read_csv(path, dtype=str, keep_default_na=False)
    df["known_from"] = pd.to_datetime(df.known_from, format="%Y-%m-%d")
    for key in ("symbol", "sector"):
        df[key] = df[key].str.strip()
    if (df.known_from.isna().any() or df.symbol.eq("").any()
            or df.duplicated(["symbol", "known_from"]).any()):
        raise ValueError("Invalid or ambiguous sector mapping")
    return df.sort_values("known_from")


def sectors_at(history, day):
    if history is None:
        return {}
    old = history[history.known_from <= day].sort_values("known_from")
    return dict(zip(old.symbol, old.sector))


def growth(m, day, cfg, threshold):
    """Positive YoY growth in both measures, accelerating on the same basis."""
    if not m:
        return dict(acceleration=None, filing_note="No earlier filing")
    out = dict(quarter=m["qe"], basis=m["basis"], filed=m["result_dt"].isoformat(),
               rev_yoy=m["rev_yoy"], pat_yoy=m["pat_yoy"], acceleration=None)
    if (day - pd.Timestamp(m["qe"])).days > cfg["max_quarter_age_days"]:
        return dict(out, filing_note="Stale quarter")
    if any(pd.isna(m[k]) for k in ("rev_yoy", "pat_yoy", "prev_rev_yoy", "prev_pat_yoy")):
        return dict(out, filing_note="Missing comparison or nonpositive base")
    rev = m["rev_yoy"] - m["prev_rev_yoy"]
    pat = m["pat_yoy"] - m["prev_pat_yoy"]
    passed = min(m["rev_yoy"], m["pat_yoy"]) > 0 and rev > 1e-9 and pat > threshold + 1e-9
    return dict(out, rev_delta_pp=rev, pat_delta_pp=pat, acceleration=passed, filing_note="")


def delivery_window(close, volume, delivery, cfg):
    """Five recent sessions vs the prior 20. No substitution for missing delivery."""
    if (len(close) != 25 or not np.isfinite([close, volume, delivery]).all()
            or (close <= 0).any() or (volume <= 0).any()
            or (delivery < 0).any() or (delivery > volume * (1 + 1e-8)).any()
            or delivery[:-5].sum() == 0 or delivery[-5:].sum() == 0):
        return dict(accumulation=None)
    dx = delivery[-5:].mean() / delivery[:-5].mean()
    vx = volume[-5:].mean() / volume[:-5].mean()
    # Share of recent delivered quantity on positive close-to-close days.
    up = 100 * delivery[-5:][np.diff(close[-6:]) > 0].sum() / delivery[-5:].sum()
    gain = 100 * (close[-1] / close[-6] - 1)
    passed = dx >= cfg["delivery_multiple"] and vx >= 1 and up > 50 and gain > 0
    return dict(accumulation=passed, delivery_x=dx, volume_5d_x=vx,
                up_delivery_pct=up, price_5d_pct=gain)


def peer_strength(symbol, sector, groups, cfg):
    # Exclude the stock itself so a solitary breakout cannot lift its own grade.
    group = groups.get(sector, {})
    peers = [p for name, p in group.items() if name != symbol]
    out = dict(sector=sector, peers=len(peers), leadership=None)
    if len(peers) < cfg["min_peer_count"]:
        return out
    excess, above = np.array(peers).T
    median, breadth = float(np.median(excess)), 100 * above.mean()
    return dict(out, peer_excess_pp=median, breadth_pct=breadth,
                leadership=median > 0 and breadth >= cfg["min_peer_breadth_pct"])


def peer_groups(closes, benchmark, membership):
    """Peer median 63-session excess and breadth above a 50-session SMA."""
    if len(benchmark) < 64 or not membership:
        return {}
    b = benchmark.to_numpy(dtype=float)
    if not np.isfinite(b).all() or (b <= 0).any():
        return {}
    px = closes.to_numpy(dtype=float)
    valid = np.isfinite(px).all(axis=0) & (px > 0).all(axis=0)
    groups = {}
    for symbol, series in zip(closes.columns[valid], px[:, valid].T):
        sector = membership.get(symbol, "")
        if sector and sector.upper() not in ("N/A", "UNKNOWN", "UNCLASSIFIED", "-"):
            excess = 100 * (series[-1] / series[0] - b[-1] / b[0])
            groups.setdefault(sector, {})[symbol] = (excess, series[-1] > series[-50:].mean())
    return groups


def rank(frame, factors=FACTORS):
    """Ranks within signal type and decision day. Unknown checks earn no points."""
    out = frame.copy()
    checks = out[list(factors)]
    out["points"] = checks.eq(True).sum(axis=1)
    out["known"] = checks.notna().sum(axis=1)
    keys = ["signal_date", "signal"]
    order = out.sort_values(keys + ["points", "rs_pct", "symbol"],
                            ascending=[True, True, False, False, True])
    out["rank"] = order.groupby(keys).cumcount() + 1
    return out


def evaluate(candidates, closes, volumes, deliveries, benchmark, filings, sectors, config):
    """Shared live and historical calculation. All matrices use benchmark sessions."""
    if candidates.empty:
        return candidates.copy()
    cfg = settings(config)
    threshold = qr._cfg(config)["accel_pp"]
    evidence = []
    for day, rows in candidates.groupby("signal_date"):
        pos = benchmark.index.get_loc(day) + 1
        window = slice(max(0, pos - 64), pos)
        membership = sectors_at(sectors, day)
        groups = peer_groups(closes.iloc[window], benchmark.iloc[window], membership)
        metrics = qr.summarize(rows.symbol.unique(), config, as_of=day, cache=filings) if filings else {}
        for index, sym in rows.symbol.items():
            recent = slice(max(0, pos - 25), pos)
            flow = delivery_window(*(a[sym].iloc[recent].to_numpy(dtype=float)
                                     for a in (closes, volumes, deliveries)), cfg)
            result = growth(metrics.get(sym), day, cfg, threshold)
            peers = peer_strength(sym, membership.get(sym, ""), groups, cfg)
            evidence.append(dict(row_id=index, **result, **flow, **peers))
    values = pd.DataFrame(evidence).set_index("row_id")
    return rank(candidates.join(values))


def candidates_for_study(scored):
    # Preselect using only information known on the signal date. An ADD
    # already above its allowed ceiling is not an order candidate.
    mask = scored.signal.isin(("BUY", "ADD")) & scored.signal_close.le(scored.limit)
    return scored.loc[mask, ["symbol", "signal_date", "signal", "rs_pct",
                             "sma", "limit", "signal_close"]].copy()


def with_outcomes(ranked, scored, horizons):
    """Keep momentum ranks fixed before reading even the next closing price."""
    result = ranked.join(scored[["entry", "entry_close"]])
    result["order"] = np.select(
        [result.entry.isna(), result.entry_close.isna(), result.entry_close.gt(result.limit)],
        ["pending", "missing", "unfilled"], default="filled")
    for h in horizons:
        key = f"{h}w"
        result["exit_" + key] = scored["exit_" + key]
        result["excess_" + key + "_pp"] = scored[f"excess_{key}_pp"].where(
            result.order.eq("filled"), np.nan).mask(
            result.order.eq("unfilled") & result["exit_" + key].notna(), 0.)
    return result


def comparisons(events, horizons, split=None):
    """Complete-case comparisons per subset. Compare one order against RS in
    exactly the same week and pool, never promote an alternative after a miss.
    """
    tests, choices = [], []
    for signal, data in events.groupby("signal"):
        for size in range(1, len(FACTORS)+2):
            # Last row emulates the report, where unknown earns no point.
            report = size > len(FACTORS)
            for factors in ([FACTORS] if report else combinations(FACTORS, size)):
                names = "report" if report else "+".join(factors)
                known = pd.Series(True, index=data.index) if report else data[list(factors)].notna().all(axis=1)
                eligible = rank(data.loc[known], factors)
                passed = eligible.points.eq(len(factors))
                base = rank(eligible, ())
                pick = eligible[eligible["rank"].eq(1)].set_index("signal_date")
                rs = base[base["rank"].eq(1)].set_index("signal_date")
                contested = eligible.groupby("signal_date").size().loc[lambda x: x >= 2].index
                for h in horizons:
                    ret, end = f"excess_{h}w_pp", f"exit_{h}w"
                    periods = {"all": data.index}
                    if split is not None:
                        periods.update(earlier=data.index[data[end] < split],
                                       later=data.index[data.signal_date >= split])
                    for period, idx in periods.items():
                        usable = eligible.index.isin(idx)
                        good = eligible.loc[usable & passed, ret].dropna()
                        rest = eligible.loc[usable & ~passed, ret].dropna()
                        pairs = contested.intersection(data.loc[idx, "signal_date"])
                        pair = pd.DataFrame({"pick": pick.loc[pairs, ret], "rs": rs.loc[pairs, ret]})
                        pair["changed"] = pick.loc[pairs, "symbol"].ne(rs.loc[pairs, "symbol"])
                        valid = pair.dropna()
                        # Within-week comparison controls for clustering in strong markets.
                        positive = eligible.loc[usable & passed].groupby("signal_date")[ret].mean()
                        negative = eligible.loc[usable & ~passed].groupby("signal_date")[ret].mean()
                        gap = (positive - negative).dropna()
                        tests.append(dict(signal=signal, factors=names, period=period, weeks=h,
                            candidates=len(idx), pool_n=int(usable.sum()), pass_n=len(good), other_n=len(rest),
                            pass_mean_pp=good.mean(), pass_median_pp=good.median(), other_mean_pp=rest.mean(),
                            pass_minus_other_pp=good.mean()-rest.mean(),
                            mixed_weeks=len(gap), within_week_pp=gap.mean(),
                            within_week_median_pp=gap.median(), competing_weeks=len(pairs),
                            paired_n=len(valid), changed_n=int(valid.changed.sum()),
                            ranked_mean_pp=valid.pick.mean(), rs_mean_pp=valid.rs.mean(),
                            ranked_minus_rs_pp=(valid.pick-valid.rs).mean()))
                    for day in contested:
                        choices.append(dict(signal=signal, signal_date=day, factors=names, weeks=h,
                                            selected=pick.at[day, "symbol"], rs_only=rs.at[day, "symbol"],
                                            selected_pp=pick.at[day, ret], rs_only_pp=rs.at[day, ret]))
    return pd.DataFrame(tests), pd.DataFrame(choices, columns=[
        "signal", "signal_date", "factors", "weeks", "selected", "rs_only", "selected_pp", "rs_only_pp"])


def run_study(scored, closes, volumes, deliveries, benchmark, config, args, horizons):
    candidates = candidates_for_study(scored)
    sector_path = args.sectors or args.cache / "sector_history.csv"
    filing_path = args.filings or args.cache / "quarterly_results.json"
    sectors = read_sectors(sector_path) if args.sectors or sector_path.exists() else None
    filings = read_filings(filing_path) if args.filings or filing_path.exists() else None
    if candidates.empty:
        ranked = rank(candidates.assign(**{k: None for k in FACTORS}))
    else:
        ranked = evaluate(candidates, closes, volumes, deliveries, benchmark, filings, sectors, config)
    events = with_outcomes(ranked, scored, horizons)
    split = pd.Timestamp(args.split) if args.split else None
    tests, choices = comparisons(events, horizons, split)
    for name, frame in (("research_events", events), ("research_comparisons", tests),
                        ("research_choices", choices)):
        frame.to_csv(args.output / (name+".csv"), index=False, float_format="%.8f")
    meta = dict(settings=settings(config), pat_delta_pp_strictly_above=qr._cfg(config)["accel_pp"],
                split=args.split, sector_data=sectors is not None, filing_data=filings is not None,
                cost_bps=args.cost_bps, candidates=len(events), known=events[list(FACTORS)].count().to_dict())
    (args.output / "research_settings.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    print(f"Research: {len(events)} candidates. Known checks: {meta['known']}")
    return ranked.points
