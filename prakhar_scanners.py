#!/usr/bin/env python3
"""
prakhar_scanners.py — two more @StocksbyPrakhar scans, vendored into the
2Swing-Exp branch only (main untouched).

1) 🚀 HIGH ROC (Chartink: /screener/high-roc-stocks-4):
   - Count(500, Close > Close[1]*1.04) >= 50        (≥50 big >4% up days in 2y)
   - Count(500, up days) >= 220                     (baseline participation)
   - listed >= 10 years (approximated: full 5y history available)
   - Market Cap >= 300 Cr
   - EMA20(Close) * SMA20(Volume) >= 3 Cr           (turnover)
   - Close > EMA50
   - cash-only: NOT in the F&O segment (Stocks F&O list)

2) 🚩 THE STRONG FLAGS (Chartink: /screener/the-strong-flags) — buy the
   pullback to EMA after a strong rally, before the flag resolves:
   - Count(12, up days) >= 5
   - Count(14, Volume > SMA20(vol)[15d ago]) >= 5   (volume during rally)
   - EMA10/EMA20 >= 1.01
   - no day in last 5 closed up > 3.5%              (no blow-off)
   - EMA8/EMA56 [5d ago] > 1.01                     (trend intact 5d ago)
   - EMA20/EMA50 [15d ago] <= 1.01                  (trend early 15d ago)
   - SMA20(Volume) >= 50,000
   - 3-day range <= 1.05  ·  4-day range <= 1.07    (tight flag)
   - Mcap 300–40,000 Cr
   - Close > Weekly Max(52,High) * 0.80             (within 20% of 52w high)
   - EMA20 * SMA20(Volume) >= 3 Cr
   - 15-day streak: High < 250d-max-high [15d ago]  (no new highs during flag)
   - 5-day streak: 5d-max-high > 30d-max-high [25d ago] (pushing out of base)
   - 3-day range <= 1.10
   - Close[5d ago] > Close[15d ago] * 1.3           (the prior rally leg)

Both write their hits into latest_results.json ("roc" / "flag" blocks).
The TV push + Telegram digest happen once in push_exp_watchlist.py.
"""

import json
import math
import sys

import pandas as pd

try:
    from stock_database import get_fno_symbols
except Exception:
    get_fno_symbols = None

DEFAULT_MCAP_CR = 10000.0

# ─────────────────────────────────────────────────────────────────────────────
# HELPERS
# ─────────────────────────────────────────────────────────────────────────────
def _ema(series, span):
    return series.ewm(span=span, adjust=False).mean()


def _count(cond_series) -> int:
    return int(bool(pd.notna(cond_series).all()) and int(cond_series.sum()))


# ─────────────────────────────────────────────────────────────────────────────
# 🚀 HIGH ROC ENGINE
# ─────────────────────────────────────────────────────────────────────────────
def evaluate_roc(df, mcap_cr, fno_set, symbol="") -> dict:
    """Returns {'pass': bool, ...} or {} on short history."""
    if df is None or len(df) < 501:
        return {}
    close = df["Close"]
    high = df["High"]
    low = df["Low"]
    vol = df["Volume"]

    c = float(close.iloc[-1])
    e50 = float(_ema(close, 50).iloc[-1])
    e20 = float(_ema(close, 20).iloc[-1])
    v20 = float(vol.rolling(20).mean().iloc[-1])

    big_days = (close.iloc[-500:].values > close.shift(1).iloc[-500:].values * 1.04).sum()
    up_days = (close.iloc[-500:].values > close.shift(1).iloc[-500:].values).sum()

    checks = {
        "c_big_days_ge_50": big_days >= 50,
        "c_up_days_ge_220": up_days >= 220,
        "c_listed_10y_approx": len(close) >= 1200,  # full 5y Yahoo window (10y-listing proxy)
        "c_mcap_ge_300": mcap_cr >= 300.0,
        "c_turnover_3cr": (e20 * v20) >= 30_000_000.0,
        "c_above_ema50": c > e50,
        "c_cash_only": (symbol not in fno_set) if fno_set else True,
    }
    return {
        "pass": bool(all(checks.values())),
        "checks": checks,
        "big_days": int(big_days),
        "price": round(c, 2),
        "ext50_pct": round((c / e50 - 1.0) * 100.0, 1) if e50 > 0 else 0.0,
        "mcap_cr": round(mcap_cr, 1),
    }


