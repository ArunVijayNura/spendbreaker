# Decisions and limits

## Decisions

**Hold the budget when tracking breaks, don't cut it.** Broken tracking says nothing about whether ads work. Cutting would punish a healthy campaign.

**Compare with real orders, not with yesterday's cost per sale.** Cost-per-sale alerts miss double counting, because the number improves. The price is that the shop has to share its order counts.

**Accept 19 hours, not 2.** An earlier, faster version raised 5.3 false alarms a month, partly because it ignored late conversions. A tool that cries wolf gets switched off. Larger campaigns are caught sooner because they produce evidence faster.

**Keep the landing-page result in the README.** It didn't work well enough: 70% caught, at 30 hours, and no clear gain in profit. By then the bidder had already cut spend itself.

## How it was tested

- 60 simulated accounts, 28 days each, compared with the same accounts without an incident. Thresholds were tuned on 30 different accounts.
- One campaign of four breaks on day 14, for 3 or 7 days. All results: [results.csv](../data/results.csv).
- Tracking is deliberately messy: the match rate moves from day to day, and 30% of conversions arrive 1 to 6 hours late.

With a 3-day failure the differences are much smaller. Double counting costs the unguarded bidder about $349, so the value comes mostly from failures nobody notices for days.

## What this does not prove

- **The bidder is a simple target-cost agent**, not a copy of any real platform's bidding. Real systems have their own protections.
- **The simulator and the guard share an assumption** about how late conversions arrive. A real account must measure its own delay first.
- Prices, conversion rates and margins are invented. Read the dollar amounts as comparisons, not forecasts.
- Tracking loss was caught in 90% of runs, not all. Small campaigns can produce too little evidence.
- The API keeps its state in memory. Production needs a shared database.
