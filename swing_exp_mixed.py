#!/usr/bin/env python3
"""swing_exp_mixed.py — 2Swing-Exp = RS-VCP SWING (my design, 22 Aug 2026).

The experiment branch is mine; the user's doji-retest system stays locked on
exp2 untouched.

WHY THIS DESIGN (honest, data-driven):
  * The 10y backtest showed the original engine's VCP score 11+ is the
    real edge (PF 1.49, 48.9% win, +0.18R avg) — and that entry-timing
    gates (like the EMA10 retest) HURT it (PF 1.11).
  * The losing years across every tier were 2018/2019/2022/2024/2025 —
    bear and chop regimes. So: trade the proven signal, gate the REGIME.

THE SETUP (5 conditions):
  1. VCP score >= 11            (original engine, vendored, math untouched)
  2. REGIME   : NIFTY close > NIFTY SMA50        (skip bear/chop phases)
  3. RS       : stock 6m return > NIFTY 6m return (relative strength)
  4. FRESH    : a 20-session high printed in the last 5 sessions
                (leaders now, not stale leaders)
  5. Not a same-day gap risk: entry = next open (live) / close (display)

RISK (per trade, ₹5,000):
  SL = 2.5 x ATR(14)   (tighter than the 3-ATR used in the backtest — the
  VCP coil is low-volatility by construction)
  T1 = 2R → sell HALF · T2 = 3R → sell rest · time stop 20 sessions.

PUSH: TradingView '2Swing-Exp', Account 1 only, top 30 by (score, RS).
"""

import json
import math
import os
import sys
from datetime import datetime, timedelta, timezone

import numpy as np
import pandas as pd

import swing_engine_original as eng

TV_WATCHLIST_NAME = "2Swing-Exp"
RISK = int(os.environ.get("RISK_APPETITE", "5000"))
MIN_SCORE = int(os.environ.get("MIN_VCP_SCORE", "11"))
TOP_N = int(os.environ.get("EXP_TOP_N", "30"))
ATR_MULT = float(os.environ.get("ATR_MULT", "2.5"))


def ist_now() -> datetime:
    return datetime.now(timezone.utc) + timedelta(hours=5, minutes=30)


# ── pure helpers (testable) ──────────────────────────────────────────────────
def regime_ok(nifty_close: pd.Series) -> bool:
    """REGIME: last close above the 50-day SMA. Pure."""
    c = nifty_close.dropna()
    if len(c) < 50:
        return False
    return float(c.iloc[-1]) > float(c.rolling(50).mean().iloc[-1])


def rel_return_6m(stock_close: pd.Series, nifty_close: pd.Series):
    """Stock 6-month return minus NIFTY 6-month return (%, or None)."""
    if len(stock_close.dropna()) < 127 or len(nifty_close.dropna()) < 127:
        return None
    s = float(stock_close.iloc[-1]) / float(stock_close.iloc[-127]) - 1.0
    n = float(nifty_close.iloc[-1]) / float(nifty_close.iloc[-127]) - 1.0
    return round((s - n) * 100.0, 1)


def fresh_20d_high(df: pd.DataFrame, window: int = 20, within: int = 5) -> bool:
    """A 20-session high printed within the last `within` sessions. Pure."""
    d = df.dropna(subset=["High"])
    if len(d) < window + 1:
        return False
    h = d["High"]
    recent = h.iloc[-within:]
    prior = h.iloc[-(window + 1):-1]
    return float(recent.max()) >= float(prior.max())


def atr14(df: pd.DataFrame) -> float:
    d = df.dropna(subset=["High", "Low", "Close"])
    if len(d) < 15:
        return 0.0
    tr = pd.concat([d["High"] - d["Low"],
                    (d["High"] - d["Close"].shift(1)).abs(),
                    (d["Low"] - d["Close"].shift(1)).abs()], axis=1).max(axis=1)
    return float(tr.tail(14).mean())


# ── rows ─────────────────────────────────────────────────────────────────────
def build_rows(hits, risk=RISK):
    """5K narration with 2R/3R targets. Pure — testable."""
    rows = []
    for h in hits:
        entry, stop, sl_pts, qty = eng.round_qty_5k_rule(h["price"], h["sl"])
        t1, t2 = eng.compute_targets(entry, sl_pts)
        stars = "⭐⭐⭐" if h["score"] >= 12 else "⭐⭐"
        caption = (f"{stars} RS-VCP 🟢 BUY Q {qty} • SL {sl_pts} • SL ₹ {stop} • "
                   f"T1 ₹ {t1} (½) • T2 ₹ {t2} • ₹ {entry} • x{h['score']} • "
                   f"RS {h['rs']:+g}% • {h['symbol']}")
        rows.append((h["symbol"], caption))
    return rows


