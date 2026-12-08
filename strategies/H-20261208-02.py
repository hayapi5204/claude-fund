"""H-20261208-02: QQQ long while close > 50-day SMA (strict), else flat.

Rule (journal/H-20261208-02.json): sma50_t = close.rolling(50).mean() (today included);
signal_t = +1 if close_t > sma50_t, else 0; NaN sma50 -> 0. Long/flat only.
Decided at the close; research/backtest.py fills at the next open.
"""
import pandas as pd


def signal(bars):
    close = bars["close"].astype(float)
    sma50 = close.rolling(50).mean()
    sig = (close > sma50).astype(float)  # comparison with NaN is False -> 0
    return pd.Series(sig.values, index=bars.index, dtype=float)
