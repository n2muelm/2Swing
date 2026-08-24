#!/usr/bin/env python3
"""
explain_pick.py — Turn a 2Swing alert into a "Day-1 English" readout.

Bridges the NishantKumar Day-1 course (the TWO LINES = direction, sacrosanct
stop, never-chase-the-breakout, volume = conviction, left-side monsters) onto
the output of the n2muelm/2Swing engine (latest_results.json).

Usage:
    python3 explain_pick.py                     # explain every watchlist pick
    python3 explain_pick.py --symbol TITAN      # explain just TITAN
    python3 explain_pick.py --json              # machine-readable output
    python3 explain_pick.py --file /path/latest_results.json
    python3 explain_pick.py --top 10            # first N picks only

Input fields used (present in 2Swing latest_results.json):
    symbol, price, slPrice, slPts, t1, t2, qty, stars, aiPick, aiStars,
    candlePattern, changePercent, scanName, onWatchlist
"""

import argparse
import json
import math
import os
import sys

# ---------------------------------------------------------------------------
# Day-1 course knowledge (from data/concepts.json + modules)
# ---------------------------------------------------------------------------

# star -> direction read (5SwingGH star_rating.py logic)
STAR_DIRECTION = {
    5: "RISING — strong. Close > EMA10 > EMA20 > EMA50 > EMA200 (full higher-high stack)",
    4: "RISING — good. Close > EMA10 > EMA20 > EMA50",
    3: "RISING — moderate. Close > EMA20 > EMA50",
    2: "WEAK — Close > EMA50 only. Uptrend structure is thin.",
    1: "WEAK/FLAT — not above the EMA50. No confirmed uptrend (do not treat as a rising channel).",
}

# candlePattern -> Day-1 signal meaning
CANDLE_MEANING = {
    "BULLISH CANDLE": "Green body — buyers in control for the period.",
    "BULLISH MARUBOZU": "Strong green candle, near-full body — strong conviction (no rejection).",
    "BULLISH SHAVEN BOTTOM": "Green candle with no lower shadow — no support was tested intraday.",
    "DRAGONFLY DOJI": "Open=High=Close, long lower shadow — buyers rejected the low (possible bottom/reversal signal).",
    "HAMMER": "Small body + long lower shadow at a low — possible bullish reversal (sellers rejected).",
    "INVERTED HAMMER": "Small body + long upper shadow — possible reversal, but needs next-candle confirmation.",
    "BULLISH DOJI": "Tiny body — indecision after strength; watch for direction.",
    "BEARISH CANDLE": "Red body — sellers in control for the period.",
    "BEARISH MARUBOZU": "Strong red candle, near-full body — strong selling conviction.",
    "BEARISH DOJI": "Tiny body — indecision after weakness.",
    "GRAVESTONE DOJI": "Open=Low=Close, long upper shadow — buyers rejected at the high (possible top/reversal).",
    "SQUAT REVERSAL RECOVERY": "Large-range reversal bar — sharp turn (possible exhaustion/reversal).",
}

# scanName VCP score -> conviction read
def vcp_score(scan_name):
    """Extract the 'X/11' VCP composite score from the scanName string."""
    import re
    m = re.search(r"(\d+)/(\d+)", scan_name or "")
    if m:
        return int(m.group(1)), int(m.group(2))
    return None


