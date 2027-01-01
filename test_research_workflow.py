"""Regression checks for discovery-vs-portfolio separation and viewer guidance."""
import unittest
import json
from pathlib import Path
from unittest.mock import patch
from openpyxl import Workbook
import pandas as pd

import action_plan as ap
import stage_analysis as sa
import report_help
import review_support
from excel_generator import ExcelReportGenerator
from test_decisions import sample
from web_viewer import sheet_payload


class ResearchWorkflow(unittest.TestCase):
    def setUp(self):
        self.stock, self.index = sample()
        self.config = json.loads((Path(__file__).parent / "config.json").read_text())
        self.config["action_plan"].update(max_positions=1, max_rows=1, max_position_inr=1)
        self.g = ExcelReportGenerator(self.config)
        self.g._sa = sa._cfg(self.config)
        self.results, self.regime = sa.analyze_universe(
            {"A": self.stock, "B": self.stock, "C": self.stock}, self.index, self.config)
        self.stocks = {s: self.stock for s in self.results}

    def test_full_or_missing_holdings_never_limit_discovery_even_zero_qty(self):
        for holdings in ({"OWNED": {}}, sa.UnavailableHoldings(), {}):
            with patch("stage_analysis.load_holdings", return_value=holdings), patch("action_plan.previous_report_date", return_value=None):
                wb = Workbook()
                ap.build_action_plan(self.g, wb, self.stocks, self.results, self.regime)
                self.assertEqual(self.g._planned_symbols, set(self.results))
                section = next(x for x in report_help.action_sections(wb["Action Plan"]) if x["title"].startswith("2."))
                self.assertEqual({wb["Action Plan"].cell(r,1).value for r in range(section["header"]+1, section["header"]+4)}, set(self.results))

    def test_replacement_only_stronger_same_week_nonheld(self):
        holding = dict(self.results["A"], action="WARN", rs=-.05)
        results = dict(self.results, A=holding)
        self.g._plan_holdings = {"A": {"buy_price":100}}
        self.g._discovery_candidates = [(7, .1, k, v, [], "OK", {}) for k,v in results.items() if k != "A"]
        rows, _ = review_support.comparisons(self.g, results, set())
        self.assertEqual({row[5] for row in rows}, {"B","C"})
        self.assertTrue(all(row[10] > 0 for row in rows))
        self.assertEqual(review_support.comparisons(self.g, results, {"A"})[0], [])
        self.g._discovery_candidates[0][3]["week_close_date"] = pd.Timestamp("2026-12-11")
        self.assertEqual([r[5] for r in review_support.comparisons(self.g,results,set())[0]], ["C"])
        self.g._plan_holdings = sa.UnavailableHoldings()
        self.assertEqual(review_support.comparisons(self.g,results,set())[0], [])

    def test_shared_help_and_correct_section_headers(self):
        wb = Workbook()
        ws = wb.active
        ws.title = "Action Plan"
        n = ap._section(ws, 6, "1. YOUR HOLDINGS")
        n = ap._header(ws, n, ["STOCK", "Action", "P&L %"])
        ws.cell(n,1,"A"); ws.cell(n,2,"WARN"); ws.cell(n,3,.01)
        n = ap._section(ws, 10, "2. NEW RESEARCH CANDIDATES")
        ap._header(ws,n,["STOCK","Action","Buy up to ₹"])
        ws.cell(n+1,1,"B"); ws.cell(n+1,2,"BUY"); ws.cell(n+1,3,100)
        report_help.add_help(wb)
        data = sheet_payload(ws)
        self.assertEqual([s["header"] for s in data["sections"]], [7,11])
        self.assertIn("Unrealized",data["metricHelp"]["7"]["2"])
        self.assertIn("Maximum",data["metricHelp"]["11"]["2"])
        self.assertEqual(ws["C11"].comment.text, data["metricHelp"]["11"]["2"])
        self.assertIn("CHECK-DATE",data["actions"])
        self.assertTrue(ws["A1"].comment)
        self.assertEqual(set(report_help.TABS), {"Intelligence","Action Plan","Signal Research","Compounders","Signals","Holdings","Replacement Review","Sector Trends","Sector 52W Highs","Results","Shortlist","Turnaround","Report","Daily Bands","Sector Analysis","PEAD","Data Status","Guide"})


if __name__ == "__main__":
    unittest.main()
