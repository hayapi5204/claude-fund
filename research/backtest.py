import numpy as np
import pandas as pd
from scipy.stats import norm, skew, kurtosis
from panel import check_weights, traded

def backtest(bars, signal, fee_bps=5, slip_bps=5):
    if isinstance(bars, dict):        # several symbols: research/panel.py
        return backtest_panel(bars, signal, fee_bps, slip_bps)
    # signal: +1 long, 0 flat, -1 short, set at close
    pos = signal.shift(1).fillna(0)   # act next open
    r = bars["open"].shift(-1) / bars["open"] - 1
    turnover = pos.diff().abs().fillna(pos.abs())
    cost = turnover * (fee_bps + slip_bps) / 1e4
    return (pos * r - cost).dropna()

def backtest_panel(panel, weights, fee_bps=5, slip_bps=5):
    """Same fills and cost per unit traded as backtest(), on a table of weights.
    Weights drift with prices between opens, so holding them constant means
    trading every day; that turnover is charged too. For a single symbol held
    0 or 1 the result equals backtest()."""
    check_weights(weights, panel)
    has_bar = traded(panel)
    opens = pd.DataFrame({s: b["open"] for s, b in panel.items()})
    closes = pd.DataFrame({s: b["close"] for s, b in panel.items()})
    # A symbol's last bar has no next open: it is sold at that bar's close.
    r = (opens.shift(-1).fillna(closes) / opens - 1).fillna(0)
    pos = weights.shift(1).fillna(0).where(has_bar, 0.0)   # act next open
    gross = (pos * r).sum(axis=1)
    drifted = (pos * (1 + r)).div(1 + gross, axis=0).shift(1).fillna(0)
    turnover = (pos - drifted).abs().sum(axis=1)
    cost = turnover * (fee_bps + slip_bps) / 1e4
    return (gross - cost).iloc[:-1]   # the last session has no next open yet

def deflated_sharpe(daily, n_trials, sr_var):
    sr, g = daily.mean() / daily.std(), 0.5772
    sr0 = np.sqrt(sr_var) * ((1 - g) * norm.ppf(1 - 1/n_trials)
        + g * norm.ppf(1 - 1/(n_trials * np.e)))
    g3, g4 = skew(daily), kurtosis(daily, fisher=False)
    z = (sr - sr0) * np.sqrt(len(daily) - 1) / np.sqrt(
        1 - g3 * sr + (g4 - 1) / 4 * sr**2)
    return norm.cdf(z)   # gate: >= 0.95