# ─────────────────────────────────────────────────────────────────────────────
# 🚩 STRONG FLAGS ENGINE
# ─────────────────────────────────────────────────────────────────────────────
def evaluate_flag(df, mcap_cr, w52_high) -> dict:
    """Returns {'pass': bool, ...} or {} on short history."""
    if df is None or len(df) < 280:
        return {}
    close = df["Close"]
    high = df["High"]
    low = df["Low"]
    vol = df["Volume"]

    c = float(close.iloc[-1])
    e10 = float(_ema(close, 10).iloc[-1])
    e20 = float(_ema(close, 20).iloc[-1])
    v20 = float(vol.rolling(20).mean().iloc[-1])

    up12 = int((close.iloc[-12:].values > close.shift(1).iloc[-12:].values).sum())
    # volume vs SMA20 as of 15 sessions ago, over the 14 sessions ending 5 ago
    sma20_15ago = float(vol.rolling(20).mean().iloc[-15])
    vol_ok = int((vol.iloc[-19:-5].values > sma20_15ago).sum()) if sma20_15ago > 0 else 0
    blow_off = int((close.iloc[-5:].values >= close.shift(1).iloc[-5:].values * 1.035).sum())
    e8_5ago = float(_ema(close, 8).iloc[-5])
    e56_5ago = float(_ema(close, 56).iloc[-5])
    e20_15ago = float(_ema(close, 20).iloc[-15])
    e50_15ago = float(_ema(close, 50).iloc[-15])

    r3 = float(high.iloc[-3:].max()) / max(1e-9, float(low.iloc[-3:].min()))
    r4 = float(high.iloc[-4:].max()) / max(1e-9, float(low.iloc[-4:].min()))

    max250_15ago = float(high.iloc[-265:-15].max()) if len(high) >= 265 else float(high.iloc[:-15].max())
    no_new_high = int((high.iloc[-15:].values < max250_15ago).sum())
    max30_25ago = float(high.iloc[-55:-25].max()) if len(high) >= 55 else float(high.iloc[:-25].max())
    push_out = int(
        all(float(high.iloc[i - 4:i + 1].max()) > max30_25ago for i in range(len(high) - 5, len(high)))
    )

    rally = float(close.iloc[-5]) > float(close.iloc[-15]) * 1.3

    checks = {
        "c_up12_ge_5": up12 >= 5,
        "c_vol_rally_ge_5": vol_ok >= 5,
        "c_ema10_gt_20_1pct": (e10 / e20) >= 1.01 if e20 > 0 else False,
        "c_no_blowoff_5d": blow_off == 0,
        "c_trend_5ago": (e8_5ago / e56_5ago) > 1.01 if e56_5ago > 0 else False,
        "c_early_15ago": (e20_15ago / e50_15ago) <= 1.01 if e50_15ago > 0 else False,
        "c_vol20_ge_50k": v20 >= 50_000.0,
        "c_range3_le_1_05": r3 <= 1.05,
        "c_range4_le_1_07": r4 <= 1.07,
        "c_mcap_gt_300": mcap_cr > 300.0,
        "c_near_52w_80pct": c >= (w52_high * 0.80) if w52_high > 0 else False,
        "c_mcap_lte_40000": mcap_cr <= 40000.0,
        "c_turnover_3cr": (e20 * v20) >= 30_000_000.0,
        "c_no_new_highs_15": no_new_high == 15,
        "c_push_out_5": bool(push_out),
        "c_range3_le_1_10": r3 <= 1.10,
        "c_rally_leg": bool(rally),
    }
    return {
        "pass": bool(all(checks.values())),
        "checks": checks,
        "price": round(c, 2),
        "ext20_pct": round((c / e20 - 1.0) * 100.0, 1) if e20 > 0 else 0.0,
        "range3": round(r3, 3),
        "mcap_cr": round(mcap_cr, 1),
    }


