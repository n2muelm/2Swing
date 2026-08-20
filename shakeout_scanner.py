#!/usr/bin/env python3
"""
shakeout_scanner.py — "SHAKEOUT 2% MINERVINI TTC EMA — NOT SO FAR FROM HOME"
by @StocksbyPrakhar (Chartink scan), vendored into the 2Swing-Exp branch only.

18 conditions, cash segment, verbatim from the Chartink clause list:

  Trend Template (Minervini):
   1. Close > EMA50
   2. (Close − EMA50) / EMA50 < 0.16          ("not so far from home")
   3. EMA50 > EMA150
   4. Close > EMA150
   5. Close > EMA200
   6. EMA150 > EMA200
   7. EMA50 > EMA200
   8. Close >= Weekly Max(52, High) * 0.85    (within 15% of 52-week high)
   9. Volume > 5000
  10. Market Cap <= 40000 Cr
  11. Max(23, High) / Min(23, Low) <= 1.30    (loose coil)
  12. Max(5,  High) / Min(5,  Low) <= 1.20    (tight 5-day range)
  13. Max(3,  High) / Min(3,  Low) <= 1.14    (tight 3-day range)
  14. Market Cap > 100 Cr
  15. Abs(Close − Close[1]) / Close[1] < 0.02 (shakeout day contained ≤2%)
  16. EMA20(Close) * SMA20(Volume) >= 30,000,000 (₹3 Cr turnover)
  17. Close − Low >= 0.65 * (High − Low)      (close in top 35% of range)
  18. Open  − Low >= 0.65 * (High − Low)      (open in top 35% of range)

Output: merged into the '2Swing-Exp' TradingView watchlist as a
"🎯 SHAKEOUT" section on top of the 🏆 EMA-fan picks (single final push).
2Swing main is untouched — this file exists on the exp branch only.
"""

import os
import json
import math
import sys
import requests
import pandas as pd
from datetime import datetime, timedelta

# Reuse the exp-branch engine helpers (same repo — formula isolation kept)
from prakhar_scanners import evaluate_roc, evaluate_flag, scan_symbols, load_fno_set
from swing_engine import (
    RISK_APPETITE,
    _download_yahoo_batched,
    get_tradingview_accounts,
    update_tradingview_final,
    send_telegram_alert,
    tv_separator,
    nse_to_tv_ticker,
    round_qty_5k_rule,
    load_scan_universe,
    NSE_UNIVERSE_CAPS,
)

SCAN_NAME = "SHAKEOUT 2% · Minervini TTC · EMA not-so-far-from-home (Prakhar)"
DEFAULT_MCAP_CR = 10000.0  # unknown names default between the 100-40000 bounds

# ─────────────────────────────────────────────────────────────────────────────
# PURE CONDITION ENGINE (tested offline)
# ─────────────────────────────────────────────────────────────────────────────
def ema(series: pd.Series, span: int) -> float:
    return float(series.ewm(span=span, adjust=False).mean().iloc[-1])


def evaluate_shakeout(df: pd.DataFrame, w52_high: float, mcap_cr: float) -> dict:
    """All 18 Chartink clauses. df = daily bars (Open/High/Low/Close/Volume).
    Returns dict with 'pass' (all true) + detail fields, or {} on short history."""
    if df is None or len(df) < 60:
        return {}
    close = df["Close"]
    high = df["High"]
    low = df["Low"]
    vol = df["Volume"]
    o = df["Open"].iloc[-1]
    c = float(close.iloc[-1])
    h = float(high.iloc[-1])
    l = float(low.iloc[-1])
    v = float(vol.iloc[-1])
    c1 = float(close.iloc[-2]) if len(close) >= 2 else c

    e50, e150, e200 = ema(close, 50), ema(close, 150), ema(close, 200)
    e20 = ema(close, 20)
    v20 = float(vol.rolling(20).mean().iloc[-1])

    r23 = float(high.iloc[-23:].max()) / max(1e-9, float(low.iloc[-23:].min()))
    r5 = float(high.iloc[-5:].max()) / max(1e-9, float(low.iloc[-5:].min()))
    r3 = float(high.iloc[-3:].max()) / max(1e-9, float(low.iloc[-3:].min()))

    checks = {
        "c_above_ema50": c > e50,
        "c_not_extended_16pct": ((c - e50) / e50) < 0.16 if e50 > 0 else False,
        "c_ema50_gt_150": e50 > e150,
        "c_above_ema150": c > e150,
        "c_above_ema200": c > e200,
        "c_ema150_gt_200": e150 > e200,
        "c_ema50_gt_200": e50 > e200,
        "c_near_52w_high": c >= (w52_high * 0.85) if w52_high > 0 else False,
        "c_vol_gt_5000": v > 5000,
        "c_mcap_lte_40000": mcap_cr <= 40000.0,
        "c_range23_lte_1_30": r23 <= 1.30,
        "c_range5_lte_1_20": r5 <= 1.20,
        "c_range3_lte_1_14": r3 <= 1.14,
        "c_mcap_gt_100": mcap_cr > 100.0,
        "c_move_lt_2pct": abs(c - c1) / c1 < 0.02 if c1 > 0 else False,
        "c_turnover_3cr": (e20 * v20) >= 30_000_000.0,
        "c_close_demand_tail": (c - l) >= 0.65 * (h - l),
        "c_open_demand_tail": bool((o - l) >= 0.65 * (h - l)),
    }
    return {
        "pass": bool(all(checks.values())),
        "checks": checks,
        "demand_tail_pct": round((c - l) / max(1e-9, (h - l)) * 100.0, 1),
        "ext50_pct": round((c / e50 - 1.0) * 100.0, 1) if e50 > 0 else 0.0,
        "range3": round(r3, 3),
        "range5": round(r5, 3),
        "range23": round(r23, 3),
        "price": round(c, 2),
        "ema50": round(e50, 2),
        "mcap_cr": round(mcap_cr, 1),
    }


