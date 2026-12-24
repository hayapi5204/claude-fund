import json, os, sys
import numpy as np
import pandas as pd
import pytest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "research"))
from context import as_of
from data import add_available_at
from gates import excess_sharpe, lookahead_ok, run_gates
from market_calendar import market_closures
from validate import check_rate

ROOT = os.path.join(os.path.dirname(__file__), "..")


def bars(n=300, seed=0, start="2020-01-01"):
    rng = np.random.default_rng(seed)
    idx = pd.bdate_range(start, periods=n, tz="UTC")
    c = 100 * np.exp(np.cumsum(rng.normal(0.0003, 0.01, n)))
    return add_available_at(pd.DataFrame({"open": c, "high": c, "low": c,
                                          "close": c, "volume": 1e6}, index=idx))


def test_known_closures():
    c = set(market_closures("2006-01-01", "2026-12-31")["date"].astype(str))
    for d in ["2012-10-29", "2012-10-30", "2018-12-05", "2025-01-09",   # special
              "2022-06-20", "2026-04-03", "2021-12-24", "2026-07-03"]:  # rules
        assert d in c
    assert "2022-12-30" not in c        # Sat New Year: NYSE stays open on Friday
    assert "2021-06-18" not in c        # Juneteenth starts 2022


def test_closures_match_spy_sessions():
    p = os.path.join(ROOT, "data", "raw", "SPY_1d.csv")
    if not os.path.exists(p):
        pytest.skip("no SPY data")
    idx = pd.read_csv(p, index_col=0, parse_dates=True).index.tz_localize(None).normalize()
    missing = set(pd.bdate_range(idx[0], idx[-1]).difference(idx).date)
    cal = {d for d in pd.to_datetime(market_closures("2006-01-01")["date"]).dt.date
           if idx[0].date() <= d <= idx[-1].date()}
    assert missing == cal


def test_as_of_drops_later_rows():
    a, b = bars(), bars(seed=1)
    cut = as_of({"B": b}, a.iloc[:100])["B"]
    assert cut.index[-1] == a.index[99]


def test_cross_symbol_lookahead_caught_and_clean_passes():
    a, b = bars(), bars(seed=1)
    full = {"B": b}

    def cheat(x):                       # peeks at B's next close: look-ahead
        bb = as_of(full, x)["B"]["close"].reindex(x.index)
        return (bb.shift(-1) > bb).astype(float)

    def clean(x):
        bb = as_of(full, x)["B"]["close"].reindex(x.index)
        return (bb > bb.rolling(20).mean()).astype(float)
    assert lookahead_ok(cheat, a) is False
    assert lookahead_ok(clean, a) is True


def test_excess_sharpe_below_plain_with_positive_cash():
    a = bars()
    daily = a["close"].pct_change().dropna()
    cash = pd.Series(0.0002, index=a.index.normalize())
    assert excess_sharpe(daily, cash) < excess_sharpe(daily, cash * 0)
    assert excess_sharpe(daily, None) is None


def test_rate_check():
    idx = pd.bdate_range("2020-01-01", periods=5, tz="UTC")
    ok = pd.DataFrame({"rate": [1.0, 1.1, 0.0, -0.05, 2.0]}, index=idx)
    assert check_rate(ok) == []
    bad = ok.copy(); bad.iloc[2, 0] = 40.0
    assert any("outside" in p for p in check_rate(bad))


def test_baseline_files_do_not_count_as_trials(tmp_path):
    (tmp_path / "baseline-SPY.json").write_text(json.dumps({"annual_sharpe": 0.6}))
    res = run_gates(lambda x: pd.Series(1.0, index=x.index), bars(), str(tmp_path),
                    cash_rate=None)
    assert res["n_trials_to_date"] == 1
