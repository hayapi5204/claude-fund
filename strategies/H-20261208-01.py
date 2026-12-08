"""H-20261208-01: SPY long while 5-day realized vol of log returns < 1%/day, else flat.

Rule (journal/H-20261208-01.json): rv5_t = np.log(close).diff().rolling(5).std(ddof=1);
signal_t = +1 if rv5_t < 0.01 (strict), else 0; NaN rv5 -> 0. Long/flat only.
Decided at the close; research/backtest.py fills at the next open.
"""
import numpy as np
import pandas as pd


def signal(bars):
    close = bars["close"].astype(float)
    rv5 = np.log(close).diff().rolling(5).std(ddof=1)
    sig = (rv5 < 0.01).astype(float)  # NaN < 0.01 is False -> 0
    return pd.Series(sig.values, index=bars.index, dtype=float)
