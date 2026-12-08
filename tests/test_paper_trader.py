import json, os, sys, shutil
from datetime import datetime, timezone
import numpy as np, pandas as pd
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "research"))
import paper_trader as pt

SRC = os.path.join(os.path.dirname(__file__), "..")


class Fake:
    def __init__(self, equity=100000, last=100000, positions=None):
        self.a = {"equity": str(equity), "last_equity": str(last)}
        self.p = positions or []; self.sent = []; self.cancelled = False; self.open = []
    def account(self): return self.a
    def positions(self): return self.p
    def cancel_all(self): self.cancelled = True
    def open_orders(self): return self.open
    def order(self, s, q, side): self.sent.append((s, q, side)); return {"id": "x", "status": "accepted"}


def setup(tmp, monkeypatch, last_date="2026-12-07"):
    for d in ("risk", "strategies", "schedule", "journal", "registry", "data/raw"):
        os.makedirs(tmp / d, exist_ok=True)
    shutil.copy(os.path.join(SRC, "risk/limits.toml"), tmp / "risk/limits.toml")
    shutil.copy(os.path.join(SRC, "strategies/BH-SPY.py"), tmp / "strategies/BH-SPY.py")
    shutil.copy(os.path.join(SRC, "schedule/baseline.json"), tmp / "schedule/baseline.json")
    idx = pd.bdate_range(end=last_date, periods=600, tz="UTC")
    rng = np.random.default_rng(1)
    c = 500 * np.exp(np.cumsum(rng.normal(0.0008, 0.01, len(idx))))
    pd.DataFrame({"open": c, "high": c, "low": c, "close": c, "volume": 1e6},
                 index=idx).to_csv(tmp / "data/raw/SPY_1d.csv")
    monkeypatch.setattr(pt, "ROOT", str(tmp))


NOW = datetime(2026, 12, 8, 4, tzinfo=timezone.utc)


def test_buys_spy_within_30pct_cap(tmp_path, monkeypatch):
    setup(tmp_path, monkeypatch); api = Fake()
    rec = pt.run(api, NOW)
    assert rec["action"] == "trade" and len(api.sent) == 1
    s, q, side = api.sent[0]
    assert s == "SPY" and side == "buy"
    assert rec["orders"][0]["est_notional"] <= 30000


def test_kill_cancels_and_stops(tmp_path, monkeypatch):
    setup(tmp_path, monkeypatch); (tmp_path / "KILL").write_text("")
    api = Fake(); rec = pt.run(api, NOW)
    assert api.cancelled and api.sent == [] and rec["action"] == "cancel_all_stop"


def test_daily_loss_halts(tmp_path, monkeypatch):
    setup(tmp_path, monkeypatch); api = Fake(equity=97000, last=100000)
    rec = pt.run(api, NOW)
    assert rec["action"] == "halt_new_orders" and api.sent == [] and rec["rejected"]


def test_stale_data_blocks(tmp_path, monkeypatch):
    setup(tmp_path, monkeypatch, last_date="2026-11-20"); api = Fake()
    rec = pt.run(api, NOW)
    assert rec["action"] == "block_trading" and api.sent == []


def test_dry_run_sends_nothing(tmp_path, monkeypatch):
    setup(tmp_path, monkeypatch); api = Fake()
    rec = pt.run(api, NOW, dry=True)
    assert api.sent == [] and rec["orders"]


def test_already_holding_no_new_order(tmp_path, monkeypatch):
    setup(tmp_path, monkeypatch); api = Fake()
    pt.run(api, NOW); s, q, _ = api.sent[0]
    api2 = Fake(positions=[{"symbol": "SPY", "qty": str(q), "market_value": "29000"}])
    rec = pt.run(api2, NOW)
    assert api2.sent == []


def test_open_order_blocks_duplicate(tmp_path, monkeypatch):
    setup(tmp_path, monkeypatch); api = Fake(); api.open = [{"symbol": "SPY"}]
    rec = pt.run(api, NOW)
    assert api.sent == [] and rec["rejected"][0]["reason"] == "OpenOrderPending"
