"""H-20261211-01: EFA long while close > 100-day SMA (strict), else flat.

Rule (journal/H-20261211-01.json): sma100_t = close.rolling(100).mean() (today included,
default min_periods=100); signal_t = +1 if close_t > sma100_t, else 0; a tie gives 0;
NaN sma100 (first 99 bars) -> 0. Long/flat only. Uses the adjusted closes exactly as
stored in data/raw/EFA_1d.csv; no re-adjustment, no actions file.
Decided at the close; research/backtest.py fills at the next open.
"""
import pandas as pd


def signal(bars):
    close = bars["close"].astype(float)
    sma100 = close.rolling(100).mean()
    sig = (close > sma100).astype(float)  # strict; comparison with NaN is False -> 0
    return pd.Series(sig.values, index=bars.index, dtype=float)
