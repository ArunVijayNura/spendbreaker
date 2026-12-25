import pandas as pd

from spendbreaker.guard import Health
from spendbreaker.simulate import SETUPS, Scenario, profit, run


def test_runs_are_repeatable():
    a, _ = run(Scenario(), SETUPS["With SpendBreaker"], seed=3)
    b, _ = run(Scenario(), SETUPS["With SpendBreaker"], seed=3)
    pd.testing.assert_frame_equal(a, b)


def test_double_counting_makes_the_unguarded_bidder_overspend():
    sc = Scenario("double", days=7)
    alone, _ = run(sc, SETUPS["AI bidder alone"], seed=1)
    safe, guard = run(sc, SETUPS["With SpendBreaker"], seed=1)
    peak = lambda d: d[d["campaign"] == "Social"]["budget"].max()  # noqa: E731
    assert peak(alone) > 3 * peak(safe)
    assert profit(safe) > profit(alone)
    assert any(e is Health.TRACKING for _, e in guard.campaigns["Social"].events)


def test_monthly_cap_holds():
    df, guard = run(Scenario("double", days=7), SETUPS["With SpendBreaker"], seed=2)
    assert df["spend"].sum() <= guard.policy.monthly_cap