def build_payload(rows, as_of_label):
    now = ist_now()
    payload = [
        f"###Last updated: {now.strftime('%d.%m.%y %I:%M %p IST')}",
        f"###₹{RISK} risk per stock",
        "###2Swing-Exp · RS-VCP SWING (my design)",
        "###VCP 11+ · NIFTY>50D · RS>NIFTY 6m · fresh 20d high",
        f"###SL 2.5×ATR14 · T1 2R (½) · T2 3R · time stop 20d · {as_of_label}",
    ]
    for sym, caption in rows:
        payload.append(f"###{caption}")
        payload.append(f"NSE:{sym}")
    if not rows:
        payload.append("###0 signals — regime or score gate")
    return payload


def main() -> int:
    print("📈 2Swing-Exp · RS-VCP SWING (VCP 11+ · regime · RS · freshness)")
    symbols = eng.load_scan_universe()
    if not symbols:
        print("❌ No universe — aborting.")
        return 1
    print(f"📚 universe: {len(symbols)}")

    # 5y daily for the universe + NIFTY
    frames = eng._download_yahoo_batched(
        [f"{s}.NS" for s in symbols] + ["^NSEI"], period="5y", batch_size=80)
    print(f"📥 daily 5y: {len(frames)}")

    nifty = frames.get("^NSEI")
    nifty = nifty.dropna(subset=["Close"]) if nifty is not None else None
    nifty_close = nifty["Close"] if nifty is not None else pd.Series(dtype=float)
    regime = regime_ok(nifty_close)
    print(f"🌡️ regime: NIFTY {'> SMA50 ✅' if regime else '< SMA50 ⛔ (no trades today)'}")
    nifty_meta = {"nClose": 24000, "nSMA50": 23900, "nRet50": 1.02}
    if nifty is not None and len(nifty) >= 50:
        nifty_meta = {"nClose": float(nifty_close.iloc[-1]),
                      "nSMA50": float(nifty_close.rolling(50).mean().iloc[-1]),
                      "nRet50": float(nifty_close.iloc[-1] / nifty_close.iloc[-50])}
    if not regime:
        nifty_meta = nifty_meta  # keep for the record

    # TV PDL/PDH meta (same as the original engine)
    tv_meta = {}
    for i in range(0, len(symbols), 150):
        tv_meta.update(eng.fetch_tradingview_pdl_pdh(symbols[i:i + 150]))

    hits = []
    for s in symbols:
        try:
            df = frames.get(f"{s}.NS")
            if df is None:
                continue
            df = df.dropna(subset=["Close"])
            if len(df) < 252:
                continue
            weekly = df.resample("W-FRI").last().dropna(subset=["Close"])
            if len(weekly) < 50:
                continue
            mcap = eng.NSE_UNIVERSE_CAPS.get(s, 10000)
            res = eng.screen_mega_vcp(s, df, weekly, nifty_meta, tv_meta.get(s, {}), mcap)
            if not res or int(res.get("score") or 0) < MIN_SCORE:
                continue
            # my gates
            if not fresh_20d_high(df):
                continue
            rs = rel_return_6m(df["Close"], nifty_close)
            if rs is None or rs <= 0:
                continue
            a = atr14(df)
            if a <= 0:
                continue
            price = float(df["Close"].iloc[-1])
            hits.append({
                "symbol": s,
                "score": int(res.get("score") or 0),
                "rs": rs,
                "price": round(price, 2),
                "sl": round(price - ATR_MULT * a, 2),
                "atr": round(a, 2),
            })
        except Exception:
            continue

    if not regime:
        hits = []  # regime off → no trades, honest empty list
    hits.sort(key=lambda h: (-h["score"], -h["rs"]))
    hits = hits[:TOP_N]
    print(f"🎯 signals: {len(hits)} (VCP≥{MIN_SCORE} ∩ regime ∩ RS ∩ fresh)")

    rows = build_rows(hits)
    payload = build_payload(rows, "regime on" if regime else "regime off")

    # ── push Account 1 only ──
    os.environ["TV_WATCHLIST_NAME"] = TV_WATCHLIST_NAME
    eng.TRADINGVIEW_WATCHLIST_NAME = TV_WATCHLIST_NAME
    accounts = [a for a in eng.get_tradingview_accounts()
                if a["label"] == "TradingView Account 1"]
    if accounts:
        eng.update_tradingview_final(payload, accounts)
    else:
        print("⚠️ TV push skipped: no TradingView Account 1 session")

    out = {
        "generatedAt": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "generatedAtIST": ist_now().strftime("%d.%m.%y %I:%M %p IST"),
        "scanName": "2Swing-Exp · RS-VCP SWING",
        "universeSize": len(symbols),
        "regime": "on" if regime else "off",
        "minScore": MIN_SCORE,
        "atrMult": ATR_MULT,
        "signalCount": len(hits),
        "signals": hits,
    }
    with open(os.environ.get("EXP_RESULTS_FILE", "swing_exp_results.json"),
              "w", encoding="utf-8") as f:
        json.dump(out, f, indent=2, ensure_ascii=False)
    print("📁 swing_exp_results.json written")

    print("\n═══ 2Swing-Exp rows ═══")
    for h in hits:
        print(f"  {h['symbol']:12s} x{h['score']} RS {h['rs']:+g}% ₹{h['price']:g} "
              f"SL ₹{h['sl']:g} (ATR {h['atr']:g})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
