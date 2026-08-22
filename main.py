#!/usr/bin/env python3
"""
2Swing — Unified Swing Engine (Chartink Atlas VCP + 5SwingGH Mega VCP)
Merged from:
  - chartink-tv-sync: Chartink Atlas "VCP - JohnXWick" → TV 2Swing
  - 5SwingGH: 19-Filter + Mega VCP Indicator → TV 2Swing

EXP BRANCH: pushes merged picks to TV watchlist "1Pre-Exp" (mirror) —
original main keeps pushing to "2Swing" and is untouched.
"""
import os, json, sys, subprocess, pathlib

def run_chartink():
    print("\n" + "="*60)
    print("📊 Step 1: Chartink Atlas VCP - JohnXWick (1Pre-Exp)")
    print("="*60)
    try:
        # chartink_to_tradingview.py expects ACCOUNTS_JSON or TV_SESSIONID
        # It will use TV_WATCHLIST_NAME=2Swing-Exp
        env = os.environ.copy()
        env["TV_WATCHLIST_NAME"] = "2Swing-Exp"
        # If ACCOUNTS_JSON secret is set, it will create accounts.json
        result = subprocess.run([sys.executable, "chartink_to_tradingview.py"], env=env, capture_output=False)
        print(f"Chartink exit: {result.returncode}")
        return result.returncode == 0
    except Exception as e:
        print(f"Chartink failed: {e}")
        return False

def run_gann_1d():
    """RETIRED (user, 22 Aug 2026): 'Gann experiment wasn't good'. The file
    stays parked but is never called — 2Swing-Exp now runs the mix
    (original VCP + Raj setups) via swing_exp_mixed.py."""
    print("💠 Gann 1D — RETIRED (not the active strategy)")
    return False


def run_swing_exp_mixed():
    print("\n" + "=" * 60)
    print("📈 2Swing-Exp: RS-VCP SWING (my design) → TV 2Swing-Exp (doji-retest locked on exp2)")
    print("=" * 60)
    try:
        result = subprocess.run([sys.executable, "swing_exp_mixed.py"], capture_output=False)
        print(f"Mix exit: {result.returncode}")
        return result.returncode == 0
    except Exception as e:
        print(f"Mix failed: {e}")
        return False


def run_pivot_ema_30m():
    print("\n" + "=" * 60)
    print("💠 Pivot Boss + EMA — 30m only → TV 1Pre-Exp")
    print("=" * 60)
    try:
        result = subprocess.run([sys.executable, "pivot_ema_30m_scanner.py"], capture_output=False)
        print(f"Pivot Boss + EMA exit: {result.returncode}")
        return result.returncode == 0
    except Exception as e:
        print(f"Pivot Boss + EMA failed: {e}")
        return False


def run_swing():
    print("\n" + "="*60)
    print("📈 Step 2: 5SwingGH Mega VCP (19-Filter)")
    print("="*60)
    try:
        env = os.environ.copy()
        env["TV_WATCHLIST_NAME"] = "2Swing-Exp"
        result = subprocess.run([sys.executable, "swing_engine.py"], env=env, capture_output=False)
        print(f"5Swing exit: {result.returncode}")
        return result.returncode == 0
    except Exception as e:
        print(f"5Swing failed: {e}")
        return False

def run_push():
    print("\n" + "=" * 60)
    print("🧩 Step 4: Combined TV push — fan + shakeout + ROC + flags")
    print("=" * 60)
    try:
        result = subprocess.run([sys.executable, "push_exp_watchlist.py"], capture_output=False)
        print(f"Push exit: {result.returncode}")
        return result.returncode == 0
    except Exception as e:
        print(f"Push failed: {e}")
        return False


def run_shakeout():
    print("\n" + "=" * 60)
    print("🎯 Step 3: Shakeout 2% — Minervini TTC + demand tail (Prakhar)")
    print("=" * 60)
    try:
        result = subprocess.run([sys.executable, "shakeout_scanner.py"], capture_output=False)
        print(f"Shakeout exit: {result.returncode}")
        return result.returncode == 0
    except Exception as e:
        print(f"Shakeout failed: {e}")
        return False


def merge_results():
    print("\n" + "="*60)
    print("🔗 Step 3: Merge results → TV 2Swing (mirror)")
    print("="*60)
    # Both scripts write latest_results.json (chartink overwrites, swing overwrites)
    # We need to merge them intelligently
    # Chartink writes latest_results.json with symbols from Atlas
    # Swing writes latest_results.json with symbols from 5Swing scan
    # For now, swing_engine is the primary (it already pushes to TV 2Swing)
    # Chartink also pushes to TV 2Swing, so the last push wins
    # Instead, we will merge the two latest_results.json files if both exist
    # Since they overwrite each other, we need to capture chartink's output before swing overwrites
    # Workaround: chartink writes to chartink_results.json, swing to swing_results.json
    # For now, just ensure at least one exists
    import pathlib, json
    chartink_path = pathlib.Path("chartink_results.json")
    swing_path = pathlib.Path("latest_results.json")
    # If chartink was run, it would have overwritten latest_results.json, so we need to handle
    # For merged repo, we will make chartink write to chartink_results.json and swing to swing_results.json
    # Then merge
    merged = {"chartink": [], "swing": [], "merged": []}
    if chartink_path.exists():
        try:
            with open(chartink_path) as f:
                merged["chartink"] = json.load(f).get("symbols", [])
        except: pass
    if swing_path.exists():
        try:
            with open(swing_path) as f:
                data = json.load(f)
                merged["swing"] = data.get("symbols", []) if "symbols" in data else []
        except: pass
    print(f"Chartink picks: {len(merged['chartink'])}, Swing picks: {len(merged['swing'])}")
    return True

if __name__ == "__main__":
    # Ensure TV watchlist name is exactly 1Pre-Exp (Pivot Boss + EMA 30m target)
    os.environ["TV_WATCHLIST_NAME"] = "1Pre-Exp"
    print("2Swing — Unified Swing Engine (exp branch)")
    print("Pivot Boss + EMA 30m → TV watchlist '1Pre-Exp' (pre-open confluence scan)")
    print(f"TV_WATCHLIST_NAME={os.environ['TV_WATCHLIST_NAME']}")

    # For the merged repo, we run swing_engine as primary (it has full 5K risk, TV push)
    # Chartink (Engine 1) is optional: it runs when ACCOUNTS_JSON is present,
    # or when the workflow passes INCLUDE_CHARTINK=1 (the Atlas dashboard
    # 447848 widget is public — no login needed).
    has_accounts = os.environ.get("ACCOUNTS_JSON") or os.path.exists("accounts.json")
    include_chartink = os.environ.get("INCLUDE_CHARTINK") == "1"
    if has_accounts or include_chartink:
        run_chartink()
    else:
        print("Skipping Chartink (no ACCOUNTS_JSON and INCLUDE_CHARTINK != 1) — running 5SwingGH only")

    # Pivot Boss + EMA 30m (1Pre-Exp, Chartink mirror — paused via repo var)
    run_pivot_ema_30m()

    # 2Swing-Exp = RS-VCP swing (my design, 22 Aug 2026); user setup locked on exp2
    run_swing_exp_mixed()

    print("\n✅ 1Pre-Exp run done — TV '1Pre-Exp' = Pivot Boss + EMA 30m")
