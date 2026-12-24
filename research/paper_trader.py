"""Daily paper trader. Paper account only: the URL is fixed to paper-api.

Each run:
 1. Reads risk/limits.toml. If KILL exists: cancel all open paper orders, stop.
 2. Checks daily loss, drawdown and data age; any breach halts new orders.
 3. For every target (registry entries with stage "paper" plus the
    plumbing-test baseline in schedule/baseline.json), computes the signal
    at the last close and sizes it with eq. (12) (research/sizing.py).
 4. Sends market day orders, run shortly after the 09:30 New York open, for the difference
    between target and current shares, each one through the pre-trade check
    of Listing 9 (same rules as engine/src/lib.rs).
 5. Writes journal/trades-<ts>.json.

Usage: python research/paper_trader.py [--dry-run]
"""
import importlib.util, json, os, sys, tomllib, urllib.request
from datetime import datetime, timezone
import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from backtest import backtest
from panel import load_panel, panel_path
from sizing import ewma_vol, weight

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BASE = "https://paper-api.alpaca.markets"     # never the live endpoint
assert "paper-api" in BASE


class Paper:
    def __init__(self):
        self.h = {"APCA-API-KEY-ID": os.environ["ALPACA_API_KEY"],
                  "APCA-API-SECRET-KEY": os.environ["ALPACA_SECRET_KEY"],
                  "Content-Type": "application/json"}

    def _req(self, method, path, body=None):
        data = json.dumps(body).encode() if body is not None else None
        r = urllib.request.Request(BASE + path, data=data, method=method, headers=self.h)
        with urllib.request.urlopen(r, timeout=20) as resp:
            txt = resp.read()
            return json.loads(txt) if txt else None

    def account(self):   return self._req("GET", "/v2/account")
    def positions(self): return self._req("GET", "/v2/positions")
    def cancel_all(self): return self._req("DELETE", "/v2/orders")
    def open_orders(self): return self._req("GET", "/v2/orders?status=open")
    def order(self, symbol, qty, side):
        return self._req("POST", "/v2/orders", {"symbol": symbol, "qty": str(qty),
                         "side": side, "type": "market", "time_in_force": "day"})


def load_limits():
    with open(os.path.join(ROOT, "risk", "limits.toml"), "rb") as f:
        return tomllib.load(f)


def required_action(c, daily_return, drawdown, data_age, kill):
    if kill: return "cancel_all_stop"
    if drawdown <= c["max_drawdown"]: return "flatten"
    if daily_return <= c["daily_loss_halt"]: return "halt_new_orders"
    if data_age > c["max_data_age_bars"]: return "block_trading"
    return "trade"


def pre_trade(notional, gross, equity, c, halted):
    """Listing 9: returns None if allowed, else the reason."""
    if halted: return "Halted"
    if abs(notional) > c["max_strategy_weight"] * equity: return "OrderTooLarge"
    if gross + abs(notional) > c["max_gross_exposure"] * equity: return "GrossLimit"
    return None


def load_strategy(path):
    spec = importlib.util.spec_from_file_location("s", os.path.join(ROOT, path))
    m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
    return m


UNREADABLE = 999     # data age that makes required_action block trading


def targets():
    out = []
    reg = os.path.join(ROOT, "registry", "approved.json")
    for r in (json.load(open(reg)) if os.path.exists(reg) else []):
        if r.get("stage") == "paper":
            out.append(r)
    base = os.path.join(ROOT, "schedule", "baseline.json")
    if os.path.exists(base):
        out += [b for b in json.load(open(base)) if b.get("enabled")]
    return out


def data_age(bars, now):
    last = np.datetime64(bars.index[-1].date())
    today = np.datetime64(now.date())
    return max(int(np.busday_count(last + np.timedelta64(1, 'D'), today + np.timedelta64(1 if now.hour >= 21 else 0, 'D'))), 0)


def plan_panel(t, mod, equity, now):
    """Rows of `detail` and the data age for one multi-symbol target. If its
    data cannot be used, nothing new is traded today, but the closes that can
    be read are kept so that a flatten still works."""
    closes, ages = {}, []
    for s in mod.SYMBOLS:
        p = panel_path(s, ROOT)
        if os.path.exists(p):
            b = pd.read_csv(p, index_col=0, parse_dates=True)
            closes[s] = float(b["close"].iloc[-1]); ages.append(data_age(b, now))
    try:
        panel = load_panel(mod.SYMBOLS, ROOT)
        weights = mod.signal(panel)
        daily = backtest(panel, weights)
    except (ValueError, FileNotFoundError) as e:
        return [{"id": t["id"], "symbol": s, "signal": None, "target_notional": 0.0,
                 "last_close": c, "error": str(e)} for s, c in closes.items()], UNREADABLE
    sigma = float(ewma_vol(daily).iloc[-1])
    mu = float(t.get("mu", daily.mean() * 252))
    w = weight(sigma, mu)          # eq. (12) sizes the strategy as a whole
    rows = [{"id": t["id"], "symbol": s, "signal": round(float(x), 4),
             "sigma": round(sigma, 4), "mu": round(mu, 4), "weight": round(w, 4),
             "target_notional": round(float(x) * w * equity, 2),
             "last_close": closes[s]} for s, x in weights.iloc[-1].items()]
    return rows, min(ages)         # a delisted symbol stops; load_panel rejects a stale one


