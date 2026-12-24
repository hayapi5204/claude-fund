"""Solana memecoin bot, PAPER TRADING ONLY.

No wallet, no private key, no swap call. Jupiter is used for quotes only.
Standard library only (Python 3.9+).

Usage:
  python memebot.py --once     run one cycle
  python memebot.py --loop     run a cycle every cycle_minutes
  python memebot.py --brief    print and save today's morning brief
  python memebot.py --gates    print the gate verdict

Files (all under ./runtime unless --dir is given):
  state.json        balance, open positions, closed trades, cooldowns, counters
  decisions.jsonl   one line per candidate per cycle (analyzed/excluded/skipped/executed)
  cycles.jsonl      one line per cycle (counts, API errors), used by gate 5
  trades.jsonl      one line per closed paper trade
  briefs/           daily briefs
Put a file named KILL next to this script to liquidate (on paper) and stop.
"""
import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from datetime import datetime, timedelta, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
SOL_MINT = "So11111111111111111111111111111111111111112"
USDC_MINT = "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v"
USDT_MINT = "Es9vMFrzaCERmJfrF4H2FYD4KCoNkY11McCe8BenwNYB"
QUOTE_MINTS = {SOL_MINT, USDC_MINT, USDT_MINT}

DEX = "https://api.dexscreener.com"
GT = "https://api.geckoterminal.com/api/v2"
JUP_QUOTE = "https://lite-api.jup.ag/swap/v1/quote"
RUG = "https://api.rugcheck.xyz/v1"
ALLOWED_HOSTS = {"api.dexscreener.com", "api.geckoterminal.com", "lite-api.jup.ag", "api.rugcheck.xyz"}


def now_utc():
    return datetime.now(timezone.utc)


def iso(dt):
    return dt.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def parse_iso(s):
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


def fnum(x, default=None):
    try:
        if x is None:
            return default
        return float(x)
    except (TypeError, ValueError):
        return default


# ---------------------------------------------------------------- HTTP

class ForbiddenEndpoint(Exception):
    pass


def check_url(url):
    """Only the four public hosts. On Jupiter only the quote endpoint."""
    u = urllib.parse.urlparse(url)
    if u.scheme != "https" or u.hostname not in ALLOWED_HOSTS:
        raise ForbiddenEndpoint(url)
    if u.hostname == "lite-api.jup.ag" and u.path.rstrip("/") != "/swap/v1/quote":
        raise ForbiddenEndpoint("Jupiter: quote endpoint only, got " + u.path)


class Http:
    """GET-only JSON client with a minimum interval per host and retry on 429/5xx."""

    def __init__(self, intervals, timeout=20, sleep=time.sleep, clock=time.monotonic, opener=None):
        self.intervals = intervals
        self.timeout = timeout
        self.sleep = sleep
        self.clock = clock
        self.opener = opener or urllib.request.urlopen
        self.last = {}
        self.errors = []
        self.calls = 0

    def _wait(self, host):
        gap = self.intervals.get(host, 1.0)
        if host in self.last:
            d = self.clock() - self.last[host]
            if d < gap:
                self.sleep(gap - d)
        self.last[host] = self.clock()

    def get(self, url, params=None):
        if params:
            url = url + "?" + urllib.parse.urlencode(params)
        check_url(url)
        host = urllib.parse.urlparse(url).hostname
        req = urllib.request.Request(url, headers={"Accept": "application/json",
                                                   "User-Agent": "paper-bot/1.0"})
        for attempt in range(3):
            self._wait(host)
            self.calls += 1
            try:
                with self.opener(req, timeout=self.timeout) as r:
                    return json.loads(r.read().decode("utf-8"))
            except urllib.error.HTTPError as e:
                if e.code == 429 or e.code >= 500:
                    self.sleep(2 * (attempt + 1) * self.intervals.get(host, 1.0))
                    continue
                self.errors.append({"host": host, "url": url[:200], "error": "HTTP %d" % e.code})
                return None
            except Exception as e:  # network, timeout, bad JSON
                last = repr(e)[:200]
                self.sleep(1 + attempt)
                if attempt == 2:
                    self.errors.append({"host": host, "url": url[:200], "error": last})
                    return None
        self.errors.append({"host": host, "url": url[:200], "error": "retries exhausted"})
        return None


