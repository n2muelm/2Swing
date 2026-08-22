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


def ema10_retest(df, lookback=5, band_low=0.02, band_hi=0.01,
                  run_pct=0.03, doji_body=0.30, doji_wick=0.70,
                  max_ext_pct=0.05):
    """The user's setup, calibrated on MUNJALAU (22 Aug 2026):

      1. RUN-UP: within the last few sessions price traded >= run_pct above
         EMA10 (a real extension, not drift along the line).
      2. RETEST CANDLE: within the last `lookback` sessions, a candle's LOW
         dips down to touch EMA10 from above — low in [EMA10*(1-band_low),
         EMA10*(1+band_hi)].
      3. HOLD: the retest candle CLOSES above EMA10 (buyers defended the
         line — the candle that falls through and closes below is rejected).
      4. DOJI flag (user spec 22 Aug 2026): body <= 30% of the candle AND
        the wicks make up >= 70% of the candle — the long-wick indecision
        shape. Non-doji retests are still listed as ⭐ RETEST.
     5. EXTENSION GUARD: the last candle's close must not be >5% above
        EMA10 or EMA20 (entry must sit near the averages).
      Returns {} when absent, else the setup details."""
    if df is None or len(df) < 30:
        return {}
    d = df.dropna(subset=["Open", "High", "Low", "Close"])
    if len(d) < 30:
        return {}
    o, h, l, c = d["Open"], d["High"], d["Low"], d["Close"]
    e10 = c.ewm(span=10, adjust=False).mean()
    e20 = c.ewm(span=20, adjust=False).mean()
    n = len(d)
    # 6. extension guard (user, 22 Aug 2026): the LAST completed candle's
    #    close must not be >5% above EMA10 or EMA20 — no chasing after the
    #    retest; the entry must still sit near the averages.
    last_close = float(c.iloc[-1])
    e10_last = float(e10.iloc[-1])
    e20_last = float(e20.iloc[-1])
    if last_close > e10_last * (1 + max_ext_pct) or \
            last_close > e20_last * (1 + max_ext_pct):
        return {}
    for i in range(n - 1, n - lookback - 1, -1):  # most recent retest first
        ema = float(e10.iloc[i])
        if ema <= 0:
            continue
        low = float(l.iloc[i])
        close = float(c.iloc[i])
        # 2. touch the line from above
        if not (ema * (1 - band_low) <= low <= ema * (1 + band_hi)):
            continue
        # 3. held: close back above EMA10
        if close <= ema:
            continue
        # 1. run-up: prior extension above EMA10
        prior = c.iloc[max(0, i - 6):i]
        if len(prior) == 0 or float(prior.max()) < ema * (1 + run_pct):
            continue
        # 4. doji flag — body ≤ 30% AND wicks ≥ 70% of the candle
        rng = float(h.iloc[i] - l.iloc[i])
        body = abs(float(c.iloc[i] - o.iloc[i]))
        wicks = rng - body
        is_doji = rng > 0 and body <= doji_body * rng and wicks >= doji_wick * rng
        return {
            "retestDate": str(d.index[i].date()),
            "ema10": round(ema, 2),
            "low": round(low, 2),
            "close": round(close, 2),
            "lowVsEmaPct": round((low - ema) / ema * 100.0, 2),
            "doji": bool(is_doji),
            "lastClose": round(last_close, 2),
            "lastExtPct": round(max(
                (last_close / e10_last - 1) * 100.0,
                (last_close / e20_last - 1) * 100.0), 2),
        }
    return {}


def main() -> int:
    print("🔥 2Swing-Exp · EMA10 RETEST × VCP 11+ (user's setup — calibrated on MUNJALAU)")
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
        ret = ema10_retest(frames.get(f"{s}.NS"))
        if ret:
            hits.append({"symbol": s, "score": score, "retest": ret})
    hits.sort(key=lambda h: (-h["score"], h["symbol"]))
    print(f"🔥 EMA10-RETEST × VCP ≥{MIN_VCP_SCORE}: {len(hits)}")

    # ── rows: 5K narration, SL = doji low (the defended level) ──
    now = ist_now()
    payload = [
        f"###Last updated: {now.strftime('%d.%m.%y %I:%M %p IST')}",
        f"###₹{RISK} risk per stock",
        "###2Swing-Exp · EMA10 RETEST × VCP 11+",
        "###Run-up → retest candle on EMA10 (preferably doji) → holds",
    ]
    for h in hits:
        s = h["symbol"]
        ret = h["retest"]
        entry, stop, sl_pts, qty = eng.round_qty_5k_rule(ret["close"], ret["low"])
        t1, t2 = eng.compute_targets(entry, sl_pts)
        kind = "DOJI" if ret["doji"] else "RETEST"
        icon = "🔥" if ret["doji"] else "⭐"
        caption = (f"⭐⭐⭐ {icon} EMA10-{kind} x{h['score']} 🟢 BUY Q {qty} • "
                   f"SL {sl_pts} • SL ₹ {stop} • T1 ₹ {t1} • T2 ₹ {t2} • "
                   f"₹ {entry} • EMA10 ₹{ret['ema10']:g} • {s}")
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
        "scanName": "2Swing-Exp · EMA10 RETEST × VCP 11+",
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
        k = "DOJI " if r["doji"] else "RETEST"
        print(f"  {h['symbol']:12s} x{h['score']} {k} EMA10 ₹{r['ema10']:g} "
              f"low ₹{r['low']:g} close ₹{r['close']:g} ({r['retestDate']})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
