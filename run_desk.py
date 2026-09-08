#!/usr/bin/env python3
"""2Swing UNIFIED run — desk runner (08 Sep 2026 merge).

Runs one desk module's main() (swing_engine | doji_desk | rsvcp_desk).
A crashing desk must NOT hide the other desks: the failure is recorded in
<desk>.FAILED (committed to the repo for audit), printed loudly, and the run
continues — the merged publisher turns it into a visible ⚠️ section in the TV
list instead of a silent zero.
"""
import importlib
import os
import sys
import traceback


def main() -> int:
    if len(sys.argv) < 2:
        print("usage: python run_desk.py <desk_module>")
        return 2
    module_name = sys.argv[1]
    # merged run: desks never push TV themselves; the merged publisher is the
    # sole writer of the '2Swing' watchlist.
    os.environ.setdefault("DESK_TV_PUSH", "0")
    os.environ.setdefault("MARKET_DATA_FILE", "market_data.pkl")
    module = importlib.import_module(module_name)
    try:
        rc = module.main()
        stale_marker = f"{module_name}.FAILED"
        if os.path.exists(stale_marker):
            os.remove(stale_marker)
            print(f"🧹 cleared stale {stale_marker} left by a previous failed run")
        print(f"✅ desk {module_name} done")
        return int(rc) if isinstance(rc, int) else 0
    except SystemExit as exc:
        code = exc.code
        print(f"⚠️ desk {module_name} exited early (code {code})")
        with open(f"{module_name}.FAILED", "w") as f:
            f.write(f"desk {module_name} exited early with code {code}\n")
        return 0
    except Exception:
        tb = traceback.format_exc()
        print(f"⚠️⚠️ DESK FAILED: {module_name} — other desks will still publish; "
              f"this desk will show a ⚠️ line in the merged TV list")
        print(tb)
        with open(f"{module_name}.FAILED", "w") as f:
            f.write(tb)
        return 0


if __name__ == "__main__":
    sys.exit(main())