# ---------------------------------------------------------------- APIs

class Market:
    def __init__(self, http, cfg):
        self.h = http
        self.cfg = cfg
        self._sol_usd = None

    # --- scan
    def gt_new_pools(self):
        out = []
        j = self.h.get(GT + "/networks/solana/new_pools", {"page": 1})
        for p in (j or {}).get("data", []) or []:
            rel = p.get("relationships", {})
            base = ((rel.get("base_token") or {}).get("data") or {}).get("id", "")
            quote = ((rel.get("quote_token") or {}).get("data") or {}).get("id", "")
            base, quote = base.replace("solana_", ""), quote.replace("solana_", "")
            mint = quote if base in QUOTE_MINTS else base
            if mint and mint not in QUOTE_MINTS:
                out.append({"mint": mint, "source": "geckoterminal_new_pools",
                            "pool": (p.get("attributes") or {}).get("address")})
        return out, j is not None

    def dex_latest_profiles(self):
        out = []
        j = self.h.get(DEX + "/token-profiles/latest/v1")
        for t in j or []:
            if isinstance(t, dict) and t.get("chainId") == "solana" and t.get("tokenAddress"):
                if t["tokenAddress"] not in QUOTE_MINTS:
                    out.append({"mint": t["tokenAddress"], "source": "dexscreener_latest_profiles"})
        return out, j is not None

    # --- pairs
    def dex_pairs(self, mints):
        """{mint: best (highest-liquidity) pair where mint is the base token}"""
        best = {}
        for i in range(0, len(mints), 30):
            chunk = mints[i:i + 30]
            j = self.h.get(DEX + "/tokens/v1/solana/" + ",".join(chunk))
            if j is None:
                for m in chunk:
                    best.setdefault(m, "error")
                continue
            for p in j if isinstance(j, list) else (j.get("pairs") or []):
                if p.get("chainId") != "solana":
                    continue
                m = (p.get("baseToken") or {}).get("address")
                if m not in chunk:
                    continue
                cur = best.get(m)
                liq = fnum((p.get("liquidity") or {}).get("usd"), 0)
                if not isinstance(cur, dict) or liq > fnum((cur.get("liquidity") or {}).get("usd"), 0):
                    best[m] = p
        return best

    def dex_pair(self, pair_address):
        j = self.h.get(DEX + "/latest/dex/pairs/solana/" + pair_address)
        if not j:
            return None
        ps = j.get("pairs") or ([j["pair"]] if j.get("pair") else [])
        return ps[0] if ps else None

    # --- signal
    def ohlcv_hour(self, pool):
        j = self.h.get(GT + "/networks/solana/pools/%s/ohlcv/hour" % pool,
                       {"aggregate": 1, "limit": 3, "currency": "usd", "token": "base"})
        try:
            return j["data"]["attributes"]["ohlcv_list"]
        except (TypeError, KeyError):
            return None

    # --- rug
    def rug_summary(self, mint):
        return self.h.get(RUG + "/tokens/%s/report/summary" % mint)

    # --- quotes (never swap)
    def quote(self, input_mint, output_mint, amount_raw):
        return self.h.get(JUP_QUOTE, {"inputMint": input_mint, "outputMint": output_mint,
                                      "amount": int(amount_raw),
                                      "slippageBps": self.cfg["quote_slippage_bps"]})

    def sol_usd(self):
        if self._sol_usd is None:
            q = self.quote(SOL_MINT, USDC_MINT, 10 ** 9)
            if q and fnum(q.get("outAmount")):
                self._sol_usd = fnum(q["outAmount"]) / 1e6
        return self._sol_usd


# ---------------------------------------------------------------- pure rules

def sieve(pair, cfg, now):
    """Return None if the pair passes, else the exclusion reason."""
    if pair is None:
        return "DexScreenerにペアなし"
    if pair == "error":
        return "DexScreener取得失敗"
    liq = fnum((pair.get("liquidity") or {}).get("usd"), 0)
    if liq < cfg["min_liquidity_usd"]:
        return "流動性不足 $%.0f < $%d" % (liq, cfg["min_liquidity_usd"])
    created = pair.get("pairCreatedAt")
    if not created:
        return "ペア作成時刻なし"
    age_h = (now.timestamp() - created / 1000.0) / 3600.0
    if age_h > cfg["max_pair_age_hours"]:
        return "ペア作成から%.1f時間 > %d時間" % (age_h, cfg["max_pair_age_hours"])
    vol = fnum((pair.get("volume") or {}).get("h1"), 0)
    if vol < cfg["min_volume_h1_usd"]:
        return "直近1時間出来高不足 $%.0f < $%d" % (vol, cfg["min_volume_h1_usd"])
    return None