# ─────────────────────────────────────────────────────────────────────────────
# SCAN RUNNER (shared by both) — data comes from the exp run's shared frames
# ─────────────────────────────────────────────────────────────────────────────
def scan_symbols(symbols, frames, mcap_map, fno_set, evaluator, w52_map, label):
    hits = []
    for s in symbols:
        try:
            df = frames.get(f"{s}.NS")
            if df is None:
                continue
            df = df.dropna(subset=["Close"])
            mcap_cr = mcap_map.get(s) or DEFAULT_MCAP_CR
            if evaluator is evaluate_flag:
                res = evaluator(df, mcap_cr, w52_map.get(s, 0.0))
            else:
                res = evaluator(df, mcap_cr, fno_set, s)
            if not res or not res.get("pass"):
                continue
            sl_price = round(min(float(df["Low"].iloc[-3:].min()), res["price"]), 2)
            hits.append({
                "clean_symbol": s,
                "price": res["price"],
                "sl_price": sl_price,
                "mcap_cr": res["mcap_cr"],
                **{k: v for k, v in res.items() if k not in ("price", "mcap_cr", "pass", "checks")},
            })
        except Exception:
            continue
    hits.sort(key=lambda x: -(x.get("ext50_pct") or x.get("ext20_pct") or 0.0))
    print(f"{label}: {len(hits)} hits")
    for h in hits[:12]:
        ext = h.get("ext50_pct") if h.get("ext50_pct") is not None else h.get("ext20_pct")
        print(f"  {label[-3:]} {h['clean_symbol']:12s} ₹{h['price']:9.2f} EXT {ext:+5.1f}% SL ₹{h['sl_price']}")
    return hits


def load_fno_set():
    """F&O symbol set: stock_database loader first, then the repo's local
    dhan_nse_fno_lot_size.csv / fno_lot_sizes.json (the loader's spaced
    filename no longer matches the repo file). Empty set → cash-only clause
    is skipped (documented approximation)."""
    out = set()
    try:
        if get_fno_symbols:
            out = {str(s).strip().upper() for s in get_fno_symbols(include_indices=False)}
    except Exception:
        pass
    if not out:
        import csv as _csv
        import json as _json
        import os as _os
        try:
            csv_path = _os.path.join("data", "dhan_nse_fno_lot_size.csv")
            if not _os.path.exists(csv_path):
                csv_path = _os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "data", "dhan_nse_fno_lot_size.csv")
            if _os.path.exists(csv_path):
                with open(csv_path, encoding="utf-8-sig", errors="ignore") as f:
                    for row in _csv.DictReader(f):
                        sym = (row.get("Symbol") or row.get("SYMBOL") or "").strip().upper()
                        if sym and sym not in ("NIFTY", "BANKNIFTY", "FINNIFTY", "MIDCPNIFTY", "NIFTYNXT50"):
                            out.add(sym)
        except Exception:
            pass
        if not out:
            try:
                jpath = _os.path.join("data", "fno_lot_sizes.json")
                if not _os.path.exists(jpath):
                    jpath = _os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "data", "fno_lot_sizes.json")
                if _os.path.exists(jpath):
                    data = _json.load(open(jpath, encoding="utf-8"))
                    for k in (data if isinstance(data, dict) else []):
                        s2 = str(k).strip().upper()
                        if s2 not in ("NIFTY", "BANKNIFTY", "FINNIFTY", "MIDCPNIFTY", "NIFTYNXT50"):
                            out.add(s2)
            except Exception:
                pass
    print(f"[roc] F&O exclusion set: {len(out)} symbols")
    return out
