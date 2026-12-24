import json, os, sys
import numpy as np
import pandas as pd
import pytest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "research"))
import paper_trader as pt
import run_gates as rg
from backtest import backtest
from gates import lookahead_ok, round_trips, run_gates
from panel import align, load_panel
from test_paper_trader import NOW, Fake, setup

GATES = ["no_lookahead", "sample_size", "costs_x2", "unseen_data",
         "walk_forward", "significance", "selection_bias"]
STRATEGY = '''import pandas as pd
SYMBOLS = ["SPY", "TLT"]
def signal(panel):
    up = panel["SPY"]["close"].diff(20) > panel["TLT"]["close"].diff(20)
    return pd.DataFrame({"SPY": up * 0.5, "TLT": ~up * 0.5})
'''


def bars(opens, start="2020-01-01"):
    idx = pd.bdate_range(start, periods=len(opens), tz="UTC")
    o = np.asarray(opens, dtype=float)
    return pd.DataFrame({"open": o, "close": o}, index=idx)


def walk(n=600, seed=0):
    return bars(100 * np.exp(np.cumsum(np.random.default_rng(seed).normal(0.0003, 0.01, n))))


def table(panel, **cols):
    return pd.DataFrame(cols, index=next(iter(panel.values())).index, dtype=float)


def test_one_symbol_held_matches_single_backtest():
    a, b = walk(), walk(seed=1)
    sig = (a["close"].diff(5) > 0).astype(float)
    p = align({"A": a, "B": b})
    pd.testing.assert_series_equal(backtest(p, table(p, A=sig, B=0.0)), backtest(a, sig),
                                   check_names=False, check_freq=False)
    assert round_trips(table(p, A=sig, B=0.0)) == round_trips(sig)


def test_next_open_fill_and_switch_cost():
    p = align({"A": bars([100, 100, 200, 200, 200]), "B": bars([100, 100, 100, 100, 110])})
    r = backtest(p, table(p, A=[1, 1, 0, 0, 0], B=[0, 0, 1, 1, 1]), 5, 5)
    # in A from open 1 (100 -> 200), switch at open 3: sell 1 + buy 1 = 2 units
    assert r.tolist() == pytest.approx([0, 1 - 0.001, 0, 0.10 - 0.002])


def test_holding_weights_constant_pays_for_rebalancing():
    p = align({"A": bars([100, 100, 200, 200]), "B": bars([100] * 4)})
    r = backtest(p, table(p, A=[.5] * 4, B=[.5] * 4), 5, 5)
    # A doubles: weights drift to 2/3 and 1/3, so 1/3 of capital is traded back
    assert r.iloc[2] == pytest.approx(-0.001 / 3)


def test_round_trips_count_capital_not_orders():
    p = align({"A": walk(5), "B": walk(5)})
    # everything from A to B and back: 1 in + 2 + 2 = 5 units
    assert round_trips(table(p, A=[1, 0, 1, 1, 1], B=[0, 1, 0, 0, 0])) == 2
    assert round_trips(table(p, A=[.5, 0, .5, 0, 0], B=[.5, 0, .5, 0, 0])) == 2


def test_delisted_symbol_sold_at_last_close_without_cutting_the_sample():
    gone = bars([100, 100, 100]); gone.loc[gone.index[-1], "close"] = 50.0
    p = align({"A": bars([100] * 6), "GONE": gone})
    w = table(p, A=0.0, GONE=[1, 1, 1, 0, 0, 0])
    r = backtest(p, w, 5, 5)
    assert len(r) == 5
    assert r.tolist() == pytest.approx([0, -0.001, -0.5, -0.001, 0])
    with pytest.raises(ValueError, match="no bar"):
        backtest(p, table(p, A=0.0, GONE=1.0))


@pytest.mark.parametrize("a, b, why", [
    (0.8, -0.8, "more than 1"), (np.nan, 0.0, "NaN")])
def test_bad_weights_rejected(a, b, why):
    p = align({"A": walk(10), "B": walk(10)})
    with pytest.raises(ValueError, match=why):
        backtest(p, table(p, A=a, B=b))


