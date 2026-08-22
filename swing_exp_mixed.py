#!/usr/bin/env python3
"""swing_exp_mixed.py — 2Swing-Exp = DOJI-RETEST × VCP 11+ ONLY.

User (22 Aug 2026): "Push the result symbols to 2Swing-exp. forget all old
system in experiments including raj. dont touch 2Swing."

So the 2Swing-Exp watchlist now carries ONLY the user's favourite setup:

  * PIVOT     — a swing high forms (last 30 sessions)
  * BREAKOUT  — a bar closes ABOVE the pivot high on volume ≥1.5× avg50
  * RUN-UP    — price climbs ≥3% above the level
  * PULLBACK  — price comes back down to the level
  * DOJI      — a doji prints ON the level: low within ±3%, close holds it
  * DRY-UP    — the doji's volume ≤60% of avg50 (VCP signature)
  * VCP score ≥ 11 — from the ORIGINAL 2Swing engine (vendored, untouched)

Everything else from the experiment era is parked and never called:
  * Gann 1D scanner   — retired ("Gann experiment wasn't good")
  * Raj setups        — FRESH/VWAP/PEG no longer part of the flow
  * Chartink mirror   — paused via repo variable (1Pre-Exp)
The 2Swing repo itself (main branch engine + '2Swing' watchlist) is NOT
touched. Push: TradingView '2Swing-Exp', Account 1 only, 5K narration.
"""

import json
import os
import sys
from datetime import datetime, timedelta, timezone

import swing_engine_original as eng

TV_WATCHLIST_NAME = "2Swing-Exp"
RISK = int(os.environ.get("RISK_APPETITE", "5000"))
MIN_VCP_SCORE = int(os.environ.get("DOJI_MIN_SCORE", "11"))


def ist_now() -> datetime:
    return datetime.now(timezone.utc) + timedelta(hours=5, minutes=30)


# ── the user's pattern ───────────────────────────────────────────────────────
def _pivot_highs(h, lr: int = 1) -> set:
    """Swing-high indices: high[i] >= all highs in the ±lr window. Pure."""
    out = set()
    vals = h.values
    n = len(vals)
    for i in range(lr, n - lr):
        if vals[i] == vals[i - lr:i + lr + 1].max():
            out.add(i)
    return out


def doji_retest(df, lookback=4, pivot_window=30, band=0.03,
                dry_vol_ratio=0.60, run_pct=0.03, break_vol_ratio=1.5):
    """DOJI RETEST OF A BREAKOUT LEVEL — the real structure, nothing else.

      1. A swing-high pivot P forms in the last `pivot_window` sessions.
      2. BREAKOUT: after P, a bar closes ABOVE the level (P's high) on
         volume >= break_vol_ratio x 50-day average.
      3. RUN-UP: price climbs >= run_pct above the level after the breakout.
      4. PULLBACK: from the run-up peak, price comes back so the doji prints
         ON the level — low within ±band AND close >= level.
      5. Volume dries up on the doji (<= dry_vol_ratio x 50-day average).
    Returns {} when absent, else the setup details."""
    if df is None or len(df) < 60:
        return {}
    d = df.dropna(subset=["Open", "High", "Low", "Close"])
    if len(d) < 60:
        return {}
    o, h, l, c, v = d["Open"], d["High"], d["Low"], d["Close"], d["Volume"]
    n = len(d)
    vol50 = float(v.tail(50).mean()) if len(v) >= 50 else float("nan")
    for i in range(n - 1, n - lookback - 1, -1):  # most recent doji first
        rng = float(h.iloc[i] - l.iloc[i])
        if rng <= 0:
            continue
        body = abs(float(c.iloc[i] - o.iloc[i]))
        if body > 0.20 * rng:
            continue  # not a doji
        # 5. volume dry-up at the doji
        if vol50 > 0 and float(v.iloc[i]) > dry_vol_ratio * vol50:
            continue
        # 1. swing-high pivot in the window BEFORE the doji
        win_start = max(0, i - pivot_window)
        pivots = _pivot_highs(h.iloc[win_start:i - 1].reset_index(drop=True))
        if not pivots:
            continue
        pivots = {win_start + p for p in pivots}
        doji_low = float(l.iloc[i])
        doji_close = float(c.iloc[i])
        matched = None
        for p in sorted(pivots, reverse=True):  # most recent pivot first
            level = float(h.iloc[p])
            after_c = c.iloc[p + 1:i]
            after_v = v.iloc[p + 1:i]
            if len(after_c) < 3:
                continue
            # 2. real breakout: a close above the level with big volume
            brk = [(k, float(after_c.iloc[k]), float(after_v.iloc[k]))
                   for k in range(len(after_c))
                   if float(after_c.iloc[k]) > level]
            if not brk:
                continue
            if vol50 > 0 and not any(bv >= break_vol_ratio * vol50 for _, _, bv in brk):
                continue  # no volume-confirmed breakout
            # 3. run-up: peak close at least run_pct above the level
            if float(after_c.max()) < level * (1 + run_pct):
                continue
            # 4. pullback: the doji is back ON the level and holds it
            if level * (1 - band) <= doji_low <= level * (1 + band) \
                    and doji_close >= level:
                matched = level
                break
        if matched is None:
            continue
        return {
            "dojiDate": str(d.index[i].date()),
            "refLevel": round(matched, 2),
            "dojiLow": round(doji_low, 2),
            "dojiClose": round(doji_close, 2),
            "volRatio": round(float(v.iloc[i]) / vol50, 2) if vol50 > 0 else None,
        }
    return {}


