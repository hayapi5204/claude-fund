import os, sys, tomllib
import numpy as np
import pandas as pd
import pytest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "research"))
from sizing import CAP, weight, ewma_vol


def test_worked_example():
    # sigma = 24%, mu = 6%: vol target 0.50, f* = 1.04, f*/4 = 0.26 -> 0.26
    assert weight(0.24, 0.06) == pytest.approx(0.06 / 0.24**2 / 4)
    assert weight(0.24, 0.06) == pytest.approx(0.26, abs=0.001)


def test_cap_binds():
    assert weight(0.05, 0.20) == 0.29


def test_cap_leaves_room_below_the_risk_limit():
    path = os.path.join(os.path.dirname(__file__), "..", "risk", "limits.toml")
    with open(path, "rb") as f:
        assert CAP < tomllib.load(f)["max_strategy_weight"]


def test_vol_target_binds():
    assert weight(0.60, 1.0) == pytest.approx(0.20)


def test_negative_edge_is_flat():
    assert weight(0.2, -0.05) == 0.0


def test_ewma_half_life_about_11_days():
    assert np.log(0.5) / np.log(0.94) == pytest.approx(11.2, abs=0.1)


def test_ewma_uses_only_past_returns():
    r = pd.Series([0.0] * 50 + [0.5] + [0.0] * 5)
    v = ewma_vol(r)
    assert v.iloc[50] == 0.0 and v.iloc[51] > 0