def test_lookahead_through_the_other_symbol_is_caught():
    p = align({"A": walk(), "B": walk(seed=1)})

    def rule(shift):
        def signal(panel):
            up = panel["B"]["close"].shift(shift).diff() > 0
            return pd.DataFrame({"A": up.astype(float), "B": 0.0})
        return signal
    assert lookahead_ok(rule(0), p)
    assert not lookahead_ok(rule(-1), p)


def write(root, **symbols):
    for s, b in symbols.items():
        b.assign(high=b["close"], low=b["close"], volume=1e6).to_csv(
            root / "data" / "raw" / f"{s}_1d.csv")


@pytest.fixture
def root(tmp_path, monkeypatch):
    setup(tmp_path, monkeypatch)
    (tmp_path / "data/universe.csv").write_text(
        "symbol,start,end,note\nSPY,1993-01-29,,\nTLT,2002-07-30,,\n")
    (tmp_path / "strategies/X.py").write_text(STRATEGY)
    spy = pd.read_csv(tmp_path / "data/raw/SPY_1d.csv", index_col=0, parse_dates=True)
    tlt = spy * np.exp(np.random.default_rng(2).normal(0, 0.01, len(spy))).cumprod()[:, None]
    tlt.to_csv(tmp_path / "data/raw/TLT_1d.csv")
    return tmp_path


def test_load_panel_tells_stale_from_delisted(root):
    p = root / "data/raw/TLT_1d.csv"
    pd.read_csv(p, index_col=0).iloc[:-5].to_csv(p)
    with pytest.raises(ValueError, match="no end date"):
        load_panel(["SPY", "TLT"], root)
    u = root / "data/universe.csv"
    u.write_text(u.read_text().replace("2002-07-30,,", "2002-07-30,2026-12-01,"))
    assert load_panel(["SPY", "TLT"], root)["TLT"]["open"].isna().sum() == 5
    p.unlink()
    with pytest.raises(FileNotFoundError):
        load_panel(["SPY", "TLT"], root)


def test_run_gates_writes_a_verdict_that_counts_as_a_trial(root, monkeypatch):
    monkeypatch.setattr(rg, "ROOT", str(root))
    monkeypatch.setattr(rg, "load_panel", lambda s: load_panel(s, root))
    monkeypatch.setattr(rg, "panel_path", lambda s: str(root / f"data/raw/{s}_1d.csv"))
    path = str(root / "strategies/X.py")
    with pytest.raises(SystemExit):
        rg.main(path, str(root / "data/raw/SPY_1d.csv"), "X")
    rg.main(path, "panel", "X")
    rec = json.load(open(root / "journal/X.json"))
    assert [g["gate"] for g in rec["gates"]] == GATES
    assert rec["inputs"] == ["data/raw/SPY_1d.csv", "data/raw/TLT_1d.csv", "strategies/X.py"]
    assert rec["n_trials_to_date"] == 1
    rg.main(path, "panel", "X2")
    assert json.load(open(root / "journal/X2.json"))["n_trials_to_date"] == 2


def paper(root, baseline=False):
    if not baseline:
        (root / "schedule/baseline.json").write_text("[]")
    (root / "registry/approved.json").write_text(json.dumps(
        [{"id": "X", "symbols": ["SPY", "TLT"], "strategy": "strategies/X.py",
          "stage": "paper", "mu": 0.5}]))


def test_paper_trader_sizes_the_strategy_as_a_whole(root):
    paper(root); api = Fake()
    rec = pt.run(api, NOW)
    assert rec["action"] == "trade" and len(api.sent) == 1     # one of the two is held
    assert sum(abs(d["target_notional"]) for d in rec["targets"]) <= 0.5 * 30000 + 1


def test_paper_trader_blocks_on_missing_data_but_can_still_flatten(root):
    paper(root, baseline=True); (root / "data/raw/TLT_1d.csv").unlink()
    held = [{"symbol": "SPY", "qty": "10", "market_value": "5000"}]
    api = Fake(positions=held); rec = pt.run(api, NOW)
    assert rec["action"] == "block_trading" and api.sent == []
    (root / "journal/equity_peak.json").write_text('{"peak": 200000}')
    api = Fake(positions=held); rec = pt.run(api, NOW)
    assert rec["action"] == "flatten" and api.sent == [("SPY", 10, "sell")]