def readout(pick):
    """Return a dict with the Day-1 readout for a single 2Swing pick."""
    sym = pick.get("symbol", "?")
    price = pick.get("price", 0.0) or 0.0
    sl_price = pick.get("slPrice", 0.0) or 0.0
    t1 = pick.get("t1", 0.0) or 0.0
    t2 = pick.get("t2", 0.0) or 0.0
    qty = pick.get("qty", 0) or 0
    stars = pick.get("stars", 0) or 0
    change = pick.get("changePercent", 0.0) or 0.0
    candle = pick.get("candlePattern", "")
    ai_pick = pick.get("aiPick", False)
    ai_stars = pick.get("aiStars", 0) or 0

    out = {"symbol": sym, "price": price, "slPrice": sl_price, "t1": t1, "t2": t2,
           "qty": qty, "stars": stars, "changePercent": change,
           "candlePattern": candle, "aiPick": ai_pick, "aiStars": ai_stars}

    # --- Direction (the two lines) ---
    out["direction"] = STAR_DIRECTION.get(stars, "Unknown star rating.")

    # --- Risk math (risk = (entry - SL) x qty) ---
    risk_per_share = round(price - sl_price, 2)
    total_risk = round(risk_per_share * qty, 2)
    out["riskPerShare"] = risk_per_share
    out["totalRisk"] = total_risk

    # --- Reward:Risk ---
    rr1 = round((t1 - price) / risk_per_share, 2) if risk_per_share > 0 else None
    rr2 = round((t2 - price) / risk_per_share, 2) if risk_per_share > 0 else None
    out["rrT1"] = rr1
    out["rrT2"] = rr2

    # --- RETEST vs EXTENDED (never chase the breakout) ---
    # progress through the SL->T1 range; low = near floor (retest), high = extended
    if t1 > sl_price and price > sl_price:
        progress = (price - sl_price) / (t1 - sl_price)
    else:
        progress = 0.5
    if progress < 0.25:
        out["breakoutStatus"] = "RETEST ✓ (near the floor / breakout zone — buyable dip, NOT chasing)"
    elif progress < 0.60:
        out["breakoutStatus"] = "MID — already moved, but not extended. Await a pullback for better R."
    else:
        out["breakoutStatus"] = "EXTENDED ⚠️ (has run toward T1 — risk of chasing. Wait for a retest.)"

    # --- Volume / conviction ---
    score = vcp_score(pick.get("scanName", ""))
    if score:
        s, tot = score
        if s >= tot:   # 11/11
            out["volumeConvict"] = "HIGH ✓ (VCP 11/11 — institutional-grade volume/coil confirmation)"
        elif s >= 9:
            out["volumeConvict"] = "GOOD (VCP %d/%d — strong, but not max conviction)" % (s, tot)
        else:
            out["volumeConvict"] = "MODERATE (VCP %d/%d — verify breakout volume before acting)" % (s, tot)
    else:
        out["volumeConvict"] = "Unknown scan score."

    # --- Candle reading ---
    out["candle"] = CANDLE_MEANING.get(candle, "Candle pattern: %s (see cheatsheet)." % candle)

    # --- Left-side monster / caution ---
    warnings = []
    if t2 > 0 and price > 0:
        stretch = (t2 - price) / price * 100
        if stretch > 25:
            warnings.append("T2 target is ~%d%% above price — check for a 'left-side monster' (historical supply) between here and T2 before trusting it." % round(stretch))
    if ai_pick and ai_stars and ai_stars < stars:
        warnings.append("AI overlay rates this LOWER (%d⭐) than the engine (%d⭐) — divergence; treat as lower conviction." % (ai_stars, stars))
    if candle and ("BEARISH" in candle or "GRAVESTONE" in candle):
        warnings.append("Last candle is BEARISH — the breakout candle is not bullish; wait for a green confirmation candle.")
    out["warnings"] = warnings

    return out


def fmt_readout(r):
    lines = []
    lines.append("=" * 62)
    lines.append("%s — DAY-1 READOUT  (price ₹%s)" % (r["symbol"], r["price"]))
    lines.append("=" * 62)
    lines.append("DIRECTION   : %s" % r["direction"])
    lines.append("BREAKOUT    : %s" % r["breakoutStatus"])
    lines.append("VOLUME      : %s" % r["volumeConvict"])
    lines.append("CANDLE      : %s" % r["candle"])
    lines.append("")
    lines.append("RISK (Day-1 formula  = (entry − SL) × qty):")
    lines.append("   entry ₹%s  |  SL ₹%s  |  risk/share ₹%s  |  qty %s  →  total risk ₹%s"
                 % (r["price"], r["slPrice"], r["riskPerShare"], r["qty"], r["totalRisk"]))
    lines.append("TARGETS     : T1 ₹%s (RR %s)  |  T2 ₹%s (RR %s)"
                 % (r["t1"], r["rrT1"], r["t2"], r["rrT2"]))
    lines.append("SACROSANCT  : SL ₹%s is your floor. A daily CLOSE below it = structure broken (exit)."
                 % r["slPrice"])
    if r["warnings"]:
        lines.append("⚠️  NOTES:")
        for w in r["warnings"]:
            lines.append("   - " + w)
    else:
        lines.append("NOTES       : None — clean setup.")
    lines.append("")
    return "\n".join(lines)


def main():
    ap = argparse.ArgumentParser(description="2Swing → Day-1 signal explainer")
    ap.add_argument("--symbol", help="explain only this symbol")
    ap.add_argument("--file", default=None,
                    help="path to latest_results.json (default: ./latest_results.json or 2Swing/latest_results.json)")
    ap.add_argument("--top", type=int, default=None, help="only explain the first N picks")
    ap.add_argument("--json", action="store_true", help="machine-readable JSON output")
    args = ap.parse_args()

    # locate input file
    candidates = [args.file] if args.file else []
    candidates += ["latest_results.json", os.path.join("2Swing", "latest_results.json"),
                   os.path.join("..", "2Swing", "latest_results.json")]
    path = None
    for c in candidates:
        if c and os.path.exists(c):
            path = c
            break
    if not path:
        sys.exit("Could not find latest_results.json. Pass --file <path>.")

    with open(path) as f:
        data = json.load(f)

    symbols = data.get("symbols", [])
    if args.symbol:
        symbols = [s for s in symbols if s.get("symbol") == args.symbol.upper()]
        if not symbols:
            sys.exit("Symbol %s not found in results." % args.symbol)
    if args.top:
        symbols = symbols[: args.top]

    if args.json:
        print(json.dumps([readout(s) for s in symbols], indent=2))
    else:
        print("# 2Swing scan: %s" % data.get("scanName", ""))
        print("# last updated: %s  |  %d picks" % (data.get("lastUpdated", "?"), len(symbols)))
        for s in symbols:
            print(fmt_readout(readout(s)))
        print("# End of readout — remember Day 1: TWO LINES = direction. Verify the chart yourself.")


if __name__ == "__main__":
    main()
