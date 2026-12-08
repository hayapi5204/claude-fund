"""Data pipeline of Section IV-A.

- Daily bars from yfinance, adjusted for splits and dividends (auto_adjust).
- Splits and dividends saved next to the bars, for the jump check.
- Every row gets `available_at`: the 16:00 New York close, in UTC.
- The universe comes from data/universe.csv, which keeps delisted symbols.
  A symbol whose history the free source no longer has is logged, not dropped
  silently, so survivorship bias stays visible.
- Each file is validated before any agent reads it (research/validate.py).

Usage: python research/data.py [start=2006-01-01]
"""
import json, os, sys
from datetime import datetime, timezone
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from validate import validate_file

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RAW = os.path.join(ROOT, "data", "raw")


def add_available_at(df):
    close_ny = (df.index.tz_localize(None).normalize() + pd.Timedelta(hours=16))
    df["available_at"] = (close_ny.tz_localize("America/New_York")
                          .tz_convert("UTC").strftime("%Y-%m-%dT%H:%M:%SZ"))
    return df


def drop_unfinished(df, now=None):
    """Drop today's bar while the New York session is still open: during
    trading hours the source returns a partial bar that must not feed a signal."""
    now = now or pd.Timestamp.now(tz="America/New_York")
    now = now.tz_convert("America/New_York")
    if len(df) and df.index[-1].date() == now.date() and now.hour < 16:
        return df.iloc[:-1]
    return df


def fetch(symbol, start, end=None):
    import yfinance as yf
    t = yf.Ticker(symbol)
    df = t.history(start=start, end=end, auto_adjust=True, actions=True)
    if df.empty:
        return None, None
    df = drop_unfinished(df)
    df.index = df.index.tz_localize(None).tz_localize("UTC")
    df.index.name = "date"
    df.columns = [c.lower().replace(" ", "_") for c in df.columns]
    actions = df[["dividends", "stock_splits"]]
    actions = actions[(actions != 0).any(axis=1)]
    bars = add_available_at(df[["open", "high", "low", "close", "volume"]].copy())
    return bars, actions


def main(start="2006-01-01"):
    os.makedirs(RAW, exist_ok=True)
    uni = pd.read_csv(os.path.join(ROOT, "data", "universe.csv"))
    report = {"fetched": [], "quarantined": {}, "unavailable": []}
    ref = os.path.join(RAW, "SPY_1d.csv")
    for _, row in uni.iterrows():
        s = row["symbol"]
        end = row["end"] if isinstance(row["end"], str) and row["end"] else None
        bars, actions = fetch(s, start, end)
        if bars is None:
            report["unavailable"].append(s)   # often a delisted symbol
            continue
        path = os.path.join(RAW, f"{s}_1d.csv")
        bars.to_csv(path); actions.to_csv(os.path.join(RAW, f"{s}_actions.csv"))
        problems = validate_file(path, ref if os.path.exists(ref) else None)
        if problems:
            report["quarantined"][s] = problems
        else:
            report["fetched"].append(s)
    ts = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    with open(os.path.join(ROOT, "journal", f"data-{ts.replace(':', '')}.json"), "w") as f:
        json.dump({"id": "data-refresh", "author": "data-pipeline", **report, "ts": ts}, f, indent=2)
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main(*sys.argv[1:])
