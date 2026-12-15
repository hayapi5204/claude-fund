"""Extra inputs for a strategy: other symbols, the cash rate and the market
calendar, always cut to what was public at the strategy's current bar.

A strategy that needs them declares, at module level,

    INPUTS = ["IEF", "RATE", "CALENDAR"]

and defines signal(bars, inputs) instead of signal(bars). `inputs` maps each
name to a DataFrame:
  - a symbol (any row of data/universe.csv): its bars from data/raw/<SYM>_1d.csv
  - "RATE": data/raw/RATE_IRX_1d.csv (columns rate in annual %, daily)
  - "CALENDAR": data/raw/calendar.csv (date, event, detail, available_at)
Rows are kept only if their available_at is at or before the available_at of
the last row of `bars`, so the gates' truncation test also covers these
inputs. Files are read from data/raw/ only, never from data/quarantine/.
"""
import os
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RAW = os.path.join(ROOT, "data", "raw")
SPECIAL = {"RATE": "RATE_IRX_1d.csv", "CALENDAR": "calendar.csv"}


def input_path(name):
    return os.path.join(RAW, SPECIAL.get(name, f"{name}_1d.csv"))


def load_inputs(names):
    out = {}
    for n in names:
        p = input_path(n)
        if not os.path.exists(p):
            raise FileNotFoundError(f"input {n}: {os.path.relpath(p, ROOT)} is missing "
                                    "(not fetched, or quarantined)")
        if n == "CALENDAR":
            df = pd.read_csv(p, parse_dates=["date"])
        else:
            df = pd.read_csv(p, index_col=0, parse_dates=True)
        out[n] = df
    return out


def _cutoff(bars):
    if "available_at" in bars and len(bars):
        return pd.Timestamp(bars["available_at"].iloc[-1])
    last = pd.Timestamp(bars.index[-1])
    last = last.tz_localize("UTC") if last.tz is None else last.tz_convert("UTC")
    return (last.tz_localize(None).normalize() + pd.Timedelta(hours=16)) \
        .tz_localize("America/New_York").tz_convert("UTC")


def as_of(inputs, bars):
    """Each input cut to rows public by the close of the last bar."""
    cut = _cutoff(bars)
    out = {}
    for n, df in inputs.items():
        avail = pd.to_datetime(df["available_at"], utc=True)
        out[n] = df[(avail <= cut).values]
    return out


def bind(signal_fn, names):
    """Turn signal(bars, inputs) into strategy(bars) for the gates."""
    full = load_inputs(names)

    def strategy(bars):
        return signal_fn(bars, as_of(full, bars))
    strategy.input_files = [os.path.relpath(input_path(n), ROOT) for n in names]
    return strategy
