import pandas as pd

from fplscout.backtest.strategies import make_rules


def test_starts_weight_prefers_the_nailed_starter():
    # code 1 starts every week; code 2 was benched in GW2 and starts GW3, the
    # decision week, which a leak-free rule must not see
    history = pd.DataFrame({
        "gw": [1, 1, 2, 2, 3, 3], "code": [1, 2, 1, 2, 1, 2], "starts": [1, 1, 1, 0, 1, 1],
    })

    def universe():
        return pd.DataFrame({"code": [1, 2], "total_ev": [1.0, 1.0], "cap_ev": [5.0, 1.0]})

    rule = make_rules(history)["starts_w50"]
    out = rule(3, universe())
    assert out["total_ev"].tolist() == [1.0, 0.75]  # (1 - .5) + .5 * share
    assert out["cap_ev"].tolist() == [5.0, 0.75]
    assert rule(1, universe())["total_ev"].tolist() == [1.0, 1.0]  # no history yet
