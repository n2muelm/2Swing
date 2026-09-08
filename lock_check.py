#!/usr/bin/env python3
"""🔒 FILTER LOCK GUARD — 2Swing (locked 08 Sep 2026, user order:
"conditions ko save and lock kar do, ab change nahi karenge").

This step runs FIRST, before any scan. It refuses the whole run (red, LOUD)
if any condition file differs from the sha256 pinned in LOCK_HASHES.json.
That makes ANY future change to the filters — by anyone, on any branch that
merges to main — impossible to apply silently: the run goes red and the
reason is printed here and in the Actions log.

To change a locked file (only with explicit user approval):
  1. make the edit,
  2. update LOCK_HASHES.json in the SAME commit (python3 -m lock_update),
  3. update the LOCK.md notes.
"""
import hashlib
import json
import os
import sys


def main() -> int:
    here = os.path.dirname(os.path.abspath(__file__))
    try:
        lock = json.load(open(os.path.join(here, "LOCK_HASHES.json"), encoding="utf-8"))
    except Exception as exc:
        print(f"🔒🚨 LOCK CHECK ERROR: LOCK_HASHES.json unreadable ({exc}) — run REFUSED")
        return 1
    bad = []
    for path, want in sorted(lock["files"].items()):
        try:
            got = hashlib.sha256(open(os.path.join(here, path), "rb").read()).hexdigest()
        except FileNotFoundError:
            bad.append(f"{path}: FILE MISSING (deleted!)")
            continue
        if got != want:
            bad.append(f"{path}: sha256 CHANGED ({got[:12]}… != pinned {want[:12]}…)")
    if bad:
        print("\n" + "═" * 74)
        print("🔒🚨 FILTER LOCK VIOLATION — this run is REFUSED to scan on changed")
        print("    conditions. Locked per user order 08 Sep 2026 ('save and lock,")
        print("    ab change nahi karenge'). Offending files:")
        for b in bad:
            print("    ❌", b)
        print("    Fix: restore the original file — or get explicit user approval and")
        print("    update LOCK_HASHES.json in the SAME commit (see LOCK.md).")
        print("═" * 74)
        return 1
    print(f"🔒 FILTER LOCK OK — {len(lock['files'])} locked files byte-identical "
          f"(locked {lock['locked_on']}: {lock['note']})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
