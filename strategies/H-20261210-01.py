"""H-20261210-01: SPY month-end rebalancing reversal, long/short/flat.

Rule (journal/H-20261210-01.json): d = date part of the bar's UTC index;
m1 = first day of the month after d's; wd_left = np.busday_count(d + 1 day, m1)
(default weekmask, no holiday list, same as strategies/H-20261208-04.py).
base = last close of the previous calendar month (most recent bar whose
(year, month) is earlier than d's); undefined in the file's first month.
mtd = close_d / base - 1.
Per calendar month, dir starts 'undecided'. The decision bar is the first bar of
the month with wd_left <= 4; on it only: dir = -1 if mtd >= +0.02, +1 if
mtd <= -0.02, else 0 (also 0 if base is undefined). dir is never changed again
that month. signal_d = dir if decided and 1 <= wd_left <= 4, else 0.
No stop, filter or scaling. Decided at the close; research/backtest.py fills at
the next open. Uses only bars up to d.
"""
import numpy as np
import pandas as pd

THRESHOLD = 0.02


def signal(bars):
    idx = bars.index
    if getattr(idx, "tz", None) is not None:
        idx_utc = idx.tz_convert("UTC").tz_localize(None)
    else:
        idx_utc = pd.DatetimeIndex(idx)
    d = idx_utc.normalize().values.astype("datetime64[D]")
    month = d.astype("datetime64[M]")
    m1 = (month + 1).astype("datetime64[D]")
    wd_left = np.busday_count(d + np.timedelta64(1, "D"), m1)

    close = bars["close"].astype(float).values
    n = len(close)
    sig = np.zeros(n, dtype=float)

    base = np.nan          # last close of the previous calendar month
    prev_close = np.nan    # close of the previous bar
    cur_month = None
    direction = None       # None = undecided for the current month

    for i in range(n):
        if cur_month is None or month[i] != cur_month:
            # first bar of a new calendar month
            if cur_month is not None:
                base = prev_close
            cur_month = month[i]
            direction = None
        if direction is None and wd_left[i] <= 4:
            # decision bar
            if np.isnan(base):
                direction = 0.0
            else:
                mtd = close[i] / base - 1
                if mtd >= THRESHOLD:
                    direction = -1.0
                elif mtd <= -THRESHOLD:
                    direction = 1.0
                else:
                    direction = 0.0
        if direction is not None and 1 <= wd_left[i] <= 4:
            sig[i] = direction
        prev_close = close[i]

    return pd.Series(sig, index=bars.index, dtype=float)
