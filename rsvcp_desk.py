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
  SL = EMA LADDER (the main 2Swing rule — user's choice, 22 Aug 2026):
    close > EMA10          → SL = EMA20
    EMA20 < close <= EMA10 → SL = EMA50
    otherwise              → SL = EMA50 (or 5% below close)
  (SL_MODE=atr restores the earlier 2.5×ATR14 stop, which the 10y A/B
  backtest preferred — PF 1.49 vs 1.31 — but the user wants the ladder
  for consistency with 2Swing main.)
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
SL_MODE = os.environ.get("SL_MODE", "ema_ladder").strip().lower()  # ema_ladder | atr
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


def ema_ladder_sl(df: pd.DataFrame) -> dict:
    """Main 2Swing stop, vendor rule: close>EMA10 → EMA20, else EMA50.
    Returns {sl, ema10, ema20, ema50}. Pure — testable."""
    d = df.dropna(subset=["Close"])
    c = d["Close"]
    price = float(c.iloc[-1])
    e10 = float(c.ewm(span=10, adjust=False).mean().iloc[-1])
    e20 = float(c.ewm(span=20, adjust=False).mean().iloc[-1])
    e50 = float(c.ewm(span=50, adjust=False).mean().iloc[-1])
    sl = eng.get_ema_support_sl(price, e10, e20, e50)
    return {"sl": round(sl, 2), "ema10": round(e10, 2),
            "ema20": round(e20, 2), "ema50": round(e50, 2)}


# ── rows ─────────────────────────────────────────────────────────────────────
def build_rows(hits, risk=RISK):
    """5K narration with 2R/3R targets + EMA ladder label."""
    from persistence_badge import badge_str
    rows = []
    for h in hits:
        entry, stop, sl_pts, qty = eng.round_qty_5k_rule(h["price"], h["sl"])
        t1, t2 = eng.compute_targets(entry, sl_pts)
        stars = "⭐⭐⭐" if h["score"] >= 12 else "⭐⭐"
        _bd = badge_str(h.get("repeatInWindow", 0))
        _bd = f" • {_bd}" if _bd else ""
        e20 = h.get('ema20', 0)
        e50 = h.get('ema50', 0)
        sl_val = h.get('sl', stop)
        if e20 and abs(sl_val - e20) < max(1, abs(e20)*0.005):
            sl_tag = "EMA20"
        elif e50 and abs(sl_val - e50) < max(1, abs(e50)*0.005):
            sl_tag = "EMA50"
        else:
            sl_tag = "EMA ladder"
        caption = (f"{stars} RS-VCP 🟢 BUY Q {qty} • SL {sl_pts} • SL ₹ {stop} ({sl_tag}) • "
                   f"T1 ₹ {t1} (½) • T2 ₹ {t2} • ₹ {entry} • x{h['score']} • "
                   f"RS {h['rs']:+g}%{_bd} • {h['symbol']}")
        rows.append((h["symbol"], caption))
    return rows

    return rows


def build_payload(rows, as_of_label, sl_label="SL EMA ladder (EMA20/EMA50)"):
    now = ist_now()
    payload = [
        f"###Last updated: {now.strftime('%d.%m.%y %I:%M %p IST')}",
        f"###₹{RISK} risk per stock",
        "###2Swing-Exp · RS-VCP SWING (my design)",
        "###VCP 11+ · NIFTY>50D · RS>NIFTY 6m · fresh 20d high",
        f"###{sl_label} · T1 2R (½) · T2 3R · time stop 20d · {as_of_label}",
    ]
    for sym, caption in rows:
        payload.append(f"###{caption}")
        payload.append(f"NSE:{sym}")
    if not rows:
        payload.append("###0 signals — regime or score gate")
    return payload



# ── Sector-RS prefilter (user rule, 23 Aug 2026) ──────────────────────────────
# "First look for 4 strong sectors and slightly weaker sectors also; consider
#  only their stocks for filtering. Do not consider the weakest sectors." — user.
# Sector strength = median weighted member-RS vs NIFTY (1m 40% / 3m 20% /
# 6m 20% / 12m 20% — same weights as the 10y backtest). Stocks with several
# sector tags stay if ANY of their sectors survives; untagged stocks stay too.
# FILTER CRITERIA THEMSELVES UNCHANGED — this only narrows WHERE we look first.
SECTOR_PREFILTER = os.environ.get("SECTOR_PREFILTER", "on")               # on | off (off = pre-23-Aug behavior)
SECTOR_STRONG_COUNT = int(os.environ.get("SECTOR_STRONG_COUNT", "4"))     # 🔥 label: top-N sectors
SECTOR_KEEP_FRACTION = float(os.environ.get("SECTOR_KEEP_FRACTION", "0.75"))

_RS_HORIZONS = ((21, 0.4), (63, 0.2), (126, 0.2), (252, 0.2))

try:
    from stock_database import fetch_pools_union as _fetch_union
except Exception:
    _fetch_union = None


def rel_strength_multi(close, nifty_close):
    """Weighted relative return vs NIFTY across 1m/3m/6m/12m (pts). None if data short."""
    if close is None:
        return None
    c = close.dropna()
    n = (nifty_close.dropna() if nifty_close is not None else pd.Series(dtype=float))
    tot = 0.0
    for d, w in _RS_HORIZONS:
        if len(c) <= d or len(n) <= d:
            return None
        tot += w * ((float(c.iloc[-1]) / float(c.iloc[-d])) - (float(n.iloc[-1]) / float(n.iloc[-d])))
    return tot * 100.0


def sector_prefilter(frames_by_sym, nifty_close, union_sectors,
                     strong_n=SECTOR_STRONG_COUNT, keep=SECTOR_KEEP_FRACTION):
    """Rank sectors by median member weighted-RS; keep strong + slightly weaker,
    drop the weakest band. Returns (allowed_symbols, meta)."""
    rs = {}
    for s, f in frames_by_sym.items():
        try:
            v = rel_strength_multi(f["Close"], nifty_close) if f is not None else None
        except Exception:
            v = None
        if v is not None:
            rs[s] = v
    if not rs:
        return set(union_sectors), {"strong": [], "allowed": [], "skipped": [],
                                    "note": "no RS data — sector gate passed through"}
    by_sector = {}
    for s, v in rs.items():
        for sec in union_sectors.get(s, ()):
            by_sector.setdefault(sec, []).append(v)
    med = {sec: sorted(vs)[len(vs) // 2] for sec, vs in by_sector.items() if vs}
    ranked = sorted(med.items(), key=lambda kv: -kv[1])
    n = len(ranked)
    n_keep = min(max(strong_n, int(round(keep * n))) if n else 0, n)
    strong = [sec for sec, _ in ranked[:strong_n]]
    allowed_secs = {sec for sec, _ in ranked[:n_keep]}
    skipped = [sec for sec, _ in ranked[n_keep:]]
    allowed = {s for s in rs if not union_sectors.get(s)}
    allowed |= {s for s in rs if union_sectors.get(s, set()) & allowed_secs}
    meta = {"strong": strong, "allowed": sorted(allowed_secs), "skipped": skipped,
            "n_sectors": n, "keep_fraction": keep,
            "sector_median_rs_pts": {k: round(v, 3) for k, v in ranked}}
    return allowed, meta


def _load_preloaded_market_data() -> dict | None:
    """08 Sep 2026 merge: if the unified run pre-fetched shared market data
    (MARKET_DATA_FILE — ONE Yahoo download for all 3 desks), use it instead
    of re-downloading. Standalone runs (no MARKET_DATA_FILE) behave as before."""
    import gzip
    import pickle
    path = (os.environ.get("MARKET_DATA_FILE") or "").strip()
    if not path or not os.path.exists(path):
        return None
    with gzip.open(path, "rb") as f:
        return pickle.load(f)


def main() -> int:
    print("📈 2Swing-Exp · RS-VCP SWING (VCP 11+ · regime · RS · freshness)")
    _pre = _load_preloaded_market_data()
    if _pre:
        symbols, frames = _pre["symbols"], _pre["frames"]
        print(f"📦 shared market data: {len(symbols)} symbols, {len(frames)} frames (no re-download)")
    else:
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

    # ── Sector-RS prefilter: strong + slightly-weaker sectors only; criteria untouched
    sectors_meta = {}
    if SECTOR_PREFILTER == "on":
        union_sectors = {}
        if _fetch_union is None:
            print("⚠️ stock_database.fetch_pools_union unavailable — sector gate skipped")
        else:
            try:
                _u = _fetch_union()
                union_sectors = {s: set(v.get("sectors") or [])
                                 for s, v in (_u.get("symbol") or {}).items()}
            except Exception as exc:
                print(f"⚠️ pools_union sectors fetch failed ({exc}) — sector gate skipped")
        if union_sectors:
            frames_only = {k[:-3]: f for k, f in frames.items() if k != "^NSEI" and f is not None}
            allowed, sectors_meta = sector_prefilter(frames_only, nifty_close, union_sectors)
            before = len(symbols)
            symbols = [s for s in symbols if s in allowed]
            print(f"🏭 sector-RS: {len(symbols)}/{before} in play · "
                  f"STRONG {sectors_meta.get('strong')} · weakest cut {sectors_meta.get('skipped')}")

    # TV PDL/PDH meta (same as the original engine)
    if _pre:
        tv_meta = _pre["tv_meta"]
    else:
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
            res = eng.screen_mega_vcp(s, df, weekly, nifty_meta, mcap, tv_meta.get(s, {}))
            if not res or int(res.get("score") or 0) < MIN_SCORE:
                continue
            # my gates
            if not fresh_20d_high(df):
                continue
            rs = rel_return_6m(df["Close"], nifty_close)
            if rs is None or rs <= 0:
                continue
            a = atr14(df)
            price = float(df["Close"].iloc[-1])
            lad = {}
            if SL_MODE == "atr":
                if a <= 0:
                    continue
                sl = round(price - ATR_MULT * a, 2)
            else:  # ema_ladder (default, user's choice)
                lad = ema_ladder_sl(df)
                if lad["sl"] <= 0 or lad["sl"] >= price:
                    continue  # stop must sit below entry for a long
                sl = lad["sl"]
            hit = {
                "symbol": s,
                "score": int(res.get("score") or 0),
                "rs": rs,
                "price": round(price, 2),
                "sl": sl,
                "atr": round(a, 2),
            }
            hit.update(lad)
            hits.append(hit)
        except Exception:
            continue

    if not regime:
        hits = []  # regime off → no trades, honest empty list
    hits.sort(key=lambda h: (-h["score"], -h["rs"]))
    hits = hits[:TOP_N]
    print(f"🎯 signals: {len(hits)} (VCP≥{MIN_SCORE} ∩ regime ∩ RS ∩ fresh)")

    # ── 🔁 persistence badge (@rpmrpm4 step-2, 23 Aug 2026) — badge only ──
    _persistence_meta = {"window": 20, "minSessions": 4, "persistent": []}
    try:
        from persistence_badge import (update_history, repeat_counts,
                                       badge_str, is_persistent, annotate)
        _hist = update_history([h["symbol"] for h in hits],
                               ist_now().strftime("%Y-%m-%d"))
        _counts = repeat_counts(_hist)
        annotate(hits, _counts)
        _persistence_meta["persistent"] = [h["symbol"] for h in hits
                                           if is_persistent(h["repeatInWindow"])]
        print(f"🔁 persistence (last 20): {len(_persistence_meta['persistent'])}/{len(hits)} repeats ≥4 → {_persistence_meta['persistent'] or 'none yet (history accumulating)'}")
    except Exception as _e:
        print(f"⚠️ persistence badge skipped: {_e}")

    rows = build_rows(hits)
    sl_label = ("SL 2.5×ATR14" if SL_MODE == "atr"
                else "SL EMA ladder (EMA20/EMA50)")
    payload = build_payload(rows, "regime on" if regime else "regime off", sl_label)

    # ── push Account 1 only ──
    os.environ["TV_WATCHLIST_NAME"] = TV_WATCHLIST_NAME
    eng.TRADINGVIEW_WATCHLIST_NAME = TV_WATCHLIST_NAME
    accounts = [a for a in eng.get_tradingview_accounts()
                if a["label"] == "TradingView Account 1"]
    if os.environ.get("DESK_TV_PUSH", "on").strip().lower() in ("off", "0", "false", "no"):
        print("⏸ desk WL push skipped (DESK_TV_PUSH=off — two-watchlist policy 23 Aug 2026); merged publish handles '2Swing'")
    elif accounts:
        eng.update_tradingview_final(payload, accounts)
    else:
        print("⚠️ TV push skipped: no TradingView Account 1 session")

    out = {
        "generatedAt": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "generatedAtIST": ist_now().strftime("%d.%m.%y %I:%M %p IST"),
        "scanName": "2Swing-Exp · RS-VCP SWING",
        "universeSize": len(symbols),
        "sectorPrefilter": sectors_meta,
        "persistence": _persistence_meta,
        "regime": "on" if regime else "off",
        "minScore": MIN_SCORE,
        "slMode": SL_MODE,
        "signalCount": len(hits),
        "signals": hits,
    }
    with open(os.environ.get("EXP_RESULTS_FILE", "swing_exp_results.json"),
              "w", encoding="utf-8") as f:
        json.dump(out, f, indent=2, ensure_ascii=False)
    print("📁 swing_exp_results.json written")

    print("\n═══ 2Swing-Exp rows ═══")
    for h in hits:
        src = (f"EMA ladder (10/20/50: {h.get('ema10')}/{h.get('ema20')}/{h.get('ema50')})"
               if SL_MODE != "atr" else f"ATR {h['atr']:g}")
        print(f"  {h['symbol']:12s} x{h['score']} RS {h['rs']:+g}% ₹{h['price']:g} "
              f"SL ₹{h['sl']:g} · {src}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
