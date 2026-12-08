import os, sys
import numpy as np
import pandas as pd
import pytest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "research"))
from backtest import backtest
from gates import lookahead_ok, round_trips


def bars(opens):
    idx = pd.date_range("2020-01-01", periods=len(opens), freq="B", tz="UTC")
    return pd.DataFrame({"open": opens, "close": opens}, index=idx)


def test_next_bar_fill():
    # Signal goes long at the close of bar 1. The first return earned is
    # open[2] -> open[3]; the jump open[1] -> open[2] must not be captured.
    b = bars([100, 100, 200, 220, 220])
    sig = pd.Series([0, 1, 1, 1, 1], index=b.index, dtype=float)
    r = backtest(b, sig, 0, 0)
    assert r.iloc[1] == 0               # bar 1: still flat
    assert r.iloc[2] == pytest.approx(0.10)   # bar 2: 200 -> 220
    assert r.sum() == pytest.approx(0.10)


def test_cost_model_one_entry():
    b = bars([100.0] * 5)
    sig = pd.Series([1.0] * 5, index=b.index)
    r = backtest(b, sig, 5, 5)
    # one unit of turnover on entry costs (5 + 5) bps
    assert r.sum() == pytest.approx(-0.001)


def test_cost_model_flip_costs_double():
    b = bars([100.0] * 6)
    sig = pd.Series([1, 1, -1, -1, -1, -1], index=b.index, dtype=float)
    r = backtest(b, sig, 5, 5)
    # entry (1 unit) + flip long->short (2 units) = 3 units * 10 bps
    assert r.sum() == pytest.approx(-0.003)


def test_round_trips_and_lookahead_detector():
    b = bars(list(np.linspace(100, 150, 60)))
    alt = pd.Series([1.0, -1.0] * 30, index=b.index)
    assert round_trips(alt) >= 29
    honest = lambda x: (x["close"].diff() > 0).astype(float)
    cheat = lambda x: (x["close"].shift(-1) > x["close"]).astype(float)
    assert lookahead_ok(honest, b)
    b2 = bars(list(100 + np.sin(np.arange(60))))
    assert not lookahead_ok(cheat, b2)
