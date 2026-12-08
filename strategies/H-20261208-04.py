"""H-20261208-04: SPY turn-of-month. Long when <=4 weekdays remain in the month after
today, or today is among the first 2 weekdays of the month; else flat.

Rule (journal/H-20261208-04.json): d = date part of the bar's UTC index;
m0 = first day of d's month, m1 = first day of next month;
wd_num = np.busday_count(m0, d + 1 day); wd_left = np.busday_count(d + 1 day, m1);
signal = +1 if wd_left <= 4 or wd_num <= 2, else 0. Default weekmask, no holidays.
Uses no prices; depends only on each bar's own date. Long/flat only.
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
    m0 = d.astype("datetime64[M]").astype("datetime64[D]")
    m1 = (d.astype("datetime64[M]") + 1).astype("datetime64[D]")
    d1 = d + np.timedelta64(1, "D")
    wd_num = np.busday_count(m0, d1)
    wd_left = np.busday_count(d1, m1)
    sig = ((wd_left <= 4) | (wd_num <= 2)).astype(float)
    return pd.Series(sig, index=bars.index, dtype=float)
