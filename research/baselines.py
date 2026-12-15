"""Buy-and-hold baseline for every symbol, with the same fills and costs as
research/backtest.py, so a long/flat rule can be compared with simply holding.

Baselines are references, not trials: the files carry no `sr_daily` key, so
research/gates.py does not count them in N.

Usage: python research/baselines.py
Writes journal/baseline-<SYMBOL>.json for each symbol in data/raw/.
"""
import json, os, sys
from datetime import datetime, timezone
import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from backtest import backtest
from gates import ann_sharpe, load_cash_rate, excess_sharpe, FEE, SLIP

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def baseline(bars, cash=None):
    sig = pd.Series(1.0, index=bars.index)
    daily = backtest(bars, sig, FEE, SLIP)
    eq = (1 + daily).cumprod()
    held = daily.iloc[int(len(daily) * 0.7):]
    years = len(daily) / 252
    sr = ann_sharpe(daily)
    return {"first": str(daily.index[0].date()), "last": str(daily.index[-1].date()),
            "years": round(years, 2), "annual_sharpe": round(sr, 4),
            "annual_sharpe_excess_cash": excess_sharpe(daily, cash),
            "t": round(sr * np.sqrt(years), 4),
            "total_return": round(float(eq.iloc[-1] - 1), 4),
            "max_drawdown": round(float((eq / eq.cummax() - 1).min()), 4),
            "held_out_sharpe": round(ann_sharpe(held), 4)}


def main():
    uni = pd.read_csv(os.path.join(ROOT, "data", "universe.csv"))
    cash = load_cash_rate(ROOT)
    ts = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    out = {}
    for s in uni["symbol"]:
        p = os.path.join(ROOT, "data", "raw", f"{s}_1d.csv")
        if not os.path.exists(p):          # not fetched or quarantined
            continue
        rec = {"id": f"baseline-{s}", "author": "data-pipeline", "kind": "buy-and-hold baseline",
               "inputs": [os.path.relpath(p, ROOT)],
               **baseline(pd.read_csv(p, index_col=0, parse_dates=True), cash), "ts": ts}
        with open(os.path.join(ROOT, "journal", f"baseline-{s}.json"), "w") as f:
            json.dump(rec, f, indent=2)
        out[s] = rec["annual_sharpe"]
    print(json.dumps(out, indent=2))


if __name__ == "__main__":
    main()