# ─────────────────────────────────────────────────────────────────────────────
# TV MARKET CAP (scanner API — public, batch of 150)
# ─────────────────────────────────────────────────────────────────────────────
def fetch_tv_mcap(symbols):
    out = {}
    tickers = [f"NSE:{s}" for s in symbols]
    for i in range(0, len(tickers), 150):
        chunk = tickers[i:i + 150]
        try:
            resp = requests.post(
                "https://scanner.tradingview.com/india/scan",
                json={"symbols": {"tickers": chunk}, "columns": ["market_cap_basic"]},
                headers={"Content-Type": "application/json"},
                timeout=25,
            )
            for row in (resp.json().get("data") or []):
                sym = str(row.get("s", "")).replace("NSE:", "").upper()
                d = row.get("d") or []
                if sym and d and d[0]:
                    out[sym] = float(d[0]) / 1e7  # TV rupees -> Crore INR
        except Exception as e:
            print(f"⚠️ TV mcap batch {i // 150} failed: {e}")
    return out


# ─────────────────────────────────────────────────────────────────────────────
# PAYLOAD & PUSH
# ─────────────────────────────────────────────────────────────────────────────
def build_shakeout_payload(items, risk=RISK_APPETITE, leaderboard=""):
    ist_now = datetime.now() + timedelta(hours=5, minutes=30)
    payload = [
        f"###Last updated: {ist_now.strftime('%d.%m.%y %I:%M %p IST')}",
        f"###₹{risk} risk per stock",
        "###2Swing-Exp · 🎯 Shakeout (Prakhar) + 🏆 EMA fan",
    ]
    if leaderboard:
        payload.append(f"###{leaderboard}")
    sep_i = 0
    if items:
        payload.append(tv_separator(sep_i))
        sep_i += 1
        payload.append("###🎯 SHAKEOUT · MINERVINI TTC + 2% DEMAND TAIL")
        for it in items:
            row = dict(it)
            sl_pts = row.get("sl_pts") or 0
            if sl_pts > 0:
                row["qty"] = max(10, int(math.floor((risk / sl_pts) / 10.0)) * 10)
            payload.append(f"###🎯 {format_shakeout_row(row)}")
            payload.append(row["tv_symbol"])
    return payload


def format_shakeout_row(row):
    return (
        f"🟢 BUY Q {row['qty']} • SL {row['sl_pts']} • SL ₹ {row['sl_price']} • "
        f"₹ {row['price']} • DT {row['demand_tail_pct']:.0f}% • EXT50 {row['ext50_pct']:+.1f}%"
    )


