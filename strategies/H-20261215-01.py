"""H-20261215-01: TLT weekly 4-week trend (Wednesday-sampled), long/flat.

Rule (journal/H-20261215-01.json): on each Wednesday bar d, base = close of the
most recent bar dated on or before d - 28 calendar days; state = +1 if base is
defined and close_d / base - 1 > 0 (strict), else 0. State carries on other
bars. Decided at the close; research/backtest.py fills at the next open.
Uses only closes and dates up to bar t.
"""
import numpy as np
import pandas as pd


def signal(bars):
    idx = pd.DatetimeIndex(bars.index)
    if idx.tz is not None:
        idx = idx.tz_convert("UTC").tz_localize(None)
    d = idx.normalize().values.astype("datetime64[D]")
    weekday = pd.DatetimeIndex(d).weekday.values
    close = bars["close"].astype(float).values
    sig = np.zeros(len(close))
    state = 0.0
    for i in range(len(close)):
        if weekday[i] == 2:
            j = np.searchsorted(d[: i + 1], d[i] - np.timedelta64(28, "D"), side="right") - 1
            if j < 0 or np.isnan(close[j]) or np.isnan(close[i]):
                state = 0.0
            else:
                state = 1.0 if close[i] / close[j] - 1 > 0 else 0.0
        sig[i] = state
    return pd.Series(sig, index=bars.index, dtype=float)
