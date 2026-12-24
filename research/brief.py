"""Morning brief of Listing 11. Read-only: it never promotes, trades or edits
anything but its own brief file.

Usage: python research/brief.py [--no-broker]
Writes journal/brief-<YYYY-MM-DD>.json and prints it.
"""
import glob, json, os, sys, urllib.request
from collections import Counter
from datetime import datetime, timedelta, timezone
import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
J = os.path.join(ROOT, "journal")
PAPER_URL = "https://paper-api.alpaca.markets/v2/account"   # paper only, never live


def load_journal():
    out = []
    for f in glob.glob(os.path.join(J, "*.json")):
        try:
            d = json.load(open(f, encoding="utf-8"))
        except Exception:
            continue
        if isinstance(d, dict):
            d["_file"] = os.path.basename(f); out.append(d)
    return out


def parse_ts(s):
    # journal files use both 2026-12-14T15:17:52Z and 2026-12-14T151752Z
    for fmt in ("%Y-%m-%dT%H:%M:%SZ", "%Y-%m-%dT%H%M%SZ"):
        try:
            return datetime.strptime(s, fmt).replace(tzinfo=timezone.utc)
        except (TypeError, ValueError):
            continue
    return None


def current_breaches(js, now, since):
    """Risk checks with a breach that are under 24 hours old, or that are the
    latest check (Friday's breach must still show on Monday). A check whose
    time cannot be read counts as current, so a breach is never hidden."""
    risk = [(parse_ts(d.get("ts")), d) for d in js
            if d.get("_file", "").startswith("risk-")]
    latest = max((t for t, _ in risk if t), default=None)
    return [d for t, d in risk if d.get("breaches")
            and (t is None or t >= since or t == latest)]


def data_age_bars(now):
    p = os.path.join(ROOT, "data", "raw", "SPY_1d.csv")
    if not os.path.exists(p):
        return None
    last = pd.read_csv(p, index_col=0, parse_dates=True).index[-1]
    last_day = np.datetime64(last.date())
    # sessions that have closed since the last bar (21:00 UTC close, weekdays)
    today = np.datetime64(now.date())
    closed_today = now.hour >= 21
    n = int(np.busday_count(last_day + np.timedelta64(1, 'D'), today + np.timedelta64(1 if closed_today else 0, 'D')))
    return max(n, 0)


def paper_pnl_day():
    key, sec = os.environ.get("ALPACA_API_KEY"), os.environ.get("ALPACA_SECRET_KEY")
    if not (key and sec):
        return None
    req = urllib.request.Request(PAPER_URL, headers={
        "APCA-API-KEY-ID": key, "APCA-API-SECRET-KEY": sec})
    with urllib.request.urlopen(req, timeout=15) as r:
        a = json.load(r)
    eq, last = float(a["equity"]), float(a["last_equity"])
    return {"pnl_day": f"{(eq / last - 1) * 100:+.2f}%" if last else None,
            "equity": round(eq, 2), "since_start": f"{(eq / 100000 - 1) * 100:+.2f}%"}


def build(now=None, broker=True):
    now = now or datetime.now(timezone.utc)
    since = now - timedelta(hours=24)
    js = load_journal()
    tested = [d for d in js if "gates" in d and (parse_ts(d.get("ts", "")) or now) >= since]
    approved = [d for d in tested if d.get("verdict") == "APPROVE"]
    rejects = Counter(d.get("failed_gate") for d in tested if d.get("verdict") == "REJECT")
    top = rejects.most_common(1)
    breaches = current_breaches(js, now, since)
    quarantined = [d["_file"] for d in js if d.get("verdict") == "QUARANTINED"]
    reg_path = os.path.join(ROOT, "registry", "approved.json")
    reg = json.load(open(reg_path)) if os.path.exists(reg_path) else []
    live = [r for r in reg if r.get("stage") in ("paper", "pilot", "scale")]
    sigs = {os.path.splitext(f)[0] for f in os.listdir(os.path.join(ROOT, "signatures"))
            if not f.startswith(".")} if os.path.isdir(os.path.join(ROOT, "signatures")) else set()
    awaiting = [f"{r['id']}: paper to pilot" for r in reg
                if r.get("stage") == "paper" and r.get("paper_days", 0) >= 60
                and r["id"] not in sigs]
    acct = {"pnl_day": None}
    if broker:
        try:
            acct = paper_pnl_day() or acct
        except Exception as e:
            acct = {"pnl_day": f"unavailable ({type(e).__name__})"}
    return {
        "date": now.strftime("%Y-%m-%d"),
        "ideas_tested": len(tested),
        "approved": len(approved),
        "top_reject": f"{top[0][0]} ({top[0][1]})" if top else None,
        "live": {"strategies": len(live), **acct},
        "breaches": len(breaches),
        "data_age_bars": data_age_bars(now),
        "quarantined": quarantined,
        "awaiting_signature": awaiting,
    }


if __name__ == "__main__":
    b = build(broker="--no-broker" not in sys.argv)
    with open(os.path.join(J, f"brief-{b['date']}.json"), "w", encoding="utf-8") as f:
        json.dump(b, f, indent=2, ensure_ascii=False)
    lv = b["live"]
    txt = (f"# 朝のブリーフ {b['date']}\n\n"
           f"- 仮想資金: {lv.get('equity', '不明')} ドル（開始から {lv.get('since_start', '不明')}、本日 {lv.get('pnl_day')}）\n"
           f"- 運用中の戦略: {lv['strategies']} 件\n"
           f"- 24時間で検証したアイデア: {b['ideas_tested']} 件、合格 {b['approved']} 件"
           f"（最多の不合格理由: {b['top_reject'] or 'なし'}）\n"
           f"- リスク上限の違反: {b['breaches']} 件、データの遅れ: {b['data_age_bars']} 日\n"
           f"- 隔離したデータ: {', '.join(b['quarantined']) or 'なし'}\n"
           f"- あなたの署名待ち: {', '.join(b['awaiting_signature']) or 'なし'}\n")
    with open(os.path.join(ROOT, "brief-latest.md"), "w", encoding="utf-8") as f:
        f.write(txt)
    print(json.dumps(b, indent=2, ensure_ascii=False))
