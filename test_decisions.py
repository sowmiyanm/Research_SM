"""Offline regressions. These tests never use account data or save a live report."""
import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import Mock, patch

import numpy as np
import pandas as pd
from openpyxl import Workbook

import action_plan as plan
import backtest as bt
import compounders
import fundamentals
import kite_capabilities as kite
import stage_analysis as sa
from calculations import StockCalculator
from excel_generator import ExcelReportGenerator
from web_viewer import sheet_payload


def sample():
    dates = pd.bdate_range(end="2026-12-18", periods=250)
    index = pd.DataFrame({"date": dates, "close": 100.})
    stock = index.assign(traded_quantity=1_000_000, delivery_quantity=600_000)
    stock.loc[230:, "close"] = 108.
    stock.loc[245:, "traded_quantity"] = 3_000_000
    return stock, index


class Decisions(unittest.TestCase):
    def setUp(self):
        self.config = json.loads((Path(__file__).parent / "config.json").read_text(encoding="utf-8"))
        self.stock, self.index = sample()

    def result(self, index):
        results, _ = sa.analyze_universe({"ABC": self.stock}, index, self.config)
        return results["ABC"]

    def test_close_and_benchmark_gates(self):
        self.assertEqual(self.result(self.index)["action"], "BUY")
        for b in [None, self.index.iloc[:-1], self.index.iloc[-156:-1], self.index.iloc[-155:]]:
            self.assertEqual(self.result(b)["action"], "NO-BUY")
        self.stock["traded_quantity"] = np.nan
        self.assertEqual(self.result(self.index)["action"], "NO-BUY")

    def test_weekly_gap_blocks_new_entries_in_both_paths(self):
        self.stock = self.stock.drop(self.stock.index[-11]).reset_index(drop=True)
        r = self.result(self.index)
        self.assertFalse(r["history_aligned"])
        self.assertEqual(r["action"], "NO-BUY")
        cfg = sa._cfg(self.config)
        weeks = sa._classify(sa.to_weekly(self.index), cfg)
        df = self.stock.assign(adj_factor=1., corp_action_unresolved="No")
        _, eligible = bt.replay("ABC", df, self.index, weeks, cfg, set(), self.index.date.min())
        self.assertNotIn(weeks.index[-1], eligible)

    def test_no_benchmark_does_not_block_sell(self):
        r = dict(action="SELL", provisional="ADD", last_signal="SELL")
        sa.block_entries(r, "stale")
        self.assertEqual((r["action"], r["provisional"], r["last_signal"]), ("SELL", "NO-BUY", "SELL"))

    def test_week_end_and_preview(self):
        thursday = self.stock.iloc[:-1]
        self.assertFalse(sa.to_weekly(thursday).complete.iloc[-1])
        self.assertTrue(sa.to_weekly(thursday, holidays=["2026-12-18"]).complete.iloc[-1])
        self.assertFalse(sa.to_weekly(thursday, self.index.date.max()).complete.iloc[-1])

    def test_daily_rs_of_closed_week_is_frozen(self):
        self.config["stage_analysis"]["rs_timeframe"] = "D"
        old = self.result(self.index)
        self.stock.loc[250] = [pd.Timestamp("2026-12-21"), 80., 1_000_000, 500_000]
        b = pd.concat([self.index, pd.DataFrame({"date": [pd.Timestamp("2026-12-21")], "close": [100.]})])
        now = self.result(b)
        self.assertAlmostEqual(now["rs"], old["rs"])
        self.assertLess(now["rs_d"], 0)
        self.assertEqual(now["action"], old["action"])

    def test_historical_monday_never_uses_friday(self):
        c = StockCalculator(self.config)
        prices = self.stock.assign(vol_ratio=1.)
        before = c.calculate_weekly_wma(prices)
        prices.loc[249, ["close", "vol_ratio"]] = [130., 7.]
        after = c.calculate_weekly_wma(prices)
        for col in ["weekly_wma30", "week_avg_vol_ratio"]:
            self.assertEqual(before[col].iat[-5], after[col].iat[-5])
            self.assertNotEqual(before[col].iat[-1], after[col].iat[-1])

    def test_unexplained_move_does_not_suppress_prior_history(self):
        data = self.stock.copy()
        data.loc[249, "close"] = 43.
        with patch("corp_actions.load", return_value={"events": {}, "coverage": None}):
            df = StockCalculator(self.config).apply_corporate_actions(data, "ABC")
        self.assertEqual(list(df.corp_action_unresolved.tail(2)), ["No", "Yes"])

    def test_sizing_at_displayed_limit(self):
        r = dict(sma30w=101.0666667, close=108., base_stop=100.36, trail_stop=99.)
        price, stop, risk, qty = plan.entry_levels(r, plan.DEFAULTS, 8.)
        self.assertEqual((price, stop, qty), (109.15, 100.36, 1137))
        self.assertAlmostEqual(risk, (price - stop) / price)
        self.assertLessEqual(qty * (price - stop), 10_000)
        _, _, _, capped = plan.entry_levels(r, dict(plan.DEFAULTS, max_position_inr=500), 8.)
        self.assertEqual(capped, 4)

    def test_missing_grades_are_unknown(self):
        r = self.result(self.index)
        checks = plan.candidate_checks(r, "LEADING", "N/A", None, {"stage": 1}, 2, 8)
        self.assertEqual(sum(1 for _, ok in checks if ok), 4)
        self.assertEqual(sum(1 for _, ok in checks if ok is None), 2)

    def test_missed_sell_requires_position_date(self):
        r = dict(action="EXIT-ZONE", stage=3, week_end="2026-12-18", close=100.,
                 trail_stop=98., last_signal="SELL", last_signal_week="2026-12-04")
        self.assertEqual(plan.position_action(r)[0], "CHECK-DATE")
        self.assertEqual(plan.position_action(r, {"buy_date": "2026-12-08"})[0], "TIGHTEN")
        self.assertEqual(plan.position_action(r, {"buy_date": "2026-11-01"})[0], "SELL")
        self.assertEqual(plan.position_action(dict(r, week_close=97.))[0], "SELL")

    def test_missed_entry_only_in_watch_list(self):
        r = self.result(self.index)
        r.update(close=115., sma30w_forming=110.)
        self.assertEqual(plan.entry_status(r, 8.)[0], "missed")
        self.assertEqual(plan.position_action(dict(r, action="ADD"))[0], "HOLD-WATCH")
        generator = ExcelReportGenerator(self.config)
        generator._sa = sa._cfg(self.config)
        with patch("stage_analysis.load_holdings", return_value={}), patch("action_plan.previous_report_date", return_value=None):
            wb = Workbook()
            plan.build_action_plan(generator, wb, {"ABC": self.stock}, {"ABC": r}, None)
            rows = [row for row in wb["Action Plan"].values if row[0] == "ABC"]
        self.assertEqual(len(rows), 1)
        self.assertIn("Missed the entry", rows[0][2])

    def test_weak_quality_block_precedes_every_sheet(self):
        self.config["fundamentals"]["block_weak"] = True
        self.config["signal_research"]["save_snapshots"] = False
        g = ExcelReportGenerator(self.config)
        frame = self.stock.assign(stage="Stage 3")
        captured = {}
        def capture(wb, frames, results, regime):
            captured["stage"] = frames["ABC"].stage.iat[-1]
            captured["decision"] = results["ABC"]
        g._build_stage_signal_sheets = capture
        g._quality = lambda t: ("WEAK", "weak", {})
        with tempfile.TemporaryDirectory() as tmp, patch("fundamentals.load", return_value=({}, {})), \
                patch("quarterly_results.summarize", return_value={}), \
                patch("sector_trends.build_sheets", return_value=None), \
                patch("pead.add_pead_sheet"), patch("action_plan.build_action_plan"), \
                patch.object(g, "_build_report_sheet"), patch.object(g, "_build_daily_bands_sheet"), \
                patch.object(g, "_build_sector_analysis_sheet"), patch.object(g, "_build_shortlist_sheet"), \
                patch.object(g, "_build_turnaround_sheet"):
            g.generate_report({"ABC": frame}, set(), str(Path(tmp) / "test.xlsx"), benchmark_df=self.index)
        self.assertEqual(captured["stage"], "Stage 2")
        self.assertEqual(captured["decision"]["legacy_stage"], "Stage 3")
        self.assertEqual(captured["decision"]["action"], "NO-BUY")
        self.assertEqual(frame.stage.iat[-1], "Stage 3")
        g._qr = {"ABC": {"yoy_hist": [("Q", 25, 30)] * 3}}
        with patch.object(compounders, "_load_history", return_value={}), patch.object(compounders, "_save_history"):
            _, featured = compounders.evaluate(g, {"ABC": frame}, {"ABC": captured["decision"]})
        self.assertFalse(featured)

    def test_viewer_mixed_units(self):
        ws = Workbook().active
        for value, fmt in [(0.07, "0.0%"), (15, "0"), (100.36, "#,##0.00"), (0.5, "General")]:
            ws.append([value])
            ws.cell(ws.max_row, 1).number_format = fmt
        rows = sheet_payload(ws)["data"]
        self.assertEqual([r["formats"].get(0, "General") for r in rows],
                         ["0.0%", "0", "#,##0.00", "General"])

    def test_older_export_copied_last(self):
        with tempfile.TemporaryDirectory() as tmp:
            newer = Path(tmp, "kite_2026-12-09.csv")
            newer.touch()
            Path(tmp, "kite_2026-10-01.csv").touch()
            self.assertEqual(fundamentals.latest_file({"fundamentals": {"drop_dir": tmp}}), str(newer))

    def test_kite_diagnostics(self):
        for code, body, expected in [(403, {"error_type": "TokenException"}, False),
                                     (403, {}, False), (200, {"status": "error"}, False),
                                     (200, {"status": "success", "data": {}}, True)]:
            with patch.object(kite.requests, "get", return_value=Mock(status_code=code, json=lambda: body)), \
                    redirect_stdout(io.StringIO()):
                self.assertEqual(kite.check_endpoint("test", "test", "Profile", "/", "object"), expected)


