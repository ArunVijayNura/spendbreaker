"""The guard. Every budget change goes through ``request``; every hour of results goes through ``record_hour``.

Two circuit breakers watch each campaign:

* TRACKING: the ad platform's conversions stop matching real orders. The numbers can't be trusted, so the
  budget returns to its last trusted level and stays there. Performance is unknown, not bad.
* PERFORMANCE: real orders per click collapse. The numbers are right and the news is bad, so spend drops to a
  small probe budget and the freed money moves to healthy campaigns.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from enum import Enum
from math import erfc, exp, sqrt


class Health(str, Enum):
    OK = "ok"
    TRACKING = "tracking_broken"
    PERFORMANCE = "performance_drop"


class Status(str, Enum):
    APPROVED = "approved"
    TRIMMED = "trimmed"
    HELD = "held"  # nothing changes until the breaker closes or a person steps in


@dataclass(frozen=True)
class Policy:
    max_daily_step: float = 0.20  # a budget may rise at most this much against 24 hours ago
    monthly_cap: float = 60_000.0
    month_hours: int = 30 * 24
    windows_h: tuple[int, ...] = (6, 12, 24, 48)  # big problems show up fast, small campaigns need longer
    baseline_h: int = 7 * 24
    expected_match: float = 0.90  # platform conversions normally seen per real order
    late_share: float = 0.30  # share of conversions the platform reports late, spread over the next late_hours
    late_hours: int = 6
    match_low: float = 0.60  # a tracking gap must be at least this large, relative to normal...
    match_high: float = 1.50
    trip_z: float = 3.5  # ...and this unlikely, allowing for late and missing attribution
    cvr_low: float = 0.50  # orders per click must at least halve...
    trip_p: float = 5e-5  # ...and be this unlikely as bad luck (strict, because it is checked every hour)
    probe_share: float = 0.20  # share of budget kept running to notice a recovery
    use_caps: bool = True
    use_breakers: bool = True


@dataclass(frozen=True)
class Hour:
    spend: float
    clicks: int
    reported: int  # conversions the ad platform claims
    orders: int  # real orders from the shop's own database


@dataclass(frozen=True)
class Decision:
    status: Status
    budget: float
    reason: str


@dataclass
class _Campaign:
    budget: float
    hours: deque[tuple[Hour, bool, float]]  # (facts, was the campaign healthy?, conversions the platform should show)
    budgets: deque[float]  # budget in force at each past hour
    health: Health = Health.OK
    trusted_budget: float = 0.0
    events: list[tuple[int, Health]] = field(default_factory=list)


def _totals(hours: list[tuple[Hour, bool, float]], window: int) -> tuple[int, float, int, int]:
    """Reported conversions, conversions expected from real orders, real orders and clicks in the last hours."""
    recent = hours[-window:]
    return (sum(h.reported for h, *_ in recent), sum(e for *_, e in recent),
            sum(h.orders for h, *_ in recent), sum(h.clicks for h, *_ in recent))


def _poisson_cdf(k: int, mean: float) -> float:
    """Chance of seeing k or fewer orders when ``mean`` were expected."""
    if mean > 500:  # exp(-mean) would underflow; the normal approximation is accurate here
        return 0.5 * erfc((mean - k - 0.5) / sqrt(2 * mean))
    term = total = exp(-mean)
    for i in range(1, k + 1):
        term *= mean / i
        total += term
    return total


class Guard:
    def __init__(self, budgets: dict[str, float], policy: Policy | None = None):
        self.policy = policy or Policy()
        keep = self.policy.baseline_h + max(self.policy.windows_h)
        self.campaigns = {n: _Campaign(b, deque(maxlen=keep), deque(maxlen=48), trusted_budget=b) for n, b in budgets.items()}
        self.hour = 0
        self.spent = 0.0

    # ---- results in -------------------------------------------------------------------------------------------
    def record_hour(self, facts: dict[str, Hour]) -> None:
        missing = set(self.campaigns) - set(facts)
        if missing:
            raise ValueError(f"missing results for {sorted(missing)}")
        for name, c in self.campaigns.items():
            self.spent += facts[name].spend
            c.budgets.append(c.budget)
            c.hours.append((facts[name], c.health is Health.OK, self._should_show(c, facts[name].orders)))
        self.hour += 1
        if self.policy.use_breakers:
            for name, c in self.campaigns.items():
                self._move(name, c, self._check(c))

    def _should_show(self, c: _Campaign, orders_now: int) -> float:
        """Conversions the platform should report this hour: most of this hour's orders plus a late trickle."""
        p = self.policy
        late = sum(h.orders for h, *_ in list(c.hours)[-p.late_hours:]) / p.late_hours
        return p.expected_match * ((1 - p.late_share) * orders_now + p.late_share * late)

    def _check(self, c: _Campaign) -> Health:
        p, hours = self.policy, list(c.hours)
        base = [h for h, healthy, _ in hours[:-max(p.windows_h)] if healthy]
        base_clicks = sum(h.clicks for h in base)
        base_cvr = sum(h.orders for h in base) / base_clicks if len(base) >= 48 and base_clicks else None

        if c.health is Health.TRACKING:  # reopen changes only once the numbers clearly agree again
            for w in (12, 24):
                reported, expected, _, _ = _totals(hours, w)
                if expected >= 5:
                    return Health.OK if 0.75 <= reported / expected <= 1.25 else Health.TRACKING
            return Health.TRACKING
        if c.health is Health.PERFORMANCE:  # recover when the small probe budget converts normally again
            for w in (12, 24, 36, 48):
                _, _, orders, clicks = _totals(hours, w)
                should = clicks * (base_cvr or 0)
                if should >= 3 and orders >= 0.7 * should:
                    return Health.OK
            return Health.PERFORMANCE

        for w in p.windows_h:
            if len(hours) < w:
                break
            reported, expected, orders, clicks = _totals(hours, w)
            z = (reported - expected) / sqrt(0.5 * expected + 1)
            if abs(z) >= p.trip_z and not p.match_low * expected <= reported <= p.match_high * expected:
                return Health.TRACKING
            if base_cvr is not None:
                should = clicks * base_cvr
                if orders <= p.cvr_low * should and _poisson_cdf(orders, should) <= p.trip_p:
                    return Health.PERFORMANCE
        return Health.OK

    def _move(self, name: str, c: _Campaign, new: Health) -> None:
        old = c.health
        if new is old:
            return
        c.health = new
        c.events.append((self.hour, new))
        if old is Health.OK:
            # The last level set before the bad data could influence it.
            i = max(len(c.budgets) - 1 - max(self.policy.windows_h), 0)
            c.trusted_budget = min(c.budgets[i], c.budget) if new is Health.PERFORMANCE else c.budgets[i]
        if new is Health.PERFORMANCE:
            freed = c.budget - c.trusted_budget * self.policy.probe_share
            c.budget = c.trusted_budget * self.policy.probe_share
            self._reallocate(name, freed)
        else:  # tracking broke, or the campaign recovered: use the last level we could trust
            c.budget = c.trusted_budget

    def _reallocate(self, source: str, freed: float) -> None:
        healthy = [(n, c) for n, c in self.campaigns.items() if n != source and c.health is Health.OK]
        for i, (name, c) in enumerate(healthy):
            before = c.budget
            self.request(name, before + max(freed, 0) / (len(healthy) - i))
            freed -= c.budget - before

    # ---- changes in -------------------------------------------------------------------------------------------
    def request(self, name: str, budget: float) -> Decision:
        """Ask to set a campaign's daily budget. The answer says what is now in force, and why."""
        if budget < 0 or budget != budget or budget == float("inf"):
            raise ValueError("budget must be a finite number, zero or more")
        c, p = self.campaigns[name], self.policy
        if c.health is not Health.OK:
            why = {Health.TRACKING: "conversion tracking does not match real orders",
                   Health.PERFORMANCE: "real orders per click have collapsed"}[c.health]
            return Decision(Status.HELD, c.budget, f"Held: {why}")
        allowed, reason = budget, "Within limits"
        if p.use_caps:
            day_ago = c.budgets[-24] if len(c.budgets) >= 24 else (c.budgets[0] if c.budgets else c.budget)
            step = day_ago * (1 + p.max_daily_step)
            if allowed > step:
                allowed, reason = max(step, min(c.budget, budget)), f"Trimmed: at most +{p.max_daily_step:.0%} a day"
            days_left = max(p.month_hours - self.hour, 0) / 24
            others = sum(o.budget for n, o in self.campaigns.items() if n != name)
            room = (p.monthly_cap - self.spent) / days_left - others if days_left else 0.0
            if allowed > max(room, 0):
                allowed, reason = max(room, 0), "Trimmed: would break the monthly budget"
        c.budget = allowed
        return Decision(Status.APPROVED if allowed == budget else Status.TRIMMED, allowed, reason)

    def override(self, name: str, budget: float) -> None:
        """A person takes responsibility: close the breaker and set the budget."""
        c = self.campaigns[name]
        c.health, c.budget = Health.OK, budget
        c.hours.clear()
        c.events.append((self.hour, Health.OK))
