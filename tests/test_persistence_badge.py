#!/usr/bin/env python3
"""Persistence badge tests (@rpmrpm4 step-2 concept)."""
import persistence_badge as pb


def test_window_prunes_to_20(tmp_path):
    p = str(tmp_path / "hist.json")
    for i in range(1, 26):
        pb.update_history(["AAA"], f"2026-08-{i:02d}", path=p)
    hist = pb.load_history(p)
    assert len(hist["records"]) == 20
    assert hist["records"][0]["date"] == "2026-08-06"   # oldest 5 pruned
    assert pb.repeat_counts(hist)["AAA"] == 20


def test_same_day_update_replaces_not_duplicates(tmp_path):
    p = str(tmp_path / "hist.json")
    pb.update_history(["AAA", "BBB"], "2026-08-23", path=p)
    h2 = pb.update_history(["AAA"], "2026-08-23", path=p)   # re-run same day
    assert len(h2["records"]) == 1
    assert pb.repeat_counts(h2)["AAA"] == 1 and "BBB" not in pb.repeat_counts(h2)


def test_counts_and_badges():
    hist = {"records": [
        {"date": f"2026-08-{d:02d}", "symbols": ["WIN", "MID"]} for d in range(1, 5)
    ] + [{"date": "2026-08-05", "symbols": ["MID"]}]}
    c = pb.repeat_counts(hist, window=10)
    assert c["WIN"] == 4 and c["MID"] == 5
    assert pb.is_persistent(c["WIN"]) and pb.is_persistent(c["MID"])
    assert pb.badge_str(5) == "🔁×5"
    assert pb.badge_str(1) == ""      # don't show noise


def test_annotate_and_missing_file(tmp_path):
    h = pb.load_history(str(tmp_path / "nope.json"))
    assert h == {"records": []}
    hits = [{"symbol": "AAA"}, {"symbol": "ZZZ"}]
    pb.annotate(hits, {"AAA": 3})
    assert hits[0]["repeatInWindow"] == 3 and hits[1]["repeatInWindow"] == 0