class Replay(unittest.TestCase):
    def test_live_parity_and_no_future_prices(self):
        stock, index = sample()
        cfg = sa._cfg({})
        stock = stock.assign(adj_factor=1., corp_action_unresolved="No")
        def run(s, b):
            w = sa._classify(sa.to_weekly(b), cfg)
            return bt.replay("ABC", s, b, w, cfg, set(), b.date.iloc[0])[0]
        events = run(stock, index)
        live = sa.analyze_universe({"ABC": stock}, index, {})[0]["ABC"]
        self.assertEqual(events[-1]["signal"], "BUY")
        self.assertEqual(events[-1]["signal"], live["action"])
        self.assertEqual(events[-1]["signal_date"], live["as_of"])
        more = pd.bdate_range("2026-12-21", periods=10)
        s = pd.concat([stock, stock.tail(10).assign(date=more, close=75.)], ignore_index=True)
        b = pd.concat([index, index.tail(10).assign(date=more, close=140.)], ignore_index=True)
        self.assertEqual(run(s, b)[:len(events)], events)

    def test_next_session_costs_missing_prices_and_horizon(self):
        dates = pd.bdate_range("2025-01-06", periods=40)
        frame = pd.DataFrame(dict(date=dates, close=100.))
        weeks = sa.to_weekly(frame)
        entries = bt.schedule(weeks, dates)
        self.assertEqual(entries.iat[0], dates[5])
        closes = pd.DataFrame({"ABC": 100., "DEF": 125.}, index=dates)
        closes.at[dates[25], "ABC"] = 110.
        rows = [dict(week=weeks.index[0], symbol=t, signal="BUY", signal_close=100.,
                     limit=108., sma=98.) for t in closes]
        def score():
            return bt.score(rows, closes, frame.set_index("date").close, entries,
                            {t: list(weeks.index) for t in closes}, .001)
        e = score()
        self.assertEqual(e.status.to_list(), ["filled", "above limit"])
        self.assertAlmostEqual(e.net_4w_pct.iat[0], 100*(1.1*.999/1.001 - 1))
        self.assertTrue(e.exit_13w.isna().all())
        closes.at[dates[25], "ABC"] = np.nan
        self.assertTrue(pd.isna(score().net_4w_pct.iat[0]))

    def test_portfolio_round_trip_including_cash(self):
        days = pd.bdate_range("2025-01-06", periods=11)
        orders = pd.Series(days[::5], index=days[::5] - pd.Timedelta(days=3))
        fills = pd.DataFrame({"week": [orders.index[0]], "symbol": ["ABC"]})
        prices = pd.DataFrame({"ABC": 100.}, index=days)
        prices.at[days[-1], "ABC"] = 120.
        nav, estimates = bt.portfolio(fills, prices, pd.Series(100., index=days), orders, .001, hold=2)
        self.assertEqual(estimates, 0)
        self.assertAlmostEqual(nav.strategy.iat[-1], .5 + .5*1.2*.999/1.001)
        self.assertAlmostEqual(nav.matched_index.iat[-1], 1.)

    def test_weekly_exit_is_delayed_and_retried_when_close_missing(self):
        days = pd.bdate_range("2025-01-06", periods=11)
        orders = pd.Series(days[::5], index=days[::5] - pd.Timedelta(days=3))
        rows = pd.DataFrame([dict(symbol="ABC", week=orders.index[0], rs_pct=5.,
                                  limit=108., sma=100., signal_close=105.,
                                  signal="BUY", signal_date=orders.index[0])])
        prices = pd.DataFrame({"ABC": 100.}, index=days)
        prices.at[days[5], "ABC"] = np.nan
        prices.at[days[6], "ABC"] = 90.
        exits = {orders.index[1]: {"ABC"}}
        nav, trades = bt.weekly_positions(rows, exits, prices, pd.Series(100., index=days), orders, .001, 1)
        self.assertEqual(trades.entry.iat[0], days[0])
        self.assertEqual(trades.exit_date.iat[0], days[6])
        self.assertEqual(nav.pending_exits.iat[5], 1)
        self.assertAlmostEqual(nav.nav.iat[-1], .9*.999/1.001)
        self.assertEqual(nav.held.iat[-1], 0)
        index = pd.Series(100., index=days)
        index.iloc[1:] = 110.
        index.iloc[-1] = 220.  # by then, the position has been sold
        nav, _ = bt.weekly_positions(rows, exits, prices, index, orders, .001, 1)
        self.assertAlmostEqual(nav.matched_index.iat[-1], 1.1)

    def test_slots_are_reserved_before_execution(self):
        days = pd.bdate_range("2025-01-06", periods=6)
        orders = pd.Series(days[::5], index=days[::5] - pd.Timedelta(days=3))
        rows = pd.DataFrame([dict(symbol=t, week=orders.index[0], rs_pct=rs,
                                  limit=108., sma=100., signal_close=105.,
                                  signal="BUY", signal_date=orders.index[0])
                             for t, rs in (("FIRST", 8.), ("SECOND", 4.))])
        prices = pd.DataFrame({"FIRST": 110., "SECOND": 104.}, index=days)
        nav, trades = bt.weekly_positions(rows, {}, prices, pd.Series(100., index=days), orders, .001, 1)
        self.assertTrue(trades.empty)
        self.assertIn("exit_date", trades.columns)
        self.assertTrue(nav.nav.eq(1).all())
        nav, trades = bt.weekly_positions(rows, {}, prices, pd.Series(100., index=days),
                                          orders, .001, 1, priority=pd.Series([0, 2]))
        self.assertEqual(trades.symbol.tolist(), ["SECOND"])
        self.assertEqual(nav.held.max(), 1)
        with self.assertRaisesRegex(ValueError, "Missing research score"):
            bt.weekly_positions(rows, {}, prices, pd.Series(100., index=days),
                                orders, .001, 1, priority=pd.Series([0]))

    def test_duplicates_fail_loudly(self):
        _, b = sample()
        with self.assertRaisesRegex(ValueError, "duplicate"):
            bt.clean(pd.concat([b, b.tail(1)]), "index", b.date.max(), set())


if __name__ == "__main__":
    unittest.main()
