"""persistence_badge.py — @rpmrpm4 "step 2" concept, machine version (23 Aug 2026).

Every run appends today's pick symbols to results/history/persistence.json
(rolling `WINDOW` sessions). The next run counts, per symbol, in how many of
the last N sessions it appeared: that IS his Excel-pivot repetition check —
≥4 of 15-20 sessions = institutional-accumulation persistence → 🔁×N badge.

BADGE ONLY: this module never rejects or re-ranks anything (criteria frozen).
The workflow must `git add results/history/` so the file accumulates across runs.
"""

import json
import os

HISTORY_PATH = os.environ.get("PERSISTENCE_FILE", "results/history/persistence.json")
WINDOW = int(os.environ.get("PERSISTENCE_WINDOW", "20"))
PERSISTENT_MIN = int(os.environ.get("PERSISTENCE_MIN", "4"))


def load_history(path=HISTORY_PATH):
    """Tolerates missing/corrupt file — returns empty history."""
    try:
        with open(path, encoding="utf-8") as f:
            d = json.load(f)
        if isinstance(d, dict) and isinstance(d.get("records"), list):
            return d
    except Exception:
        pass
    return {"records": []}


def update_history(symbols, date_str, path=HISTORY_PATH, window=WINDOW):
    """Idempotent per date (a re-run on the same day replaces, never
    duplicates). Prunes to the last `window` dates. Returns the written hist."""
    hist = load_history(path)
    hist["records"] = [r for r in hist["records"] if r.get("date") != date_str]
    hist["records"].append({"date": date_str, "symbols": sorted(set(symbols or []))})
    hist["records"] = sorted(hist["records"], key=lambda r: r["date"])[-window:]
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(hist, f, indent=1)
    return hist


def repeat_counts(hist, window=WINDOW):
    """symbol → number of sessions present inside the window."""
    counts = {}
    for rec in (hist or {}).get("records", [])[-window:]:
        for s in rec.get("symbols", []) or []:
            counts[s] = counts.get(s, 0) + 1
    return counts


def badge_str(n, min_show=2):
    """🔁×N once a name has appeared in ≥ `min_show` sessions (×1 = noise)."""
    return f"🔁×{n}" if n >= min_show else ""


def is_persistent(n):
    """His rule of thumb: ≥4 repeats in the window = real accumulation."""
    return n >= PERSISTENT_MIN


def annotate(hits, counts, key="repeatInWindow"):
    """Attach the repeat count to each hit dict (in place, returns hits)."""
    for h in hits or []:
        h[key] = int(counts.get(h.get("symbol"), 0))
    return hits
