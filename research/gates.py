"""The seven gates of Table IV, computed on top of research/backtest.py.

A strategy file defines `signal(bars) -> pd.Series` (+1/0/-1, decided at
the close). bars is a DataFrame indexed by UTC date with open/high/low/close/volume.
"""
import glob, json, os
import numpy as np
import pandas as pd
from backtest import backtest, deflated_sharpe

FEE, SLIP = 5, 5


def ann_sharpe(daily):
    s = daily.std()
    return float(np.sqrt(252) * daily.mean() / s) if s > 0 else 0.0


def round_trips(signal):
    pos = signal.shift(1).fillna(0)
    return int(pos.diff().abs().fillna(pos.abs()).sum() // 2)


def lookahead_ok(strategy, bars, checks=20):
    """Truncation test: the signal at date t must not change when every
    bar after t is removed."""
    full = strategy(bars)
    for i in np.linspace(len(bars) // 4, len(bars) - 2, checks).astype(int):
        part = strategy(bars.iloc[: i + 1])
        if not np.isclose(part.iloc[-1], full.iloc[i], equal_nan=True):
            return False
    return True


def journal_trials(journal_dir):
    """N and the variance of per-day Sharpe across every trial ever logged."""
    srs = []
    for f in glob.glob(os.path.join(journal_dir, "*.json")):
        try:
            d = json.load(open(f))
        except Exception:
            continue
        if isinstance(d, dict) and "sr_daily" in d:
            srs.append(d["sr_daily"])
    return len(srs), srs


def load_cash_rate(root=None):
    """Per-session cash return from data/raw/RATE_IRX_1d.csv, or None."""
    root = root or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    p = os.path.join(root, "data", "raw", "RATE_IRX_1d.csv")
    if not os.path.exists(p):
        return None
    r = pd.read_csv(p, index_col=0, parse_dates=True)["daily"]
    r.index = r.index.normalize()
    return r


def excess_sharpe(daily, cash):
    """Annual Sharpe of the return above cash. Reported only: the gates of
    Table IV still use the plain Sharpe, so verdicts stay comparable."""
    if cash is None or not len(daily):
        return None
    idx = pd.DatetimeIndex(daily.index).normalize()
    c = cash.reindex(idx, method="ffill").fillna(0).values
    return round(ann_sharpe(pd.Series(daily.values - c)), 4)


def run_gates(strategy, bars, journal_dir, cash_rate="auto"):
    if isinstance(cash_rate, str):
        cash_rate = load_cash_rate()
    sig = strategy(bars)
    daily = backtest(bars, sig, FEE, SLIP)
    years = len(daily) / 252
    sr = ann_sharpe(daily)
    n_prev, srs = journal_trials(journal_dir)
    n = n_prev + 1                                   # this trial counts
    sr_daily = float(daily.mean() / daily.std()) if daily.std() > 0 else 0.0
    allsr = srs + [sr_daily]
    # Variance of per-day Sharpe across trials; with fewer than 2 trials use
    # the sampling variance of a Sharpe estimate under the null, 1/T.
    sr_var = float(np.var(allsr, ddof=1)) if len(allsr) > 1 else 1 / len(daily)
    dsr = (float(deflated_sharpe(daily, n, sr_var)) if n > 1
           else float(deflated_sharpe(daily, 2, sr_var)))

    cost2 = backtest(bars, sig, 2 * FEE, 2 * SLIP)
    held = daily.iloc[int(len(daily) * 0.7):]
    windows = np.array_split(daily, 6)
    wins = sum(1 for w in windows if (1 + w).prod() > 1)
    t = sr * np.sqrt(years)
    rt = round_trips(sig)
    sr_cash = excess_sharpe(daily, cash_rate)

    g = [
        ("no_lookahead", lookahead_ok(strategy, bars), "shift test"),
        ("sample_size", rt, ">= 100 round trips"),
        ("costs_x2", float((1 + cost2).prod() - 1), "> 0 total return"),
        ("unseen_data", ann_sharpe(held), "Sharpe >= 0.5 on last 30%"),
        ("walk_forward", wins, "profitable in >= 5 of 6"),
        ("significance", float(t), "t > 3.0"),
        ("selection_bias", dsr, "DSR >= 0.95"),
    ]
    passed = [
        g[0][1] is True, g[1][1] >= 100, g[2][1] > 0, g[3][1] >= 0.5,
        g[4][1] >= 5, g[5][1] > 3.0, g[6][1] >= 0.95,
    ]
    gates = [{"gate": name, "value": (val if isinstance(val, bool) else round(val, 4)),
              "rule": rule, "result": "PASS" if p else "FAIL"}
             for (name, val, rule), p in zip(g, passed)]
    failed = next((x["gate"] for x in gates if x["result"] == "FAIL"), None)
    return {
        "annual_sharpe": round(sr, 4), "years": round(years, 2),
        "annual_sharpe_excess_cash": sr_cash,
        "sr_daily": sr_daily, "n_trials_to_date": n,
        "gates": gates,
        "verdict": "APPROVE" if failed is None else "REJECT",
        "failed_gate": failed,
    }