def plan(tgts, equity, now):
    """Target notional per symbol, plus the oldest data age seen."""
    want, ages, detail = {}, [0], []
    for t in tgts:
        mod = load_strategy(t["strategy"])
        if hasattr(mod, "SYMBOLS"):
            rows, age = plan_panel(t, mod, equity, now)
            for d in rows:
                want[d["symbol"]] = want.get(d["symbol"], 0.0) + d["target_notional"]
            ages.append(age); detail += rows
            continue
        bars = pd.read_csv(os.path.join(ROOT, "data", "raw", f"{t['symbol']}_1d.csv"),
                           index_col=0, parse_dates=True)
        sig = mod.signal(bars)
        daily = backtest(bars, sig)
        sigma = float(ewma_vol(daily).iloc[-1])
        mu = float(t.get("mu", daily.mean() * 252))
        w = weight(sigma, mu)
        s = float(sig.iloc[-1])
        n = s * w * equity
        want[t["symbol"]] = want.get(t["symbol"], 0.0) + n
        ages.append(data_age(bars, now))
        detail.append({"id": t["id"], "symbol": t["symbol"], "signal": s,
                       "sigma": round(sigma, 4), "mu": round(mu, 4),
                       "weight": round(w, 4), "target_notional": round(n, 2),
                       "last_close": float(bars["close"].iloc[-1])})
    return want, max(ages), detail


def run(api, now=None, dry=False):
    now = now or datetime.now(timezone.utc)
    c = load_limits()
    kill = os.path.exists(os.path.join(ROOT, c["kill_switch_file"]))
    rec = {"id": "paper-trade", "author": "paper-trader", "ts": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
           "dry_run": dry, "orders": [], "rejected": []}
    if kill:
        if not dry: api.cancel_all()
        rec["action"] = "cancel_all_stop"; return rec
    acct = api.account()
    equity, last_eq = float(acct["equity"]), float(acct["last_equity"])
    peak_path = os.path.join(ROOT, "journal", "equity_peak.json")
    peak = max(equity, json.load(open(peak_path))["peak"] if os.path.exists(peak_path) else equity)
    if not dry:
        json.dump({"peak": peak, "ts": rec["ts"]}, open(peak_path, "w"))
    daily_ret = equity / last_eq - 1 if last_eq else 0.0
    dd = equity / peak - 1
    want, age, detail = plan(targets(), equity, now)
    action = required_action(c, daily_ret, dd, age, False)
    rec.update(action=action, equity=equity, daily_return=round(daily_ret, 5),
               drawdown=round(dd, 5), data_age_bars=age, targets=detail)
    pos = {p["symbol"]: float(p["qty"]) for p in api.positions()}
    if action == "flatten":
        want = {s: 0.0 for s in pos}
    prices = {d["symbol"]: d["last_close"] for d in detail}
    gross = sum(abs(float(p["market_value"])) for p in api.positions())
    halted = action not in ("trade", "flatten")
    pending = {o["symbol"] for o in api.open_orders()}
    for sym in sorted(set(want) | set(pos)):
        px = prices.get(sym)
        if px is None:
            continue   # position not managed by any target: leave it
        if sym in pending:   # an earlier order has not filled yet: never stack another
            rec["rejected"].append({"symbol": sym, "reason": "OpenOrderPending"}); continue
        target_qty = int(want.get(sym, 0.0) / px)
        delta = target_qty - int(pos.get(sym, 0))
        if delta == 0:
            continue
        notional = delta * px
        reducing = abs(target_qty) < abs(pos.get(sym, 0))
        why = None if (reducing and action == "flatten") else pre_trade(
            notional, gross, equity, c, halted)
        o = {"symbol": sym, "qty": abs(delta), "side": "buy" if delta > 0 else "sell",
             "est_notional": round(abs(notional), 2)}
        if why:
            rec["rejected"].append({**o, "reason": why}); continue
        if not dry:
            r = api.order(sym, abs(delta), o["side"])
            o["order_id"], o["status"] = r.get("id"), r.get("status")
        rec["orders"].append(o)
        gross += abs(notional)
    return rec


if __name__ == "__main__":
    dry = "--dry-run" in sys.argv
    rec = run(Paper(), dry=dry)
    name = f"trades-{rec['ts'].replace(':', '')}{'-dry' if dry else ''}.json"
    with open(os.path.join(ROOT, "journal", name), "w") as f:
        json.dump(rec, f, indent=2)
    print(json.dumps(rec, indent=2))
