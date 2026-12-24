import json, os, sys
from datetime import datetime, timezone
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "research"))
import brief


def test_brief_counts(tmp_path, monkeypatch):
    j = tmp_path / "journal"; j.mkdir(); (tmp_path / "registry").mkdir()
    (tmp_path / "registry" / "approved.json").write_text("[]")
    now = datetime(2026, 12, 8, 6, tzinfo=timezone.utc)
    for i, (v, g) in enumerate([("REJECT", "walk_forward"), ("REJECT", "walk_forward"),
                                ("REJECT", "costs_x2"), ("APPROVE", None)]):
        (j / f"H-{i}.json").write_text(json.dumps({"gates": [], "verdict": v,
            "failed_gate": g, "ts": "2026-12-08T03:00:00Z"}))
    (j / "H-old.json").write_text(json.dumps({"gates": [], "verdict": "REJECT",
        "failed_gate": "x", "ts": "2026-11-01T03:00:00Z"}))
    monkeypatch.setattr(brief, "ROOT", str(tmp_path)); monkeypatch.setattr(brief, "J", str(j))
    b = brief.build(now, broker=False)
    assert b["ideas_tested"] == 4 and b["approved"] == 1
    assert b["top_reject"] == "walk_forward (2)"
    assert b["awaiting_signature"] == []


def risk_breaches(tmp_path, monkeypatch, now, checks):
    j = tmp_path / "journal"; j.mkdir()
    for i, (ts, breached) in enumerate(checks):
        (j / f"risk-{i}.json").write_text(json.dumps(
            {"ts": ts, "breaches": [{"limit": "max_strategy_weight"}] if breached else []}))
    monkeypatch.setattr(brief, "ROOT", str(tmp_path)); monkeypatch.setattr(brief, "J", str(j))
    return brief.build(now, broker=False)["breaches"]


def test_old_breaches_are_not_counted(tmp_path, monkeypatch):
    now = datetime(2026, 12, 23, 14, 49, tzinfo=timezone.utc)
    assert risk_breaches(tmp_path, monkeypatch, now, [
        ("2026-12-14T151752Z", True), ("2026-12-17T20:19:45Z", True),
        ("2026-12-22T201942Z", False)]) == 0


def test_recent_breach_is_counted(tmp_path, monkeypatch):
    now = datetime(2026, 12, 23, 14, 49, tzinfo=timezone.utc)
    assert risk_breaches(tmp_path, monkeypatch, now, [
        ("2026-12-22T152003Z", True), ("2026-12-22T201942Z", False)]) == 1


def test_friday_breach_still_shows_on_monday(tmp_path, monkeypatch):
    now = datetime(2026, 12, 21, 14, 49, tzinfo=timezone.utc)
    assert risk_breaches(tmp_path, monkeypatch, now, [
        ("2026-12-17T201945Z", True), ("2026-12-18T201923Z", True),
        ("not a time", False)]) == 1


def test_breach_with_unreadable_time_is_counted(tmp_path, monkeypatch):
    now = datetime(2026, 12, 23, 14, 49, tzinfo=timezone.utc)
    assert risk_breaches(tmp_path, monkeypatch, now, [
        ("not a time", True), (None, True), ("2026-12-22T201942Z", False)]) == 2
