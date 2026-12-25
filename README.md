# 🔌 SpendBreaker

**A circuit breaker for ad budgets.** AI bidders trust the numbers they are given. SpendBreaker checks the numbers first, then decides whether the budget may change.

**[▶ Try it live](https://spendbreaker.streamlit.app/)** · [![CI](https://github.com/ArunVijayNura/spendbreaker/actions/workflows/ci.yml/badge.svg)](https://github.com/ArunVijayNura/spendbreaker/actions/workflows/ci.yml)

![Budget during a tracking failure, three ways](docs/img/drill.png)

> Conversions start counting twice on day 14. The AI bidder sees a campaign that suddenly looks twice as good and raises its budget about tenfold. SpendBreaker notices that the platform's numbers no longer match real orders and holds the budget.
>
> The ad account is simulated. No real advertiser data is used.

## The product question

More ad budgets are now moved by software than by people. The software is fast, and it believes whatever the tracking tells it. **Who stops it when the tracking is wrong?**

## What I found

Profit lost when one campaign of four breaks for a week (average of 60 simulated accounts, each spending roughly $36,000 to $45,000 in 28 days):

| What breaks | AI bidder alone | + budget caps | + SpendBreaker |
|---|--:|--:|--:|
| Conversions counted twice | $4,654 | $459 | **$35** |
| Tracking tag goes missing | $1,090 | $1,424 | **$325** |
| Landing page breaks | $2,319 | $2,412 | $2,216 (no clear difference) |

1. **Bad data that looks good is the expensive kind.** Double counting costs about four times more than losing tracking, because the bidder rewards it. Dashboards usually alert on drops, not on good news.
2. **Simple caps do most of the work on double counting.** A PM should ship those first. The breaker earns its place when tracking goes missing, where caps alone make things slightly worse by slowing the recovery.
3. **One feature didn't earn its launch.** Automatically moving money away from a broken landing page made no clear difference, so the plan ships it as an alert only.

## How it works

```mermaid
flowchart LR
  A[AI bidder or person] -->|asks for a new budget| G{SpendBreaker}
  P[Ad platform numbers] --> G
  O[Real orders from the shop] --> G
  G -->|approved| C[Campaign]
  G -->|trimmed: +20% a day, monthly cap| C
  G -->|held: numbers don't match| H[Person decides]
```

- **Two breakers, two different answers.** Broken tracking means performance is *unknown*, so the budget returns to its last trusted level. Real orders collapsing means performance is *bad*, so spend drops to a small probe.
- **Agents can ask, but not override.** The API uses separate keys, so an agent can't feed fake results or approve its own request.
- **It accounts for late conversions**, so a normal reporting delay doesn't trip it.

## Try it

```bash
git clone https://github.com/ArunVijayNura/spendbreaker && cd spendbreaker
pip install -e ".[app,dev]"
streamlit run app/app.py          # break something and watch
pytest                            # 23 tests
python -m spendbreaker.simulate   # rebuild the results table (a few minutes)
```

API: `SPENDBREAKER_AGENT_KEY=... SPENDBREAKER_ADMIN_KEY=... uvicorn spendbreaker.api:create_app --factory`, then open `/docs`.

## Product docs

- [PRD](docs/PRD.md): users, requirements, metrics, launch plan
- [Decisions and limits](docs/DECISIONS.md): what I chose, what I rejected, and what this does not prove

MIT licence.
