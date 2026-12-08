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