def signal(ohlcv, pair, cfg, now):
    """Breakout above the last confirmed 1h high. Returns (fired, method, detail)."""
    if ohlcv and len(ohlcv) >= 1:
        rows = sorted(ohlcv, key=lambda r: r[0], reverse=True)  # newest first
        hour_start = int(now.timestamp()) // 3600 * 3600
        forming = rows[0] if rows[0][0] >= hour_start else None
        confirmed = rows[1] if forming is not None and len(rows) > 1 else (rows[0] if forming is None else None)
        if confirmed is not None:
            cur = fnum(forming[4]) if forming is not None else fnum((pair or {}).get("priceUsd"))
            hi = fnum(confirmed[2])
            if cur is not None and hi is not None:
                return cur > hi, "ohlcv_1h_breakout", {"price": cur, "confirmed_high": hi,
                                                       "confirmed_ts": confirmed[0]}
    ch = fnum(((pair or {}).get("priceChange") or {}).get("h1"))
    if ch is not None:
        return ch >= cfg["fallback_h1_change_pct"], "dexscreener_h1_change_fallback", {"h1_change_pct": ch}
    return False, "none", {"reason": "OHLCVもpriceChange.h1も取得できず"}


def rug_verdict(summary, cfg):
    """Return (reason or None, record)."""
    if not summary:
        return "RugCheck取得失敗（安全側で除外）", {}
    rec = {"score_normalised": summary.get("score_normalised"), "lpLockedPct": summary.get("lpLockedPct"),
           "risks": [(r.get("name"), r.get("level")) for r in summary.get("risks") or []]}
    danger = [r.get("name") for r in summary.get("risks") or [] if r.get("level") == "danger"]
    if danger:
        return "RugCheck danger: " + ", ".join(map(str, danger)), rec
    sn = fnum(summary.get("score_normalised"))
    if sn is None:
        return "RugCheck score_normalisedなし（安全側で除外）", rec
    if sn >= cfg["rug_max_score_normalised"]:
        return "RugCheck score_normalised %.0f >= %d" % (sn, cfg["rug_max_score_normalised"]), rec
    return None, rec


def impact_pct(quote, cfg):
    v = fnum(quote.get("priceImpactPct"))
    if v is None:
        return None
    return v * 100.0 if cfg["jupiter_price_impact_is_fraction"] else v


def exit_reason(pos, gross_value, cfg, now):
    ret = gross_value / pos["cost_usd"] - 1.0
    if ret >= cfg["take_profit_pct"] / 100.0:
        return "take_profit"
    if ret <= -cfg["stop_loss_pct"] / 100.0:
        return "stop_loss"
    if now - parse_iso(pos["opened_at"]) >= timedelta(hours=cfg["max_hold_hours"]):
        return "time_exit"
    return None


# ---------------------------------------------------------------- storage

