"""H-20261211-02: SPY weekly reversal (Wednesday-sampled), long/flat.

Rule (journal/H-20261211-02.json): d = date part of the bar's UTC index.
Decision bars are bars with d.weekday() == 2 (Wednesday). On a decision bar,
base = close of the most recent bar dated on or before d - 7 calendar days
(undefined if no such bar); r_w = close_d / base - 1.
State machine in date order, state starts at 0. On a decision bar:
state = +1 if base is defined and r_w < 0 (strict), else 0 (r_w == 0, an
undefined base or a NaN close/base all give 0). On other bars the state carries.
signal_t = state_t. Long/flat only; no threshold, stop, filter or scaling.
Uses the adjusted closes exactly as stored in data/raw/SPY_1d.csv; no
re-adjustment, no actions file. Decided at the close; research/backtest.py
fills at the next open. Uses only closes and dates up to bar t.
"""
import numpy as np
import pandas as pd


def signal(bars):
    idx = bars.index
    if getattr(idx, "tz", None) is not None:
        idx_utc = idx.tz_convert("UTC").tz_localize(None)
    else:
        idx_utc = pd.DatetimeIndex(idx)
    d = idx_utc.normalize().values.astype("datetime64[D]")
    weekday = pd.DatetimeIndex(d).weekday.values

    close = bars["close"].astype(float).values
    n = len(close)
    sig = np.zeros(n, dtype=float)

    state = 0.0
    for i in range(n):
        if weekday[i] == 2:
            cutoff = d[i] - np.timedelta64(7, "D")
            # last bar (at or before i) dated on or before cutoff
            j = np.searchsorted(d[: i + 1], cutoff, side="right") - 1
            if j < 0:
                state = 0.0
            else:
                base = close[j]
                c = close[i]
                if np.isnan(base) or np.isnan(c):
                    state = 0.0
                else:
                    r_w = c / base - 1
                    state = 1.0 if r_w < 0 else 0.0
        sig[i] = state

    return pd.Series(sig, index=bars.index, dtype=float)
