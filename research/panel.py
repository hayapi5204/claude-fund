"""Several symbols at once, for strategies that rank or combine them.

A multi-symbol strategy declares, at module level,

    SYMBOLS = ["SPY", "TLT"]

and defines signal(panel) instead of signal(bars). `panel` maps each symbol to
its bars; all share one session index, and a session on which a symbol did not
trade (before its first bar, after its delisting) is a row of NaN. signal
returns a DataFrame with that index and one column per symbol, in the order
of SYMBOLS: the weight decided at each close, negative for short. The absolute
weights of a row sum to at most 1; whatever is left is cash.
"""
import os
import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GROSS_TOL = 1e-9


def panel_path(symbol, root=None):
    return os.path.join(root or ROOT, "data", "raw", f"{symbol}_1d.csv")


def align(bars_by_symbol):
    """Put every symbol on the union of the sessions, so that a delisted
    symbol does not cut the sample short for the others."""
    index = None
    for b in bars_by_symbol.values():
        index = b.index if index is None else index.union(b.index)
    panel = {}
    for s, b in bars_by_symbol.items():
        inside = index[(index >= b.index[0]) & (index <= b.index[-1])]
        if len(inside) != len(b):
            raise ValueError(f"{s}: {len(inside) - len(b)} sessions missing between "
                             "its first and last bar")
        panel[s] = b.reindex(index)
    return panel


def load_panel(symbols, root=None):
    """Bars of every symbol from data/raw/, never from data/quarantine/.
    A series that stops early must have an end date in data/universe.csv:
    otherwise the file is stale, not delisted."""
    root = root or ROOT
    symbols = list(symbols)
    if len(symbols) < 2 or len(set(symbols)) != len(symbols):
        raise ValueError("SYMBOLS needs at least two different symbols")
    uni = pd.read_csv(os.path.join(root, "data", "universe.csv")).set_index("symbol")
    bars = {}
    for s in symbols:
        if s not in uni.index:
            raise ValueError(f"{s} is not in data/universe.csv")
        p = panel_path(s, root)
        if not os.path.exists(p):
            raise FileNotFoundError(f"data/raw/{s}_1d.csv is missing (not fetched, or quarantined)")
        bars[s] = pd.read_csv(p, index_col=0, parse_dates=True)
    last = max(b.index[-1] for b in bars.values())
    for s, b in bars.items():
        if b.index[-1] < last and pd.isna(uni.loc[s, "end"]):
            raise ValueError(f"{s} stops on {b.index[-1].date()} but has no end date "
                             "in data/universe.csv")
    return align(bars)


def traded(panel):
    """True where the symbol has a bar."""
    return pd.DataFrame({s: b["open"].notna() for s, b in panel.items()})


def truncate(panel, n):
    return {s: b.iloc[:n] for s, b in panel.items()}


def check_weights(weights, panel):
    """Raise ValueError unless `weights` follows the contract above."""
    has_bar = traded(panel)
    if not isinstance(weights, pd.DataFrame):
        raise ValueError("a multi-symbol signal must return a DataFrame of weights")
    if list(weights.columns) != list(panel) or not weights.index.equals(has_bar.index):
        raise ValueError("weights need the panel's index and one column per symbol, in order")
    if not np.isfinite(weights.to_numpy(dtype=float)).all():
        raise ValueError("weights contain NaN or infinity")
    if (weights.abs().sum(axis=1) > 1 + GROSS_TOL).any():
        raise ValueError("absolute weights sum to more than 1")
    if (weights.ne(0) & ~has_bar).any().any():
        raise ValueError("weight on a session with no bar")
