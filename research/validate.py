"""Data checks of Section IV-B. A file that fails is quarantined and logged
so the morning brief can name it.

Usage: python research/validate.py data/raw/SPY_1d.csv [--ref data/raw/SPY_1d.csv]
"""
import json, os, shutil, sys
from datetime import datetime, timezone
import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
JUMP_SD = 10      # price jump beyond ten standard deviations
VOL_WIN = 60      # window for the standard deviation


def check(df, actions=None, ref_index=None):
    """Return a list of problems (empty list = clean)."""
    problems = []
    idx = df.index
    if not idx.is_monotonic_increasing or idx.has_duplicates:
        problems.append("timestamps do not only move forward")
    cols = [c for c in ("open", "high", "low", "close") if c in df]
    if df[cols].isna().any().any():
        problems.append(f"missing prices on {int(df[cols].isna().any(axis=1).sum())} rows")
    if (df[cols] <= 0).any().any():
        problems.append("non-positive price")
    if "volume" in df and (df["volume"] < 0).any():
        problems.append(f"negative volume on {int((df['volume'] < 0).sum())} rows")
    if {"high", "low"} <= set(df) and (df["high"] < df["low"]).any():
        problems.append("high below low")

    # Gaps: compare with a reference trading calendar when one is given,
    # otherwise flag any gap of more than 3 business days (allows holidays).
    if ref_index is not None and len(idx):
        ref = ref_index[(ref_index >= idx[0]) & (ref_index <= idx[-1])]
        missing = ref.difference(idx)
        if len(missing):
            problems.append(f"{len(missing)} missing sessions, first {missing[0].date()}")
    elif len(idx) > 1:
        bd = np.busday_count(idx[:-1].values.astype("datetime64[D]"),
                             idx[1:].values.astype("datetime64[D]"))
        if (bd > 3).any():
            i = int(np.argmax(bd > 3))
            problems.append(f"gap longer than a session after {idx[i].date()}")

    # Jumps without a matching split or dividend.
    lr = np.log(df["close"]).diff()
    sd = lr.rolling(VOL_WIN, min_periods=20).std().shift(1)
    jumps = lr[(lr.abs() > JUMP_SD * sd)]
    if actions is not None and len(actions):
        jumps = jumps[~jumps.index.normalize().isin(actions.index.normalize())]
    if len(jumps):
        problems.append(f"{len(jumps)} price jumps beyond {JUMP_SD} sd with no split/dividend, "
                        f"first {jumps.index[0].date()}")
    return problems


RATE_MIN, RATE_MAX = -1.0, 25.0   # annual %, sanity band for a T-bill yield


def check_rate(df):
    """Checks for a cash-rate file (columns rate, daily)."""
    problems = []
    if not df.index.is_monotonic_increasing or df.index.has_duplicates:
        problems.append("timestamps do not only move forward")
    if df["rate"].isna().any():
        problems.append(f"missing rate on {int(df['rate'].isna().sum())} rows")
    bad = df[(df["rate"] < RATE_MIN) | (df["rate"] > RATE_MAX)]
    if len(bad):
        problems.append(f"rate outside [{RATE_MIN}, {RATE_MAX}]% on {len(bad)} rows, "
                        f"first {bad.index[0].date()}")
    return problems


def _quarantine(path, problems):
    qdir = os.path.join(ROOT, "data", "quarantine"); os.makedirs(qdir, exist_ok=True)
    shutil.move(path, os.path.join(qdir, os.path.basename(path)))
    ts = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    rec = {"id": f"quarantine-{os.path.basename(path)}", "author": "data-pipeline",
           "inputs": [os.path.relpath(path, ROOT)], "verdict": "QUARANTINED",
           "problems": problems, "ts": ts}
    with open(os.path.join(ROOT, "journal", f"quarantine-{ts.replace(':', '')}-"
                           f"{os.path.basename(path)}.json"), "w") as f:
        json.dump(rec, f, indent=2)


def validate_rate_file(path):
    problems = check_rate(pd.read_csv(path, index_col=0, parse_dates=True))
    if problems:
        _quarantine(path, problems)
    return problems


def validate_file(path, ref_path=None):
    df = pd.read_csv(path, index_col=0, parse_dates=True)
    act_path = path.replace("_1d.csv", "_actions.csv")
    actions = (pd.read_csv(act_path, index_col=0, parse_dates=True)
               if os.path.exists(act_path) else None)
    ref = (pd.read_csv(ref_path, index_col=0, parse_dates=True).index
           if ref_path and os.path.abspath(ref_path) != os.path.abspath(path) else None)
    problems = check(df, actions, ref)
    if problems:
        _quarantine(path, problems)
    return problems


if __name__ == "__main__":
    ref = sys.argv[sys.argv.index("--ref") + 1] if "--ref" in sys.argv else None
    p = validate_file(sys.argv[1], ref)
    print("OK" if not p else "QUARANTINED: " + "; ".join(p))
    sys.exit(1 if p else 0)
