"""Offline tests: no network. Run: python -m unittest discover -s memebot/tests"""
import json
import os
import shutil
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import memebot as mb

CFG = mb.load_config(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "config.json"))
NOW = datetime(2026, 12, 17, 3, 30, tzinfo=timezone.utc)


def pair(mint, liq=50000, age_h=5, vol=20000, price=1.0, h1=0.0):
    return {"chainId": "solana", "pairAddress": "P" + mint, "dexId": "raydium",
            "baseToken": {"address": mint, "symbol": mint.upper()}, "priceUsd": str(price),
            "liquidity": {"usd": liq}, "volume": {"h1": vol}, "priceChange": {"h1": h1},
            "pairCreatedAt": int((NOW - timedelta(hours=age_h)).timestamp() * 1000)}


def candles(cur, confirmed_high):
    h = int(NOW.timestamp()) // 3600 * 3600
    return [[h, 1, cur, 1, cur, 100], [h - 3600, 1, confirmed_high, 0.9, 1, 100]]


class FakeHttp:
    def __init__(self):
        self.errors, self.calls = [], 0


class FakeMarket:
    """Scripted market. mark_values: mint -> gross USD for the position."""

    def __init__(self, cands, pairs, ohlcv=None, rug=None, impact=0.005, mark_values=None, sol=100.0):
        self.h = FakeHttp()
        self.cands, self.pairs = cands, pairs
        self.ohlcv_by_pool = ohlcv or {}
        self.rug = rug or {}
        self.impact, self.mark_values, self._sol = impact, mark_values or {}, sol
        self._sol_usd = None

    def gt_new_pools(self):
        return [{"mint": m, "source": "geckoterminal_new_pools"} for m in self.cands], True

    def dex_latest_profiles(self):
        return [{"mint": self.cands[0], "source": "dexscreener_latest_profiles"}] if self.cands else [], True

    def dex_pairs(self, mints):
        return {m: self.pairs.get(m) for m in mints}

    def dex_pair(self, a):
        return None

    def ohlcv_hour(self, pool):
        return self.ohlcv_by_pool.get(pool)

    def rug_summary(self, mint):
        return self.rug.get(mint, {"score_normalised": 10, "lpLockedPct": 99.0, "risks": []})

    def sol_usd(self):
        return self._sol

    def quote(self, i, o, amt):
        if i == mb.SOL_MINT:
            return {"outAmount": str(amt * 1000), "priceImpactPct": str(self.impact)}
        v = self.mark_values.get(i)
        return None if v is None else {"outAmount": str(int(v / self._sol * 1e9)), "priceImpactPct": "0"}