def main() -> int:
    print("🔥 2Swing-Exp · DOJI-RETEST × VCP 11+ (the user's setup, nothing else)")
    symbols = eng.load_scan_universe()
    if not symbols:
        print("❌ No universe — aborting.")
        return 1
    print(f"📚 universe: {len(symbols)}")

    tv_meta = {}
    for i in range(0, len(symbols), 150):
        tv_meta.update(eng.fetch_tradingview_pdl_pdh(symbols[i:i + 150]))

    yf_tickers = [f"{s}.NS" for s in symbols] + ["^NSEI"]
    frames = eng._download_yahoo_batched(yf_tickers, period="5y", batch_size=80)
    print(f"📥 daily 5y: {len(frames)}/{len(yf_tickers)}")

    nifty_meta = {"nClose": 24500, "nSMA50": 24000, "nRet50": 1.02}
    try:
        n_df = frames["^NSEI"].dropna(subset=["Close"])
        if len(n_df) >= 50:
            n_close = float(n_df["Close"].iloc[-1])
            n_sma50 = float(n_df["Close"].rolling(50).mean().iloc[-1])
            nifty_meta = {"nClose": n_close, "nSMA50": n_sma50,
                          "nRet50": n_close / float(n_df["Close"].iloc[-50])}
            print(f"📈 NIFTY: {n_close:.1f} vs SMA50 {n_sma50:.1f}")
    except Exception:
        pass

    # pass 1: original engine's VCP score per symbol (math untouched)
    vcp_scores = {}
    for s in symbols:
        try:
            df = frames.get(f"{s}.NS")
            if df is None:
                continue
            df = df.dropna(subset=["Close"])
            if len(df) < 252:
                continue
            weekly_df = df.resample("W-FRI").last().dropna(subset=["Close"])
            if len(weekly_df) < 50:
                continue
            meta = tv_meta.get(s, {})
            mcap = eng.NSE_UNIVERSE_CAPS.get(s, 10000)
            result = eng.screen_mega_vcp(s, df, weekly_df, nifty_meta, mcap, meta)
            if result:
                vcp_scores[s] = int(result.get("score") or 0)
        except Exception:
            continue
    print(f"🔍 VCP scored: {len(vcp_scores)}")

    # pass 2: the doji-retest structure
    hits = []
    for s, score in vcp_scores.items():
        if score < MIN_VCP_SCORE:
            continue
        ret = doji_retest(frames.get(f"{s}.NS"))
        if ret:
            hits.append({"symbol": s, "score": score, "retest": ret})
    hits.sort(key=lambda h: (-h["score"], h["symbol"]))
    print(f"🔥 DOJI-RETEST × VCP ≥{MIN_VCP_SCORE}: {len(hits)}")

    # ── rows: 5K narration, SL = doji low (the defended level) ──
    now = ist_now()
    payload = [
        f"###Last updated: {now.strftime('%d.%m.%y %I:%M %p IST')}",
        f"###₹{RISK} risk per stock",
        "###2Swing-Exp · 🔥 DOJI-RETEST × VCP 11+",
        "###Breakout → pullback → doji on level → dry volume",
    ]
    for h in hits:
        s = h["symbol"]
        ret = h["retest"]
        entry, stop, sl_pts, qty = eng.round_qty_5k_rule(ret["dojiClose"], ret["dojiLow"])
        t1, t2 = eng.compute_targets(entry, sl_pts)
        caption = (f"⭐⭐⭐ 🔥 DOJI-RETEST x{h['score']} 🟢 BUY Q {qty} • "
                   f"SL {sl_pts} • SL ₹ {stop} • T1 ₹ {t1} • T2 ₹ {t2} • "
                   f"₹ {entry} • level ₹{ret['refLevel']:g} • {s}")
        payload.append(f"###{caption}")
        payload.append(eng.nse_to_tv_ticker(s))

    if not hits:
        payload.append("###0 doji-retest setups today")

    # ── TV push: Account 1 ONLY ──
    os.environ["TV_WATCHLIST_NAME"] = TV_WATCHLIST_NAME
    eng.TRADINGVIEW_WATCHLIST_NAME = TV_WATCHLIST_NAME
    accounts = [a for a in eng.get_tradingview_accounts()
                if a["label"] == "TradingView Account 1"]
    if accounts:
        eng.update_tradingview_final(payload, accounts)
    else:
        print("⚠️ TV push skipped: no TradingView Account 1 session")

    result_payload = {
        "generatedAt": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "generatedAtIST": ist_now().strftime("%d.%m.%y %I:%M %p IST"),
        "scanName": "2Swing-Exp · DOJI-RETEST × VCP 11+",
        "universeSize": len(symbols),
        "vcpScored": len(vcp_scores),
        "minScore": MIN_VCP_SCORE,
        "hitCount": len(hits),
        "hits": hits,
    }
    out_file = os.environ.get("EXP_RESULTS_FILE", "swing_exp_results.json")
    with open(out_file, "w", encoding="utf-8") as f:
        json.dump(result_payload, f, indent=2, ensure_ascii=False)
    print(f"📁 {out_file} written")

    print("\n═══ 2Swing-Exp rows ═══")
    for h in hits:
        r = h["retest"]
        print(f"  {h['symbol']:12s} x{h['score']} level ₹{r['refLevel']:g} "
              f"doji ₹{r['dojiClose']:g} ({r['dojiDate']})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