class Store:
    def __init__(self, d):
        self.dir = d
        os.makedirs(os.path.join(d, "briefs"), exist_ok=True)
        self.state_path = os.path.join(d, "state.json")

    def path(self, name):
        return os.path.join(self.dir, name)

    def load_state(self, cfg):
        if os.path.exists(self.state_path):
            with open(self.state_path, encoding="utf-8") as f:
                return json.load(f)
        b = cfg["start_balance_usd"]
        return {"started_at": iso(now_utc()), "start_balance": b, "cash": b, "positions": [],
                "closed": [], "wins": 0, "losses": 0, "cooldowns": {}, "analyzed_total": 0,
                "cycles": 0, "equity_peak": b, "max_drawdown_usd": 0.0, "equity_curve": [],
                "halted": False, "last_brief_date": None}

    def save_state(self, st):
        tmp = self.state_path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(st, f, ensure_ascii=False, indent=1)
        os.replace(tmp, self.state_path)

    def append(self, name, rec):
        with open(self.path(name), "a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")

    def read_jsonl(self, name):
        p = self.path(name)
        if not os.path.exists(p):
            return []
        out = []
        with open(p, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line:
                    try:
                        out.append(json.loads(line))
                    except ValueError:
                        out.append({"_corrupt": line[:100]})
        return out


def load_config(path):
    with open(path, encoding="utf-8") as f:
        cfg = json.load(f)
    # sanity: refuse obviously unsafe limits instead of silently running with them
    assert 0 < cfg["position_pct_of_cash"] <= 20, "position_pct_of_cash out of range"
    assert 1 <= cfg["max_open_positions"] <= 20, "max_open_positions out of range"
    assert 0 < cfg["max_price_impact_pct"] <= 10, "max_price_impact_pct out of range"
    return cfg


# ---------------------------------------------------------------- bot

class Bot:
    def __init__(self, cfg, store, market, kill_path, clock=now_utc, out=print):
        self.cfg, self.store, self.m, self.kill_path = cfg, store, market, kill_path
        self.clock, self.out = clock, out

    # --- marking
    def mark(self, pos):
        """Gross USD value of a position before exit slippage. Returns (value, method)."""
        sol = self.m.sol_usd()
        if sol:
            q = self.m.quote(pos["mint"], SOL_MINT, pos["qty_raw"])
            if q and fnum(q.get("outAmount")) is not None:
                return fnum(q["outAmount"]) / 1e9 * sol, "jupiter_reverse_quote"
        p = self.m.dex_pair(pos["pair_address"]) if pos.get("pair_address") else None
        px = fnum((p or {}).get("priceUsd"))
        if px and pos.get("entry_ref_price_usd"):
            return pos["cost_usd"] * px / pos["entry_ref_price_usd"], "dexscreener_price_ratio"
        return None, "unavailable"

    def close(self, st, pos, gross, method, reason, now):
        slip = self.cfg["exit_slippage_pct"] / 100.0
        proceeds = gross * (1 - slip)
        pnl = proceeds - pos["cost_usd"]
        st["cash"] += proceeds
        st["positions"] = [p for p in st["positions"] if p["id"] != pos["id"]]
        st["wins" if pnl > 0 else "losses"] += 1
        st["cooldowns"][pos["mint"]] = iso(now + timedelta(hours=self.cfg["reentry_cooldown_hours"]))
        t = dict(pos, closed_at=iso(now), exit_reason=reason, gross_exit_usd=gross,
                 exit_slippage_pct=self.cfg["exit_slippage_pct"], proceeds_usd=proceeds,
                 pnl_usd=pnl, pnl_pct=pnl / pos["cost_usd"] * 100, mark_method=method)
        st["closed"].append(t)
        self.store.append("trades.jsonl", t)
        return t

    def manage(self, st, now, force_reason=None):
        closed, unmarked, equity_pos = [], 0, 0.0
        for pos in list(st["positions"]):
            gross, method = self.mark(pos)
            if gross is None:
                unmarked += 1
                equity_pos += pos.get("last_mark_usd", pos["cost_usd"])
                if force_reason:  # kill switch: close at last known value
                    closed.append(self.close(st, pos, pos.get("last_mark_usd", pos["cost_usd"]),
                                             "last_known_mark", force_reason, now))
                continue
            pos["last_mark_usd"], pos["last_mark_at"], pos["last_mark_method"] = gross, iso(now), method
            reason = force_reason or exit_reason(pos, gross, self.cfg, now)
            if reason:
                closed.append(self.close(st, pos, gross, method, reason, now))
            else:
                equity_pos += gross
        return closed, unmarked, equity_pos

    def record_equity(self, st, equity, now):
        st["equity_curve"].append([iso(now), round(equity, 4)])
        st["equity_peak"] = max(st["equity_peak"], equity)
        st["max_drawdown_usd"] = max(st["max_drawdown_usd"], st["equity_peak"] - equity)

    def kill(self, st, now):
        closed, unmarked, _ = self.manage(st, now, force_reason="kill_switch")
        st["halted"] = True
        self.record_equity(st, st["cash"], now)
        self.store.save_state(st)
        self.store.append("cycles.jsonl", {"cycle_id": "kill-" + iso(now), "ts": iso(now), "kill": True,
                                           "candidates": 0, "closed": len(closed),
                                           "api_errors": self.m.h.errors[:20]})
        self.out("KILL検出: %d件をペーパー決済して停止（価格取れず直近値で決済: %d件）" % (len(closed), unmarked))
        return "killed"

    def cycle(self):
        cfg, now = self.cfg, self.clock()
        st = self.store.load_state(cfg)
        self.m._sol_usd = None
        self.m.h.errors = []
        if os.path.exists(self.kill_path):
            if st["halted"] and not st["positions"]:
                self.out("KILLファイルあり。停止中のため何もしません。")
                return "killed"
            return self.kill(st, now)
        if st["halted"]:
            self.out("前回KILLで停止済み。KILLを消したので再開します。")
            st["halted"] = False

        cid = iso(now) + "-" + uuid.uuid4().hex[:6]
        closed, unmarked, equity_pos = self.manage(st, now)

        # 1. scan
        gt, gt_ok = self.m.gt_new_pools()
        dx, dx_ok = self.m.dex_latest_profiles()
        seen, cands = set(), []
        for c in gt + dx:
            if c["mint"] not in seen:
                seen.add(c["mint"])
                cands.append(c)
        dropped = max(0, len(cands) - cfg["max_candidates_per_cycle"])
        cands = cands[:cfg["max_candidates_per_cycle"]]

        counts = {"analyzed": 0, "excluded": 0, "skipped": 0, "executed": 0}
        held = {p["mint"] for p in st["positions"]}
        pairs = self.m.dex_pairs([c["mint"] for c in cands]) if cands else {}

        for c in cands:
            rec = {"cycle_id": cid, "ts": iso(now), "mint": c["mint"], "source": c["source"]}
            decision, reason = self.evaluate(c, pairs.get(c["mint"]), st, held, now, rec)
            rec["decision"], rec["reason"] = decision, reason
            counts[decision] += 1
            self.store.append("decisions.jsonl", rec)

        st["analyzed_total"] += len(cands)
        st["cycles"] += 1
        equity = st["cash"] + equity_pos + sum(p["cost_usd"] for p in st["positions"] if p.get("opened_cycle") == cid)
        self.record_equity(st, equity, now)
        self.store.save_state(st)
        wins = sum(1 for t in closed if t["pnl_usd"] > 0)
        self.store.append("cycles.jsonl", {
            "cycle_id": cid, "ts": iso(now), "candidates": len(cands), "dropped_over_cap": dropped,
            "sources_ok": {"geckoterminal": gt_ok, "dexscreener": dx_ok}, **counts,
            "closed": len(closed), "closed_wins": wins, "unmarked_positions": unmarked,
            "open_positions": len(st["positions"]), "equity": equity, "cash": st["cash"],
            "api_calls": self.m.h.calls, "api_errors": self.m.h.errors[:20]})

        pnl = equity - st["start_balance"]
        self.out("分析%d件・除外%d件・見送り%d件・実行%d件・保有%d件・決済 勝%d敗%d（今回 勝%d敗%d）・"
                 "仮想残高$%.2f（現金$%.2f）・損益%+.2f$ (%+.2f%%)" % (
                     len(cands), counts["excluded"], counts["skipped"], counts["executed"],
                     len(st["positions"]), st["wins"], st["losses"], wins, len(closed) - wins,
                     equity, st["cash"], pnl, pnl / st["start_balance"] * 100))
        self.out("  分析総数（累計）%d件 / 決済累計%d件 / APIエラー%d件 / 上限超過で未分析%d件 / 価格取れず保有%d件" % (
            st["analyzed_total"], len(st["closed"]), len(self.m.h.errors), dropped, unmarked))
        for t in closed:
            self.out("  決済 %s %s %+.2f$ (%+.1f%%) [%s]" % (t.get("symbol") or t["mint"][:6], t["exit_reason"],
                                                         t["pnl_usd"], t["pnl_pct"], t["mark_method"]))
        return cid

    def evaluate(self, c, pair, st, held, now, rec):
        cfg = self.cfg
        if isinstance(pair, dict):
            rec.update(symbol=(pair.get("baseToken") or {}).get("symbol"), pair_address=pair.get("pairAddress"),
                       dex=pair.get("dexId"), liquidity_usd=fnum((pair.get("liquidity") or {}).get("usd")),
                       volume_h1_usd=fnum((pair.get("volume") or {}).get("h1")),
                       pair_created_at=pair.get("pairCreatedAt"), price_usd=fnum(pair.get("priceUsd")))
        r = sieve(pair, cfg, now)
        if r:
            return "excluded", r

        fired, method, detail = signal(self.m.ohlcv_hour(pair["pairAddress"]), pair, cfg, now)
        rec["signal_method"], rec["signal"] = method, detail
        if not fired:
            return "analyzed", "シグナルなし（%s）" % method

        reason, rug = rug_verdict(self.m.rug_summary(c["mint"]), cfg)
        rec["rugcheck"] = rug
        if reason:
            return "excluded", reason

        if c["mint"] in held:
            return "skipped", "保有中"
        cd = st["cooldowns"].get(c["mint"])
        if cd and parse_iso(cd) > now:
            return "skipped", "再エントリー禁止期間中（%sまで）" % cd
        if len(st["positions"]) >= cfg["max_open_positions"]:
            return "skipped", "同時保有上限%d件" % cfg["max_open_positions"]
        size = st["cash"] * cfg["position_pct_of_cash"] / 100.0
        if size < 1:
            return "skipped", "現金不足"

        sol = self.m.sol_usd()
        if not sol:
            return "skipped", "SOL価格（Jupiter SOL→USDC見積もり）取得失敗"
        lamports = int(size / sol * 1e9)
        q = self.m.quote(SOL_MINT, c["mint"], lamports)
        if not q or fnum(q.get("outAmount")) in (None, 0):
            return "skipped", "Jupiter見積もり失敗"
        imp = impact_pct(q, cfg)
        rec["quote"] = {"in_lamports": lamports, "out_raw": q.get("outAmount"), "priceImpactPct_raw": q.get("priceImpactPct"),
                        "impact_pct": imp, "sol_usd": sol, "route": [s.get("swapInfo", {}).get("label") for s in q.get("routePlan") or []]}
        if imp is None:
            return "skipped", "priceImpactPctなし"
        if imp > cfg["max_price_impact_pct"]:
            return "skipped", "価格インパクト%.2f%% > %.1f%%" % (imp, cfg["max_price_impact_pct"])

        cost = lamports / 1e9 * sol
        qty = int(q["outAmount"])
        pos = {"id": uuid.uuid4().hex[:10], "mint": c["mint"], "symbol": rec.get("symbol"),
               "pair_address": pair.get("pairAddress"), "opened_at": iso(now), "opened_cycle": rec["cycle_id"],
               "cost_usd": cost, "qty_raw": qty, "entry_usd_per_raw_unit": cost / qty,
               "entry_ref_price_usd": fnum(pair.get("priceUsd")), "entry_impact_pct": imp,
               "signal_method": rec["signal_method"], "lpLockedPct": rug.get("lpLockedPct"),
               "last_mark_usd": cost}
        st["cash"] -= cost
        st["positions"].append(pos)
        held.add(c["mint"])
        rec["position_id"], rec["cost_usd"] = pos["id"], cost
        return "executed", "ペーパー買い $%.2f（保有数量raw %d）" % (cost, qty)


# ---------------------------------------------------------------- gates & brief

def log_completeness(store):
    cycles = [c for c in store.read_jsonl("cycles.jsonl") if not c.get("kill") and not c.get("error")]
    dec = store.read_jsonl("decisions.jsonl")
    per = {}
    for d in dec:
        per[d.get("cycle_id")] = per.get(d.get("cycle_id"), 0) + 1
    bad = [c["cycle_id"] for c in cycles if per.get(c["cycle_id"], 0) != c.get("candidates")]
    corrupt = sum(1 for d in dec if "_corrupt" in d)
    kinds = {}
    for d in dec:
        kinds[d.get("decision")] = kinds.get(d.get("decision"), 0) + 1
    return {"cycles": len(cycles), "decision_lines": len(dec), "mismatched_cycles": bad[:10],
            "mismatched_count": len(bad), "corrupt_lines": corrupt, "by_decision": kinds}


def evaluate_gates(st, cfg, store, now):
    g = cfg["gates"]
    start = st["start_balance"]
    trades = st["closed"]
    n = len(trades)
    days = (now - parse_iso(st["started_at"])).total_seconds() / 86400
    pnl = sum(t["pnl_usd"] for t in trades)
    stress = sum(t["gross_exit_usd"] * (1 - g["stress_exit_slippage_pct"] / 100) - t["cost_usd"] for t in trades)
    top = sorted((t["pnl_usd"] for t in trades), reverse=True)
    pnl_wo_top = pnl - sum(x for x in top[:g["outlier_top_n"]] if x > 0)
    dd_pct = st["max_drawdown_usd"] / start * 100
    lc = log_completeness(store)
    ex_ids = {d.get("position_id") for d in store.read_jsonl("decisions.jsonl") if d.get("decision") == "executed"}
    orphan = [t["id"] for t in trades if t["id"] not in ex_ids]
    gates = [
        {"gate": 1, "name": "サンプル数", "value": n, "need": ">= %d" % g["min_closed_trades"],
         "pass": n >= g["min_closed_trades"]},
        {"gate": 2, "name": "コスト耐性（出口%.0f%%で再計算）" % g["stress_exit_slippage_pct"],
         "value": round(stress, 2), "need": "> 0", "pass": stress > 0},
        {"gate": 3, "name": "外れ値依存（上位%d件除外）" % g["outlier_top_n"], "value": round(pnl_wo_top, 2),
         "need": "> %.0f$" % (start * g["outlier_floor_pct_of_start"] / 100),
         "pass": pnl_wo_top > start * g["outlier_floor_pct_of_start"] / 100},
        {"gate": 4, "name": "最大ドローダウン（開始残高比）", "value": round(dd_pct, 2),
         "need": "<= %.0f%%" % g["max_drawdown_pct_of_start"], "pass": dd_pct <= g["max_drawdown_pct_of_start"]},
        {"gate": 5, "name": "記録の完全性", "value": {"cycles": lc["cycles"], "mismatched": lc["mismatched_count"],
                                                 "corrupt": lc["corrupt_lines"], "trades_without_entry_log": len(orphan)},
         "need": "全て0", "pass": lc["cycles"] > 0 and lc["mismatched_count"] == 0 and lc["corrupt_lines"] == 0 and not orphan},
    ]
    ready = days >= g["min_days"] and n >= g["min_closed_trades"]
    if not ready:
        verdict = "判定材料不足"
    else:
        verdict = "合格" if all(x["pass"] for x in gates) else "不合格"
    return {"verdict": verdict, "days_elapsed": round(days, 2), "closed_trades": n,
            "analyzed_total": st["analyzed_total"], "total_pnl_usd": round(pnl, 2),
            "days_left": max(0.0, round(g["min_days"] - days, 1)), "trades_left": max(0, g["min_closed_trades"] - n),
            "gates": gates,
            "note": "合格でも次の段階（実マネー）には進まない。判断は運用者が別途行う。"}


def brief(st, cfg, store, now):
    tz = timezone(timedelta(hours=cfg["timezone_offset_hours"]))
    today = now.astimezone(tz).date()

    def is_today(s):
        return s and parse_iso(s).astimezone(tz).date() == today
    opened = [d for d in store.read_jsonl("decisions.jsonl") if d.get("decision") == "executed" and is_today(d.get("ts"))]
    closed = [t for t in st["closed"] if is_today(t["closed_at"])]
    cyc = [c for c in store.read_jsonl("cycles.jsonl") if is_today(c.get("ts"))]
    api_err = sum(len(c.get("api_errors") or []) for c in cyc)
    src_down = sum(1 for c in cyc if c.get("sources_ok") and not all(c["sources_ok"].values()))
    unmarked = sum(c.get("unmarked_positions", 0) for c in cyc)
    lc = log_completeness(store)
    equity = st["equity_curve"][-1][1] if st["equity_curve"] else st["cash"]
    pnl = equity - st["start_balance"]
    g = evaluate_gates(st, cfg, store, now)
    anomalies = []
    if api_err:
        anomalies.append("APIエラー%d件" % api_err)
    if src_down:
        anomalies.append("候補ソース取得失敗%dサイクル" % src_down)
    if unmarked:
        anomalies.append("価格取れず%d回" % unmarked)
    if lc["mismatched_count"] or lc["corrupt_lines"]:
        anomalies.append("ログ欠け/破損 %d/%d" % (lc["mismatched_count"], lc["corrupt_lines"]))
    crashed = sum(1 for c in cyc if c.get("error"))
    if crashed:
        anomalies.append("サイクル異常終了%d回" % crashed)
    if st.get("halted"):
        anomalies.append("KILLで停止中")
    lines = [
        "# 朝ブリーフ %s" % today.isoformat(),
        "- 分析した候補の累計: %d件（本日のサイクル%d回）" % (st["analyzed_total"], len(cyc)),
        "- 本日の新規ポジション: %d件" % len(opened),
        "- 本日の決済: 勝%d・敗%d（通算 勝%d・敗%d / 決済%d件 / 分析総数%d件）" % (
            sum(1 for t in closed if t["pnl_usd"] > 0), sum(1 for t in closed if t["pnl_usd"] <= 0),
            st["wins"], st["losses"], len(st["closed"]), st["analyzed_total"]),
        "- 仮想残高: $%.2f / 通算損益: %+.2f$ (%+.2f%%)" % (equity, pnl, pnl / st["start_balance"] * 100),
        "- 最大ドローダウン: $%.2f（開始残高比 %.2f%%）" % (st["max_drawdown_usd"], st["max_drawdown_usd"] / st["start_balance"] * 100),
        "- ルール違反・異常: %s" % ("、".join(anomalies) if anomalies else "なし"),
        "- 判定ゲートまで: あと%.1f日・決済あと%d件（現時点の判定: %s）" % (g["days_left"], g["trades_left"], g["verdict"]),
    ]
    return "\n".join(lines)


# ---------------------------------------------------------------- main

def main(argv=None):
    ap = argparse.ArgumentParser(description="Solana memecoin PAPER bot")
    m = ap.add_mutually_exclusive_group(required=True)
    m.add_argument("--once", action="store_true")
    m.add_argument("--loop", action="store_true")
    m.add_argument("--brief", action="store_true")
    m.add_argument("--gates", action="store_true")
    ap.add_argument("--config", default=os.path.join(HERE, "config.json"))
    ap.add_argument("--dir", default=os.path.join(HERE, "runtime"))
    a = ap.parse_args(argv)
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass

    cfg = load_config(a.config)
    store = Store(a.dir)
    kill_path = os.path.join(HERE, "KILL")

    if a.gates:
        print(json.dumps(evaluate_gates(store.load_state(cfg), cfg, store, now_utc()), ensure_ascii=False, indent=1))
        return 0
    if a.brief:
        text = brief(store.load_state(cfg), cfg, store, now_utc())
        print(text)
        with open(os.path.join(store.dir, "briefs", "brief-%s.md" % text.split()[2]), "w", encoding="utf-8") as f:
            f.write(text + "\n")
        return 0

    bot = Bot(cfg, store, Market(Http(cfg["min_request_interval_seconds"]), cfg), kill_path)
    if a.once:
        return 0 if bot.cycle() else 1
    tz = timezone(timedelta(hours=cfg["timezone_offset_hours"]))
    while True:
        t0 = time.monotonic()
        try:
            r = bot.cycle()
        except Exception as e:  # keep running; record and continue
            print("サイクル失敗: %r" % e)
            store.append("cycles.jsonl", {"cycle_id": "error-" + iso(now_utc()), "ts": iso(now_utc()),
                                          "error": repr(e)[:300], "candidates": 0})
            r = None
        if r == "killed":
            return 0
        st = store.load_state(cfg)
        today = now_utc().astimezone(tz).date().isoformat()
        if st.get("last_brief_date") != today:
            text = brief(st, cfg, store, now_utc())
            print(text)
            with open(os.path.join(store.dir, "briefs", "brief-%s.md" % today), "w", encoding="utf-8") as f:
                f.write(text + "\n")
            st["last_brief_date"] = today
            store.save_state(st)
        time.sleep(max(5.0, cfg["cycle_minutes"] * 60 - (time.monotonic() - t0)))


if __name__ == "__main__":
    sys.exit(main())
