"""Synthetic, offline tests of decision timing and ranking."""
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np
import pandas as pd
from openpyxl import Workbook, load_workbook

import quarterly_results as qr
import research_sheet
import signal_research as sr
import web_viewer


def filings():
    cache = {"tickers": {"ABC": {"filings": []}}, "figures": {}}
    for i, (qe, rev, pat) in enumerate([("2024-03-31", 100, 10), ("2024-06-30", 100, 10),
                                        ("2025-03-31", 105, 11), ("2025-06-30", 120, 13)]):
        f = dict(qe=qe, bc=(pd.Timestamp(qe) + pd.Timedelta(days=30)).isoformat(),
                 basis="C", xbrl=str(i))
        cache["tickers"]["ABC"]["filings"].append(f)
        cache["figures"][str(i)] = dict(revenue=rev, pat=pat)
    return cache


class SignalResearch(unittest.TestCase):
    def setUp(self):
        self.day = pd.Timestamp("2025-08-15")
        self.cfg = sr.settings({})
        self.dates = pd.bdate_range(end=self.day, periods=64)
        self.price = pd.DataFrame({s: np.arange(64.) + 100 for s in
                                   ("ABC", "B", "C", "D", "E")}, index=self.dates)
        self.index = pd.Series(100., index=self.dates)
        self.sectors = pd.DataFrame(dict(symbol=self.price.columns,
                                         sector="Widgets", known_from=self.dates[0]))
        self.vol = self.price * 0 + 1000
        self.deliv = self.vol * .4
        self.deliv.iloc[-5:] *= 2

    def test_filing_release_and_later_revision(self):
        c = filings()
        c["tickers"]["ABC"]["filings"].append(dict(
            qe="2025-06-30", bc="2025-08-15T09:15:00", basis="C", xbrl="revised"))
        c["figures"]["revised"] = dict(revenue=90, pat=7)
        m = qr.summarize(cache=c, as_of=self.day)["ABC"]
        signal = sr.growth(m, self.day, self.cfg, 5)
        self.assertTrue(signal["acceleration"])
        self.assertAlmostEqual(signal["rev_delta_pp"], 15)
        self.assertAlmostEqual(signal["pat_delta_pp"], 20)
        updated = qr.summarize(cache=c, as_of="2025-08-18")["ABC"]
        self.assertFalse(sr.growth(updated, self.day, self.cfg, 5)["acceleration"])
        self.assertEqual(qr.summarize(cache=c)["ABC"]["pat"], 7)
        self.assertEqual(qr.summarize(cache=c, as_of="2025-07-30")["ABC"]["qe"], "2025-03-31")

    def test_growth_needs_comparable_fresh_positive_bases(self):
        c = filings()
        m = qr.summarize(cache=c, as_of=self.day)["ABC"]
        self.assertIsNone(sr.growth(m, self.day + pd.Timedelta(days=190), self.cfg, 5)["acceleration"])
        for key in ("basis", "pat"):
            c = filings()
            if key == "basis":
                c["tickers"]["ABC"]["filings"][0]["basis"] = "S"
            else:
                c["figures"]["1"]["pat"] = -10
            m = qr.summarize(cache=c, as_of=self.day)["ABC"]
            self.assertIsNone(sr.growth(m, self.day, self.cfg, 5)["acceleration"])

    def test_missing_newest_filing_does_not_resurrect_last_quarter(self):
        c = filings()
        del c["figures"]["3"]
        self.assertFalse(qr.summarize(cache=c, as_of=self.day))

    def test_delivery_requires_price_and_volume(self):
        px = np.arange(25.) + 10
        v = np.full(25, 100.)
        d = np.array([40.]*20 + [80.]*5)
        self.assertTrue(sr.delivery_window(px, v, d, self.cfg)["accumulation"])
        self.assertFalse(sr.delivery_window(px[::-1], v, d, self.cfg)["accumulation"])
        v[-5:] = 90
        self.assertFalse(sr.delivery_window(px, v, d, self.cfg)["accumulation"])
        for invalid in [np.nan, -10, 120]:
            d[0] = invalid
            self.assertIsNone(sr.delivery_window(px, v, d, self.cfg)["accumulation"])

    def test_sector_dates_and_removal(self):
        change = pd.DataFrame([dict(symbol="ABC", known_from=self.day, sector="")])
        past = pd.concat([change, self.sectors])
        self.assertEqual(sr.sectors_at(past, self.day)["ABC"], "")
        self.assertEqual(sr.sectors_at(past, self.dates[-2])["ABC"], "Widgets")

    def test_self_exclusion_and_incomplete_peers(self):
        self.price.loc[self.day, "ABC"] = 1.
        def check():
            group = sr.peer_groups(self.price, self.index, sr.sectors_at(self.sectors, self.day))
            return sr.peer_strength("ABC", "Widgets", group, self.cfg)
        self.assertEqual(check()["breadth_pct"], 100.)
        self.assertEqual(check()["peers"], 4)
        self.price.iloc[3, 1] = np.nan
        self.assertIsNone(check()["leadership"])

    def test_future_data_never_changes_a_score(self):
        candidate = pd.DataFrame([dict(symbol="ABC", signal="BUY", signal_date=self.day, rs_pct=4.)])
        def evaluate():
            return sr.evaluate(candidate, self.price, self.vol, self.deliv, self.index,
                               filings(), self.sectors, {})
        before = evaluate()
        self.assertEqual(before.points.iloc[0], 3)
        later = self.day + pd.Timedelta(days=3)
        self.price.loc[later] = 1.
        self.index.loc[later] = 4000.
        self.vol.loc[later] = 1.
        self.deliv.loc[later] = 1.
        pd.testing.assert_frame_equal(before, evaluate())

    def test_unknown_is_not_a_pass_and_no_cross_signal_ranking(self):
        events = pd.DataFrame([
            ("Y", "BUY", 20., True, None, False), ("X", "BUY", 20., None, True, False),
            ("Z", "ADD", 1., None, None, None), ("A", "BUY", 30., False, False, False)
        ], columns=["symbol", "signal", "rs_pct", *sr.FACTORS]).assign(signal_date=self.day)
        result = sr.rank(events)
        self.assertEqual(result["rank"].tolist(), [2, 1, 1, 3])
        self.assertEqual(result.known.tolist(), [2, 2, 0, 3])
        self.assertEqual(result.points.tolist(), [1, 1, 0, 0])

    def test_rank_before_fill_and_block_crossing_outcomes(self):
        events = pd.DataFrame([
            ("A", 9., 109., True, 75.), ("B", 17., 106., False, 10.)
        ], columns=["symbol", "rs_pct", "entry_close", "acceleration", "excess_13w_pp"])
        events = events.assign(signal_date=self.day, signal="BUY", entry=self.day+pd.Timedelta(days=3),
                               exit_13w=pd.Timestamp("2025-11-17"), sma=100., limit=108.,
                               signal_close=105., accumulation=True, leadership=None)
        c = sr.candidates_for_study(events)
        self.assertNotIn("entry_close", c)
        ranked = sr.rank(c.join(events[list(sr.FACTORS)]))
        study = sr.with_outcomes(ranked, events, (13,))
        self.assertEqual(study.order.iloc[0], "unfilled")
        tests, picks = sr.comparisons(study, (13,), split=pd.Timestamp("2025-10-01"))
        exact = tests[tests.factors.eq("report")]
        self.assertEqual(exact.paired_n.tolist(), [1, 0, 0])
        self.assertEqual(exact.ranked_minus_rs_pp.iloc[0], -10.)
        self.assertEqual(picks[picks.factors.eq("report")].selected.iloc[0], "A")
        self.assertTrue(tests[tests.factors.eq("leadership")].paired_n.eq(0).all())

    def test_no_research_inputs_preserves_rs_order(self):
        candidates = pd.DataFrame([dict(symbol=s, signal="BUY", signal_date=self.day, rs_pct=rs)
                                   for s, rs in [("ABC", 5.), ("B", 9.)]])
        missing = pd.DataFrame(index=self.dates, columns=self.price.columns, dtype=float)
        ranked = sr.evaluate(candidates, self.price, self.vol, missing, self.index, None, None, {})
        self.assertEqual(ranked["rank"].tolist(), [2, 1])
        self.assertTrue(ranked.known.eq(0).all())
        self.assertTrue(ranked.points.eq(0).all())

    def test_within_week_contrast_excludes_unmatched_dates(self):
        events = pd.DataFrame([
            ("A", self.day, True, 4.), ("B", self.day, False, 2.),
            ("C", self.day + pd.Timedelta(weeks=1), True, 90.)
        ], columns=["symbol", "signal_date", "acceleration", "excess_13w_pp"])
        events = events.assign(signal="BUY", rs_pct=1., accumulation=False, leadership=None,
                               exit_13w=pd.Timestamp("2025-12-05"))
        tests, _ = sr.comparisons(events, (13,))
        result = tests[tests.factors.eq("acceleration")].iloc[0]
        self.assertEqual(result.pass_minus_other_pp, 45.)
        self.assertEqual(result.mixed_weeks, 1)
        self.assertEqual(result.within_week_pp, 2.)

    def test_csv_loader_rejects_bad_dates_and_ambiguous_revisions(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder, "filings.csv")
            header = "symbol,qe,basis,bc,revenue,pat\n"
            row = "ABC,2025-03-31,C,2025-04-20,12,3\n"
            path.write_text(header + row)
            self.assertEqual(sr.read_filings(path)["figures"]["0"]["pat"], 3)
            for content in (row+row, row.replace("2025-04-20", "2025-03-31")):
                path.write_text(header + content)
                with self.assertRaises(ValueError):
                    sr.read_filings(path)

    def test_sector_exposure(self):
        held = {"A": {"qty": 2}, "B": {"qty": 3}}
        results = {k: {"close": 100} for k in held}
        meta = {k: {"department": k} for k in held}
        self.assertEqual(research_sheet.sector_weights(held, results, meta, set()), {"A":40, "B":60})
        self.assertIsNone(research_sheet.sector_weights(held, results, meta, {"A"}))
        self.assertEqual(research_sheet.exposure_label(40), "Review ≥40%")
        self.assertEqual(research_sheet.exposure_label(50), "At/over 50%")

    def test_workbook_snapshot_and_viewer(self):
        g = SimpleNamespace(config={}, _stale_ticker_set=lambda _: set(), _fund={}, _fund_meta={},
                            ticker_metadata={k: {"department":"Widgets"} for k in self.price},
                            _sa=sa_config())
        stocks = {k: pd.DataFrame(dict(date=self.dates, close=self.price[k].values,
                  traded_quantity=self.vol[k].values, delivery_quantity=self.deliv[k].values))
                  for k in self.price}
        r = dict(action="BUY", stage=2, rs=.1, sma30w=150., week_close=160.,
                 week_close_date=self.day, close=160.)
        results = {"ABC":r, "B":dict(r, close=190.), "C":r}
        bench = self.index.rename("close").rename_axis("date").reset_index()
        wb = Workbook()
        with tempfile.TemporaryDirectory() as folder, patch("stage_analysis.load_holdings", return_value={"C":{}}), \
                patch("quarterly_results.load_cache", return_value=filings()), \
                patch("quarterly_results.CACHE_PATH", str(Path(folder, "test.json"))):
            rows, source = research_sheet.build(g, wb, stocks, results, bench)
            self.assertEqual(list(rows.symbol), ["ABC"])
            self.assertEqual(rows.points.iloc[0], 3)
            path = Path(folder, "report.xlsx")
            wb.save(path)
            sheet = load_workbook(path)["Signal Research"]
            self.assertEqual(sheet["A5"].value, "ABC")
            self.assertEqual(sheet["F5"].value, "Pass")
            payload = web_viewer.sheet_payload(sheet)
            self.assertEqual(payload["headerRow"], 4)
            self.assertEqual(sheet["K5"].value, 160)
            self.assertEqual(sheet["O5"].value, "Unknown")
            json.dumps(payload, allow_nan=False)
            for _ in range(2):
                research_sheet.snapshot(rows, source, {}, directory=folder)
            logs = list(Path(folder).glob("*.json"))
            self.assertEqual(len(logs), 2)
            self.assertEqual(json.loads(logs[0].read_text())["candidates"][0]["points"], 3)


def sa_config():
    return {"max_entry_ext_pct": 8.}


if __name__ == "__main__":
    unittest.main()
