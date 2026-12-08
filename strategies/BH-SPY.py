"""Baseline: buy and hold. Always long."""
import pandas as pd

def signal(bars):
    return pd.Series(1.0, index=bars.index)
