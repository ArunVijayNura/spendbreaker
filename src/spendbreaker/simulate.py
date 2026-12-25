"""A simulated ad account with an AI bidder, used to test the guard against known incidents. All numbers are made up."""

from __future__ import annotations

from dataclasses import dataclass
from multiprocessing import Pool
from pathlib import Path

import numpy as np
import pandas as pd

from spendbreaker.guard import Guard, Health, Hour, Policy

RESULTS = Path(__file__).resolve().parents[2] / "data" / "results.csv"
DAYS = 28
TARGET_CPA = 25.0
MARGIN = 32.0  # gross profit per order before ad spend


@dataclass(frozen=True)
class Campaign:
    budget: float
    cpc: float
    cvr: float  # orders per click at the starting budget


CAMPAIGNS = {
    "Search": Campaign(600, 1.20, 0.055),
    "Shopping": Campaign(500, 0.80, 0.034),
    "Social": Campaign(500, 0.60, 0.025),
    "Video": Campaign(300, 0.50, 0.019),
}
INCIDENTS = {
    "none": "No incident",
    "double": "Conversions counted twice",
    "loss": "Tracking tag goes missing",
    "page": "Landing page breaks",
}
SETUPS = {
    "AI bidder alone": Policy(use_caps=False, use_breakers=False),
    "With budget caps": Policy(use_caps=True, use_breakers=False),
    "With SpendBreaker": Policy(),
}
_SHAPE = 1 + 0.5 * np.sin((np.arange(24) - 9) / 24 * 2 * np.pi)  # quiet nights, busy evenings


@dataclass(frozen=True)
class Scenario:
    incident: str = "double"
    campaign: str = "Social"
    start_day: float = 14
    days: float = 3


def bidder(history: list[Hour], budget: float) -> float:
    """A simple target-CPA agent: looks at the last 24 hours of REPORTED conversions, like most tools do."""
    day = history[-24:]
    spend, conversions = sum(h.spend for h in day), sum(h.reported for h in day)
    cpa = spend / conversions if conversions else float("inf")
    if cpa < 0.85 * TARGET_CPA:
        return budget * 1.15
    if cpa > 1.20 * TARGET_CPA:
        return max(budget * 0.85, 20)
    return budget


def run(scenario: Scenario, policy: Policy, seed: int = 0) -> tuple[pd.DataFrame, Guard]:
    rng = np.random.default_rng(seed)
    guard = Guard({n: c.budget for n, c in CAMPAIGNS.items()}, policy)
    history: dict[str, list[Hour]] = {n: [] for n in CAMPAIGNS}
    # Real tracking is untidy: the match rate wobbles from day to day and 30% of conversions show up 1-6 hours late.
    match = np.clip(rng.normal(0.9, 0.06, (DAYS, len(CAMPAIGNS))), 0.7, 1.0)
    late = np.zeros((DAYS * 24 + 7, len(CAMPAIGNS)), dtype=int)
    start, end = int(scenario.start_day * 24), int((scenario.start_day + scenario.days) * 24)
    rows = []
    for t in range(DAYS * 24):
        facts = {}
        for i, (name, c) in enumerate(CAMPAIGNS.items()):
            budget = guard.campaigns[name].budget
            hit = scenario.incident if name == scenario.campaign and start <= t < end else "none"
            clicks = int(rng.poisson(budget / 24 * _SHAPE[t % 24] / c.cpc))
            # More budget reaches less interested people: doubling spend cuts conversion rate by about 19%.
            cvr = min(c.cvr * (max(budget, 1) / c.budget) ** -0.3, 2 * c.cvr) * (0.1 if hit == "page" else 1)
            orders = int(rng.binomial(clicks, cvr))
            seen = int(rng.binomial(orders, match[t // 24, i]))
            seen = {"double": 2 * seen, "loss": int(rng.binomial(seen, 0.05))}.get(hit, seen)
            delayed = int(rng.binomial(seen, 0.3))
            late[t + int(rng.integers(1, 7)), i] += delayed
            reported = seen - delayed + int(late[t, i])
            facts[name] = Hour(clicks * c.cpc, clicks, reported, orders)
            history[name].append(facts[name])
            rows.append((t, name, budget, facts[name].spend, clicks, reported, orders, guard.campaigns[name].health.value))
        guard.record_hour(facts)
        if t >= 24 and t % 6 == 5:
            for name in CAMPAIGNS:
                now = guard.campaigns[name].budget
                want = bidder(history[name], now)
                if want != now:
                    guard.request(name, want)
    cols = ["hour", "campaign", "budget", "spend", "clicks", "reported", "orders", "health"]
    return pd.DataFrame(rows, columns=cols), guard


def profit(df: pd.DataFrame) -> float:
    return float(df["orders"].sum() * MARGIN - df["spend"].sum())


def evaluate(setups: list[str], days: float, seeds: range) -> pd.DataFrame:
    """Average result per incident and setup. ``incident_cost`` compares with the same setup and no incident."""
    rows = []
    for setup in setups:
        policy = SETUPS[setup]
        clean = [run(Scenario("none"), policy, s) for s in seeds]
        clean_profit = np.array([profit(d) for d, _ in clean])
        alarms = [sum(len([e for e in c.events if e[1] is not Health.OK]) for c in g.campaigns.values()) for _, g in clean]
        for incident in INCIDENTS:
            sc = Scenario(incident, days=days)
            runs = clean if incident == "none" else [run(sc, policy, s) for s in seeds]
            diff = clean_profit - np.array([profit(d) for d, _ in runs])
            want = Health.PERFORMANCE if incident == "page" else Health.TRACKING
            first = [next((h for h, e in g.campaigns[sc.campaign].events if e is want and h > sc.start_day * 24), None) for _, g in runs]
            caught = [f - sc.start_day * 24 for f in first if f is not None and f <= (sc.start_day + sc.days) * 24]
            rows.append({
                "setup": setup, "days": days, "incident": incident, "profit": float(np.mean([profit(d) for d, _ in runs])),
                "spend": float(np.mean([d["spend"].sum() for d, _ in runs])),
                "orders": float(np.mean([d["orders"].sum() for d, _ in runs])),
                "incident_cost": float(diff.mean()), "cost_se": float(diff.std(ddof=1) / np.sqrt(len(seeds))),
                "caught": len(caught) / len(seeds) if incident != "none" else np.nan,
                "hours_to_catch": float(np.median(caught)) if caught and incident != "none" else np.nan,
                "false_alarms_per_account_month": float(np.mean(alarms)),
            })
    return pd.DataFrame(rows)



def _job(args: tuple[str, float]) -> pd.DataFrame:
    # Thresholds were tuned on accounts 0-29, so results are reported on accounts nobody has looked at.
    return evaluate([args[0]], args[1], range(1000, 1060))


if __name__ == "__main__":  # python -m spendbreaker.simulate  -> refreshes data/results.csv (a few minutes)
    with Pool(4) as pool:
        table = pd.concat(pool.map(_job, [(s, d) for d in (3, 7) for s in SETUPS], chunksize=1), ignore_index=True)
    RESULTS.parent.mkdir(exist_ok=True)
    table.round(4).to_csv(RESULTS, index=False)
    print(table.round(2).to_string(index=False))