class Base(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.kill = os.path.join(self.d, "KILL")
        self.out = []
        self.store = mb.Store(os.path.join(self.d, "rt"))
        self.t = NOW

    def tearDown(self):
        shutil.rmtree(self.d)

    def bot(self, market):
        return mb.Bot(CFG, self.store, market, self.kill, clock=lambda: self.t, out=self.out.append)


class TestRules(unittest.TestCase):
    def test_sieve(self):
        self.assertIn("ペアなし", mb.sieve(None, CFG, NOW))
        self.assertIn("流動性", mb.sieve(pair("a", liq=14999), CFG, NOW))
        self.assertIn("時間", mb.sieve(pair("a", age_h=49), CFG, NOW))
        self.assertIn("出来高", mb.sieve(pair("a", vol=9999), CFG, NOW))
        self.assertIsNone(mb.sieve(pair("a"), CFG, NOW))

    def test_signal_ohlcv_and_fallback(self):
        f, m, _ = mb.signal(candles(1.2, 1.1), pair("a"), CFG, NOW)
        self.assertTrue(f); self.assertEqual(m, "ohlcv_1h_breakout")
        f, m, _ = mb.signal(candles(1.0, 1.1), pair("a"), CFG, NOW)
        self.assertFalse(f)
        f, m, _ = mb.signal(None, pair("a", h1=8.0), CFG, NOW)
        self.assertTrue(f); self.assertEqual(m, "dexscreener_h1_change_fallback")
        f, m, _ = mb.signal(None, pair("a", h1=7.9), CFG, NOW)
        self.assertFalse(f)

    def test_signal_uses_latest_as_confirmed_when_no_forming_candle(self):
        h = int(NOW.timestamp()) // 3600 * 3600
        f, m, d = mb.signal([[h - 3600, 1, 1.1, 1, 1, 1]], pair("a", price=1.2), CFG, NOW)
        self.assertTrue(f); self.assertEqual(d["confirmed_ts"], h - 3600)

    def test_rug(self):
        self.assertIsNotNone(mb.rug_verdict(None, CFG)[0])
        self.assertIn("danger", mb.rug_verdict({"score_normalised": 1, "risks": [{"name": "x", "level": "danger"}]}, CFG)[0])
        self.assertIsNotNone(mb.rug_verdict({"score_normalised": 60, "risks": []}, CFG)[0])
        r, rec = mb.rug_verdict({"score_normalised": 59, "lpLockedPct": 80, "risks": [{"name": "w", "level": "warn"}]}, CFG)
        self.assertIsNone(r); self.assertEqual(rec["lpLockedPct"], 80)

    def test_exit_rules(self):
        pos = {"cost_usd": 100.0, "opened_at": mb.iso(NOW)}
        self.assertEqual(mb.exit_reason(pos, 160, CFG, NOW), "take_profit")
        self.assertEqual(mb.exit_reason(pos, 65, CFG, NOW), "stop_loss")
        self.assertIsNone(mb.exit_reason(pos, 120, CFG, NOW))
        self.assertEqual(mb.exit_reason(pos, 120, CFG, NOW + timedelta(hours=6)), "time_exit")


class TestSafety(unittest.TestCase):
    def test_no_swap_endpoint(self):
        mb.check_url("https://lite-api.jup.ag/swap/v1/quote?x=1")
        for bad in ["https://lite-api.jup.ag/swap/v1/swap", "https://lite-api.jup.ag/swap/v1/swap-instructions",
                    "https://example.com/x", "http://api.dexscreener.com/x"]:
            with self.assertRaises(mb.ForbiddenEndpoint):
                mb.check_url(bad)

    def test_source_has_no_wallet_or_swap_calls(self):
        src = open(mb.__file__, encoding="utf-8").read()
        for word in ["/swap/v1/swap", "privateKey", "secretKey", "Keypair", "sendTransaction", "method=\"POST\""]:
            self.assertNotIn(word, src)

    def test_rate_limit_spacing(self):
        t = [0.0]; slept = []
        def sleep(s): slept.append(s); t[0] += s
        class R:
            def __enter__(s): return s
            def __exit__(s, *a): pass
            def read(s): return b"{}"
        h = mb.Http({"api.dexscreener.com": 1.2}, sleep=sleep, clock=lambda: t[0], opener=lambda r, timeout: R())
        h.get("https://api.dexscreener.com/a"); h.get("https://api.dexscreener.com/b")
        self.assertAlmostEqual(sum(slept), 1.2)


class TestCycle(Base):
    def test_full_cycle_logs_every_candidate(self):
        mk = FakeMarket(["good", "thin", "flat", "rug", "gone"],
                        {"good": pair("good"), "thin": pair("thin", liq=1000), "flat": pair("flat"),
                         "rug": pair("rug")},
                        ohlcv={"Pgood": candles(1.2, 1.1), "Pflat": candles(1.0, 1.1), "Prug": candles(1.2, 1.1)},
                        rug={"rug": {"score_normalised": 90, "risks": []}})
        cfg_before = open(os.path.join(os.path.dirname(mb.__file__), "config.json"), "rb").read()
        self.bot(mk).cycle()
        dec = {d["mint"]: d["decision"] for d in self.store.read_jsonl("decisions.jsonl")}
        self.assertEqual(dec, {"good": "executed", "thin": "excluded", "flat": "analyzed",
                               "rug": "excluded", "gone": "excluded"})
        st = self.store.load_state(CFG)
        self.assertEqual(st["analyzed_total"], 5)
        self.assertEqual(len(st["positions"]), 1)
        self.assertAlmostEqual(st["positions"][0]["cost_usd"], 50.0, places=4)
        self.assertAlmostEqual(st["cash"], 950.0, places=4)
        self.assertEqual(mb.log_completeness(self.store)["mismatched_count"], 0)
        self.assertIn("分析5件・除外3件・見送り0件・実行1件・保有1件", self.out[0])
        self.assertEqual(cfg_before, open(os.path.join(os.path.dirname(mb.__file__), "config.json"), "rb").read())

    def test_price_impact_skip(self):
        mk = FakeMarket(["a"], {"a": pair("a")}, ohlcv={"Pa": candles(1.2, 1.1)}, impact=0.02)
        self.bot(mk).cycle()
        d = self.store.read_jsonl("decisions.jsonl")[0]
        self.assertEqual(d["decision"], "skipped"); self.assertIn("価格インパクト", d["reason"])

    def test_max_positions_and_cooldown_and_restart(self):
        names = ["a%d" % i for i in range(7)]
        mk = FakeMarket(names, {n: pair(n) for n in names}, ohlcv={"P" + n: candles(1.2, 1.1) for n in names})
        self.bot(mk).cycle()
        st = self.store.load_state(CFG)
        self.assertEqual(len(st["positions"]), 5)
        # restart: new bot object reads state; position a0 hits take-profit
        cost = st["positions"][0]["cost_usd"]
        mk2 = FakeMarket(["a0"], {"a0": pair("a0")}, ohlcv={"Pa0": candles(1.2, 1.1)},
                         mark_values={n: cost for n in names} | {"a0": cost * 1.7})
        self.t = NOW + timedelta(minutes=10)
        self.bot(mk2).cycle()
        st = self.store.load_state(CFG)
        self.assertEqual(st["wins"], 1)
        t = st["closed"][0]
        self.assertAlmostEqual(t["proceeds_usd"], cost * 1.7 * 0.99, places=4)
        d = self.store.read_jsonl("decisions.jsonl")[-1]
        self.assertEqual(d["decision"], "skipped"); self.assertIn("再エントリー禁止", d["reason"])

    def test_kill_switch(self):
        mk = FakeMarket(["a"], {"a": pair("a")}, ohlcv={"Pa": candles(1.2, 1.1)})
        self.bot(mk).cycle()
        cost = self.store.load_state(CFG)["positions"][0]["cost_usd"]
        open(self.kill, "w").close()
        mk.mark_values = {"a": cost * 0.9}
        self.assertEqual(self.bot(mk).cycle(), "killed")
        st = self.store.load_state(CFG)
        self.assertEqual(st["positions"], []); self.assertTrue(st["halted"])
        self.assertEqual(st["closed"][0]["exit_reason"], "kill_switch")
        self.assertEqual(self.bot(mk).cycle(), "killed")  # stays stopped while KILL exists


class TestGates(Base):
    def make_state(self, pnls, days=15, dd=50.0):
        st = self.store.load_state(CFG)
        st["started_at"] = mb.iso(NOW - timedelta(days=days))
        st["max_drawdown_usd"] = dd
        for i, p in enumerate(pnls):
            cost = 50.0
            gross = (cost + p) / 0.99
            st["closed"].append({"id": "t%d" % i, "cost_usd": cost, "gross_exit_usd": gross, "pnl_usd": p,
                                 "closed_at": mb.iso(NOW)})
            self.store.append("decisions.jsonl", {"cycle_id": "c%d" % i, "decision": "executed", "position_id": "t%d" % i})
            self.store.append("cycles.jsonl", {"cycle_id": "c%d" % i, "candidates": 1})
        st["analyzed_total"] = len(pnls)
        return st

    def test_insufficient(self):
        g = mb.evaluate_gates(self.make_state([5.0] * 10), CFG, self.store, NOW)
        self.assertEqual(g["verdict"], "判定材料不足"); self.assertEqual(g["trades_left"], 20)
        g = mb.evaluate_gates(self.make_state([5.0] * 30, days=3), CFG, self.store, NOW)
        self.assertEqual(g["verdict"], "判定材料不足")

    def test_pass(self):
        g = mb.evaluate_gates(self.make_state([5.0] * 30), CFG, self.store, NOW)
        self.assertEqual(g["verdict"], "合格", g)

    def test_cost_stress_fails_thin_edge(self):
        g = mb.evaluate_gates(self.make_state([0.2] * 30), CFG, self.store, NOW)
        self.assertEqual(g["verdict"], "不合格"); self.assertFalse(g["gates"][1]["pass"])

    def test_outlier_dependence(self):
        g = mb.evaluate_gates(self.make_state([400.0, 300.0, 200.0] + [-5.0] * 27), CFG, self.store, NOW)
        self.assertFalse(g["gates"][2]["pass"])

    def test_drawdown(self):
        g = mb.evaluate_gates(self.make_state([5.0] * 30, dd=201), CFG, self.store, NOW)
        self.assertFalse(g["gates"][3]["pass"])

    def test_missing_logs(self):
        st = self.make_state([5.0] * 30)
        self.store.append("cycles.jsonl", {"cycle_id": "lost", "candidates": 4})
        g = mb.evaluate_gates(st, CFG, self.store, NOW)
        self.assertFalse(g["gates"][4]["pass"])

    def test_brief_format(self):
        st = self.make_state([5.0, -3.0])
        txt = mb.brief(st, CFG, self.store, NOW)
        for k in ["分析した候補の累計", "本日の新規ポジション", "本日の決済", "仮想残高", "最大ドローダウン",
                  "ルール違反・異常", "判定ゲートまで"]:
            self.assertIn(k, txt)


if __name__ == "__main__":
    unittest.main()
