"""H-20261208-03: QQQ RSI(2) < 10 dip-buy above 200-day SMA, exit on close > 5-day SMA.

Rule (journal/H-20261208-03.json):
  sma200 = close.rolling(200).mean(); sma5 = close.rolling(5).mean()
  d = close.diff(); up = max(d,0); dn = max(-d,0)
  avg_up = up.ewm(alpha=0.5, adjust=False).mean() (same for dn), seeded with first available value
  rsi2 = 100*avg_up/(avg_up+avg_dn), 50 if denominator is 0
State machine from pos=0:
  (a) sma200 NaN -> signal 0, pos stays 0
  (b) pos==1: exit (pos=0) if close > sma5, else stay 1
  (c) pos==0: enter (pos=1) if rsi2 < 10 and close > sma200
  (d) signal = pos. No same-bar re-entry after exit. Long/flat only.
Decided at the close; research/backtest.py fills at the next open.
"""
import numpy as np
import pandas as pd


def signal(bars):
    close = bars["close"].astype(float)
    sma200 = close.rolling(200).mean()
    sma5 = close.rolling(5).mean()
    d = close.diff()
    up = d.clip(lower=0)
    dn = (-d).clip(lower=0)
    # ewm with adjust=False skips the leading NaN and seeds on the first available value
    avg_up = up.ewm(alpha=0.5, adjust=False).mean()
    avg_dn = dn.ewm(alpha=0.5, adjust=False).mean()
    denom = avg_up + avg_dn
    rsi2 = pd.Series(
        np.where(denom == 0, 50.0, 100.0 * avg_up / denom.where(denom != 0, np.nan)),
        index=close.index,
    )

    c = close.values
    s200 = sma200.values
    s5 = sma5.values
    r2 = rsi2.values
    out = np.zeros(len(c), dtype=float)
    pos = 0
    for i in range(len(c)):
        if np.isnan(s200[i]):
            pos = 0
        elif pos == 1:
            if c[i] > s5[i]:
                pos = 0
        else:
            if r2[i] < 10 and c[i] > s200[i]:
                pos = 1
        out[i] = float(pos)
    return pd.Series(out, index=bars.index, dtype=float)
