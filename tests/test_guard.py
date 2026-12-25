import numpy as np
import pytest

from spendbreaker.guard import Guard, Health, Hour, Policy, Status, _poisson_cdf

GOOD = Hour(spend=25, clicks=50, reported=2, orders=2)


def feed(guard, hours, **special):
    for _ in range(hours):
        guard.record_hour({n: special.get(n, GOOD) for n in guard.campaigns})


def warm(policy=None):
    # expected_match=1 keeps the arithmetic in these tests easy to follow
    g = Guard({"A": 600, "B": 600}, policy or Policy(expected_match=1.0, monthly_cap=1e6))
    feed(g, 120)
    return g


def test_normal_change_is_approved_and_applied():
    g = warm()
    d = g.request("A", 660)
    assert (d.status, d.budget, g.campaigns["A"].budget) == (Status.APPROVED, 660, 660)


def test_many_small_raises_cannot_beat_the_daily_step():
    g = warm()
    for _ in range(4):
        g.request("A", g.campaigns["A"].budget * 1.15)
        feed(g, 5)
    assert g.campaigns["A"].budget == pytest.approx(720)


def test_cuts_are_never_blocked_by_the_step_limit():
    assert warm().request("A", 100).status is Status.APPROVED


def test_monthly_cap_trims_the_request():
    g = Guard({"A": 100, "B": 100}, Policy(monthly_cap=6_300))
    d = g.request("A", 119)
    assert d.status is Status.TRIMMED and d.budget == pytest.approx(110)


def test_double_counting_trips_tracking_and_holds_raises():
    g = warm()
    feed(g, 24, A=Hour(25, 50, 4, 2))
    assert g.campaigns["A"].health is Health.TRACKING
    d = g.request("A", 700)
    assert d.status is Status.HELD and "tracking" in d.reason
    assert g.campaigns["B"].health is Health.OK


def test_missing_tag_is_tracking_not_performance():
    g = warm()
    feed(g, 24, A=Hour(25, 50, 0, 2))
    assert g.campaigns["A"].health is Health.TRACKING
    assert g.campaigns["A"].budget == 600  # unknown is not the same as bad


def test_tracking_trip_returns_to_the_budget_before_the_bad_data():
    g = warm()
    g.request("A", 700)  # a raise made on bad numbers...
    feed(g, 24, A=Hour(30, 50, 4, 2))
    assert g.campaigns["A"].budget == 600  # ...is undone


def test_broken_page_moves_money_to_the_healthy_campaign():
    g = warm()
    feed(g, 24, A=Hour(25, 50, 0, 0))
    a, b = g.campaigns["A"], g.campaigns["B"]
    assert a.health is Health.PERFORMANCE and a.budget == pytest.approx(120)
    assert b.budget == pytest.approx(720)  # still limited to +20%, so some money is simply not spent


def test_breakers_close_after_recovery():
    g = warm()
    feed(g, 24, A=Hour(25, 50, 4, 2))
    feed(g, 24)
    assert g.campaigns["A"].health is Health.OK
    feed(g, 24, A=Hour(25, 50, 0, 0))
    assert g.campaigns["A"].health is Health.PERFORMANCE
    feed(g, 48)
    assert g.campaigns["A"].health is Health.OK and g.campaigns["A"].budget == pytest.approx(600)


def test_a_person_can_override():
    g = warm()
    feed(g, 24, A=Hour(25, 50, 4, 2))
    g.override("A", 500)
    assert g.request("A", 550).status is Status.APPROVED


@pytest.mark.parametrize("bad", [-1, float("nan"), float("inf")])
def test_nonsense_budgets_are_refused(bad):
    with pytest.raises(ValueError):
        warm().request("A", bad)


def test_missing_campaign_results_are_refused():
    with pytest.raises(ValueError, match="missing"):
        warm().record_hour({"A": GOOD})


def test_poisson_tail_matches_simulation_and_large_means():
    draws = np.random.default_rng(0).poisson(10, 200_000)
    assert _poisson_cdf(5, 10) == pytest.approx((draws <= 5).mean(), abs=0.003)
    assert 0.45 < _poisson_cdf(2000, 2000) < 0.55
