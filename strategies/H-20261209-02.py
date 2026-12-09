"""H-20261209-02: TLT month-end. Long when 1 to 5 weekdays remain in the month after
today (6th-last through 2nd-last weekday), else flat.

Rule (journal/H-20261209-02.json): d = date part of the bar's UTC index;
m1 = first day of the month after d's month; wd_left = np.busday_count(d + 1 day, m1);
signal = +1 if 1 <= wd_left <= 5, else 0. Default weekmask, no holidays.
Uses no prices; depends only on each bar's own date. Long/flat only.
Decided at the close; research/backtest.py fills at the next open, so the position
is held from the open of the 5th-last weekday to the first open of the next month.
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
    m1 = (d.astype("datetime64[M]") + 1).astype("datetime64[D]")
    d1 = d + np.timedelta64(1, "D")
    wd_left = np.busday_count(d1, m1)
    sig = ((wd_left >= 1) & (wd_left <= 5)).astype(float)
    return pd.Series(sig, index=bars.index, dtype=float)
