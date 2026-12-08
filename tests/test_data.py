import json, os, subprocess, sys
import numpy as np
import pandas as pd
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "research"))
from validate import check
from data import add_available_at, drop_unfinished

ROOT = os.path.join(os.path.dirname(__file__), "..")


def bars(n=200, seed=0):
    rng = np.random.default_rng(seed)
    idx = pd.bdate_range("2020-01-01", periods=n, tz="UTC")
    c = 100 * np.exp(np.cumsum(rng.normal(0, 0.01, n)))
    return pd.DataFrame({"open": c, "high": c * 1.01, "low": c * 0.99,
                         "close": c, "volume": 1e6}, index=idx)


def test_clean_passes():
    assert check(bars()) == []


def test_negative_volume():
    b = bars(); b.iloc[50, b.columns.get_loc("volume")] = -5
    assert any("negative volume" in p for p in check(b))


def test_backwards_timestamp():
    b = bars(); b = pd.concat([b.iloc[:10], b.iloc[[5]], b.iloc[10:]])
    assert any("move forward" in p for p in check(b))


def test_gap_against_reference_calendar():
    b = bars(); ref = b.index
    assert any("missing sessions" in p for p in check(b.drop(b.index[100]), ref_index=ref))


def test_jump_flagged_unless_split():
    b = bars(); b.iloc[120:, :4] *= 0.5   # unexplained 50% drop
    assert any("price jumps" in p for p in check(b))
    acts = pd.DataFrame({"stock_splits": [2.0]}, index=[b.index[120]])
    assert not any("price jumps" in p for p in check(b, actions=acts))


def test_available_at_is_ny_close_in_utc():
    b = add_available_at(bars(3))
    assert b["available_at"].iloc[0] == "2020-01-01T21:00:00Z"   # EST, UTC-5


def test_guard_blocks_risk_and_env():
    g = os.path.join(ROOT, ".claude", "hooks", "guard.py")
    def run(path):
        return subprocess.run([sys.executable, g], input=json.dumps(
            {"tool_input": {"file_path": path}}), text=True, capture_output=True).returncode
    assert run("/repo/risk/limits.toml") == 2
    assert run("C:\\Users\\x\\claude-fund\\risk\\limits.toml") == 2
    assert run("/repo/.env") == 2
    assert run("/repo/signatures/H-1.txt") == 2
    assert run("/repo/strategies/H-1.py") == 0


def test_partial_bar_dropped_during_session():
    idx = pd.DatetimeIndex(["2026-12-07", "2026-12-08"]).tz_localize("America/New_York")
    df = pd.DataFrame({"close": [1.0, 2.0]}, index=idx)
    during = pd.Timestamp("2026-12-08 09:47", tz="America/New_York")
    after = pd.Timestamp("2026-12-08 16:30", tz="America/New_York")
    assert len(drop_unfinished(df, during)) == 1
    assert len(drop_unfinished(df, after)) == 2
