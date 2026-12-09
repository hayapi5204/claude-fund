"""H-20261209-01: GLD long while close > close 63 bars earlier, else flat.

Rule (journal/H-20261209-01.json): mom63_t = close / close.shift(63) - 1;
signal_t = +1 if mom63_t > 0 (strict, i.e. close_t > close_{t-63}), else 0;
NaN mom63 (first 63 bars) -> 0. Long/flat only, no band, delay, stop or scaling.
Decided at the close; research/backtest.py fills at the next open.
"""
import pandas as pd


def signal(bars):
    close = bars["close"].astype(float)
    mom63 = close / close.shift(63) - 1
    sig = (mom63 > 0).astype(float)  # NaN > 0 is False -> 0
    return pd.Series(sig.values, index=bars.index, dtype=float)