def main() -> int:
    print("🎯 SHAKEOUT 2% scanner — Minervini TTC + demand tail (Prakhar's Chartink scan)")
    symbols = load_scan_universe()
    print(f"📚 Universe: {len(symbols)}")

    mcap_map = fetch_tv_mcap(symbols)
    print(f"💰 TV market caps: {len(mcap_map)} names")

    yf_tickers = [f"{s}.NS" for s in symbols]
    print("📥 Downloading 2y daily history...")
    frames = _download_yahoo_batched(yf_tickers, period="5y", batch_size=80)  # 5y so the ROC 10y-listing proxy (≥1250 sessions) can evaluate

    hits = []
    skipped = 0
    for s in symbols:
        try:
            df = frames.get(f"{s}.NS")
            if df is None:
                skipped += 1
                continue
            df = df.dropna(subset=["Close"])
            if len(df) < 60:
                skipped += 1
                continue
            weekly = df.resample("W-FRI").last().dropna(subset=["Close"])
            w52_high = float(weekly["High"].tail(52).max()) if len(weekly) >= 5 else float(df["High"].tail(250).max())
            mcap_cr = mcap_map.get(s) or NSE_UNIVERSE_CAPS.get(s, DEFAULT_MCAP_CR)
            res = evaluate_shakeout(df, w52_high, mcap_cr)
            if not res or not res["pass"]:
                continue
            sl_price = round(min(float(df["Low"].iloc[-3:].min()), res["price"]), 2)
            entry, stop, sl_pts, qty = round_qty_5k_rule(res["price"], sl_price, default_risk=RISK_APPETITE)
            hits.append({
                "clean_symbol": s,
                "tv_symbol": nse_to_tv_ticker(s),
                "price": res["price"],
                "sl_price": stop,
                "sl_pts": sl_pts,
                "qty": qty,
                "demand_tail_pct": res["demand_tail_pct"],
                "ext50_pct": res["ext50_pct"],
                "range3": res["range3"],
                "range5": res["range5"],
                "mcap_cr": res["mcap_cr"],
                "source": "shakeout",
            })
        except Exception as e:
            print(f"⚠️ skip {s}: {type(e).__name__}: {e}")
            continue

    hits.sort(key=lambda x: -x["demand_tail_pct"])
    print(f"✅ Shakeout hits: {len(hits)} (skipped short/no-history {skipped})")
    for h in hits[:15]:
        print(f"  🎯 {h['clean_symbol']:12s} ₹{h['price']:9.2f} DT {h['demand_tail_pct']:4.1f}% EXT50 {h['ext50_pct']:+5.1f}% 3D {h['range3']}x")

    # Merge with the fan picks swing_engine just wrote
    fan_rows = []
    try:
        with open("latest_results.json", encoding="utf-8") as f:
            prev = json.load(f)
        fan_rows = [x for x in (prev.get("symbols") or []) if x.get("onWatchlist")]
    except Exception as e:
        print(f"⚠️ Could not read fan results: {e}")

    # ── 🚀 HIGH ROC + 🚩 STRONG FLAGS (Prakhar's other scans, same frames) ──
    fno_set = load_fno_set()
    w52_map = {}
    for s in symbols:
        df = frames.get(f"{s}.NS")
        if df is None:
            continue
        weekly = df.dropna(subset=["Close"]).resample("W-FRI").last().dropna(subset=["Close"])
        if len(weekly) >= 5:
            w52_map[s] = float(weekly["High"].tail(52).max())
        elif len(df) >= 250:
            w52_map[s] = float(df["High"].tail(250).max())
    roc_hits = scan_symbols(symbols, frames, mcap_map, fno_set, evaluate_roc, w52_map, "🚀 HIGH ROC")
    flag_hits = scan_symbols(symbols, frames, mcap_map, fno_set, evaluate_flag, w52_map, "🚩 STRONG FLAGS")

    # Persist combined results (fan symbols unchanged + all Prakhar blocks)
    out_data = {}
    try:
        with open("latest_results.json", encoding="utf-8") as f:
            out_data = json.load(f)
    except Exception:
        out_data = {}
    out_data["lastUpdated"] = datetime.now().strftime("%d.%m.%y %I:%M %p IST")
    out_data["scanName"] = f"{out_data.get('scanName', '2Swing-Exp')} + {SCAN_NAME}"
    out_data["shakeoutCount"] = len(hits)
    out_data["shakeoutSymbols"] = [h["clean_symbol"] for h in hits]
    out_data["shakeout"] = hits
    out_data["rocCount"] = len(roc_hits)
    out_data["rocSymbols"] = [h["clean_symbol"] for h in roc_hits]
    out_data["roc"] = roc_hits
    out_data["flagCount"] = len(flag_hits)
    out_data["flagSymbols"] = [h["clean_symbol"] for h in flag_hits]
    out_data["flag"] = flag_hits
    with open("latest_results.json", "w", encoding="utf-8") as f:
        json.dump(out_data, f, indent=2, ensure_ascii=False)
    print("📁 latest_results.json updated (shakeout + roc + flag blocks)")
    print(f"🎯 Shakeout {len(hits)} | 🚀 ROC {len(roc_hits)} | 🚩 Flag {len(flag_hits)} — final TV push happens in push_exp_watchlist.py")
    return 0


if __name__ == "__main__":
    sys.exit(main())
