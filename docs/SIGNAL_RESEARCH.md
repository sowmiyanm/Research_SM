# Weekly signal review

Run the daily report, then open **Signal Research** in Excel or use the same tab
on localhost. Use the report date and Decision column to distinguish the latest
close from the completed weekly signal. The viewer reads the saved workbook.

1. **Listed** means the candidate also appears in Action Plan; Research only means it does not.
   Discovery is not limited by holdings count or the simulation slot setting.
   Review existing holdings separately on Action Plan and Replacement Review.
2. Compare BUY with BUY and ADD with ADD. Rank uses checks passed, then relative
   strength and ticker within each decision date and trigger. Known counts available
   checks. Unknown earns no point and indicates missing evidence.
3. Check the latest close against the ceiling and inspect the company filing.
   Sector weight uses current holdings at report closes, excluding cash and any
   proposed trade. Review at 40%, flag the limit at 50%. Missing quantities,
   prices or sector coverage can prevent measurement. These are review flags only.
4. Check valuation, business risks and current price independently before acting.

## Evidence at the weekly close

- Growth requires positive YoY revenue and profit growth, both accelerating,
  with the profit improvement above quarterly_results.accel_pp percentage points.
- Delivery compares five sessions to the preceding twenty. Defaults require
  delivered quantity at least 1.25×, volume at least 1×, positive price change
  and over half the delivered quantity on up days. Buyer identity is unknown.
- Sector lead requires at least four other peers, positive median 63-session
  excess over the benchmark and at least 60% above their 50-session averages.

These checks describe evidence. Their predictive value is unproven. Current sector
classifications can differ from historical ones. See the source note in row 3.
After a successful save, data_cache/research_snapshots holds dated JSON observations.
Repeated runs can record the same week. Set signal_research.save_snapshots to false
to disable logging, or signal_research.enabled to false to omit the sheet.
