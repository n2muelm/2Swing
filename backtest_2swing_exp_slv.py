#!/usr/bin/env python3
"""backtest_2swing_exp_slv.py — 10y A/B: RS-VCP SWING, ATR SL vs EMA-ladder SL.

SAME signal in both tiers (the live RS-VCP SWING filter stack):
  VCP proxy score >= 11  AND  NIFTY close > NIFTY SMA50 (regime)
  AND  stock 6m return > NIFTY 6m return (RS)  AND  fresh 20d high (<=5 bars)
ONLY the stop differs:
  B1 = live setup  : SL = 2.5 x ATR14
  B2 = ladder variant : SL = EMA20 if close>EMA10, else EMA50 (main 2Swing rule)

RULES (identical engine for both tiers)
  * Signal on bar t (data through close of t); entry at OPEN of t+1.
  * R = entry - SL; T2 = entry + 3R. Exit = first of {low<=SL -> -1R
    (worst-first same-day), high>=T2 -> +3R, 20-session time stop ->
    (close-entry)/R}.  One position per symbol at a time.
  * Risk 5,000 per trade (R x 5000 = rupee P&L; live qty floor-to-10 ignored).

CAVEATS (same as backtest_2swing_exp.py)
  * Universe = today's liquid list (survivorship bias).
  * VCP score is the vectorized proxy (cross-validated in the old run).
  * Live RS-VCP sells HALF at T1=2R; this sim holds full size to 3R cap.
  * No commission/slippage.

Output: results/backtest_slv_10y.json + backtest_slv_b1.csv + backtest_slv_b2.csv
"""

import json
import os
import sys
from datetime import datetime, timedelta, timezone

import numpy as np
import pandas as pd

import swing_engine_original as eng  # universe + batched yahoo download only

OUT_JSON = os.environ.get("BACKTEST_JSON", "results/backtest_slv_10y.json")
OUT_CSV1 = os.environ.get("BACKTEST_CSV1", "results/backtest_slv_b1.csv")
OUT_CSV2 = os.environ.get("BACKTEST_CSV2", "results/backtest_slv_b2.csv")
YEARS = int(os.environ.get("BACKTEST_YEARS", "10"))
RISK = 5000.0


def ist_now():
    return datetime.now(timezone.utc) + timedelta(hours=5, minutes=30)


# ── data ─────────────────────────────────────────────────────────────────────
def load_universe():
    symbols = eng.load_scan_universe()
    print(f"📚 universe: {len(symbols)} symbols (today's liquid list)")
    return symbols


def download_panel(symbols):
    cache = f"/tmp/bt_panel_{YEARS}y.npz"
    if os.path.exists(cache):
        z = np.load(cache, allow_pickle=True)
        print(f"📚 panel loaded from cache ({len(z['symbols'])} symbols)")
        return (pd.DatetimeIndex(z["idx"]), z["C"], z["O"], z["H"], z["L"], z["V"])
    tickers = [f"{s}.NS" for s in symbols]
    frames = eng._download_yahoo_batched(tickers, period=f"{YEARS}y", batch_size=40)
    idx = None
    for df in frames.values():
        if df is not None and len(df) > 0:
            idx = df.index if idx is None else idx.union(df.index)
    idx = idx.sort_values()
    print(f"📅 panel: {len(idx)} trading days")
    n = len(symbols)
    C = np.full((len(idx), n), np.nan)
    O = np.full((len(idx), n), np.nan)
    H = np.full((len(idx), n), np.nan)
    L = np.full((len(idx), n), np.nan)
    V = np.full((len(idx), n), np.nan)
    for j, s in enumerate(symbols):
        df = frames.get(f"{s}.NS")
        if df is None or len(df) == 0:
            continue
        if isinstance(df.columns, pd.MultiIndex):
            df.columns = df.columns.get_level_values(0)
        df = df.reindex(idx)
        C[:, j] = df["Close"].values
        O[:, j] = df["Open"].values
        H[:, j] = df["High"].values
        L[:, j] = df["Low"].values
        V[:, j] = df["Volume"].values
    try:
        np.savez_compressed(cache, idx=idx.values, symbols=np.array(symbols),
                            C=C, O=O, H=H, L=L, V=V)
        print("💾 panel cached to /tmp")
    except Exception as exc:
        print(f"⚠️ cache write failed (ignored): {exc}")
    return idx, C, O, H, L, V


def matrix_ema(M, span):
    return pd.DataFrame(M).ewm(span=span, adjust=False).mean().values


def matrix_roll(M, win, fn="mean"):
    df = pd.DataFrame(M)
    if fn == "mean":
        return df.rolling(win, min_periods=win).mean().values
    if fn == "max":
        return df.rolling(win, min_periods=win).max().values
    if fn == "min":
        return df.rolling(win, min_periods=win).min().values
    raise ValueError(fn)


def matrix_ret(M, d):
    out = np.full_like(M, np.nan)
    out[d:] = M[d:] / M[:-d] - 1.0
    return out


# ── VCP proxy score (identical to backtest_2swing_exp.py) ───────────────────
def vcp_score_matrix(C, H, L, V, nifty_c):
    s50 = matrix_roll(C, 50)
    s150 = matrix_roll(C, 150)
    s200 = matrix_roll(C, 200)
    hi52 = matrix_roll(H, 252, "max")
    lo52 = matrix_roll(L, 252, "min")
    v5 = matrix_roll(V, 5)
    v20 = matrix_roll(V, 20)
    rng20 = matrix_roll(H, 20, "max") - matrix_roll(L, 20, "min")
    nr = nifty_c[:, None]
    rs = (0.4 * (matrix_ret(C, 21) - matrix_ret(nr, 21))
          + 0.2 * (matrix_ret(C, 63) - matrix_ret(nr, 63))
          + 0.2 * (matrix_ret(C, 126) - matrix_ret(nr, 126))
          + 0.2 * (matrix_ret(C, 252) - matrix_ret(nr, 252)))

    conds = {
        "c_gt_s50": C > s50,
        "c_gt_s150": C > s150,
        "c_gt_s200": C > s200,
        "s50_gt_s150": s50 > s150,
        "s50_gt_s200": s50 > s200,
        "s150_gt_s200": s150 > s200,
        "s200_rising": s200 > pd.DataFrame(s200).shift(22).values,
        "near_hi": C >= hi52 * 0.75,
        "off_low": C >= lo52 * 1.30,
        "dry": (v5 < v20) & (V < pd.DataFrame(V).shift(5).values),
        "contraction": (np.roll(rng20, 40, axis=0) > np.roll(rng20, 20, axis=0))
        & (np.roll(rng20, 20, axis=0) > rng20),
    }
    rs_rank = np.full_like(rs, np.nan)
    for t in range(C.shape[0]):
        row = rs[t]
        vals = row[~np.isnan(row)]
        if len(vals) < 20:
            continue
        order = np.argsort(vals)
        ranks = np.empty(len(vals))
        ranks[order] = np.linspace(0, 100, len(vals))
        full = np.full(C.shape[1], np.nan)
        full[~np.isnan(row)] = ranks
        rs_rank[t] = full
    conds["rs70"] = rs_rank >= 70.0

    score = np.zeros_like(C, dtype=np.int8)
    valid = ~np.isnan(C)
    for cnd in conds.values():
        score += np.where(valid & (cnd == True), 1, 0)  # noqa: E712
    score = np.where(valid, score, -1)
    return score


# ── RS-VCP filter stack (mirrors swing_exp_mixed.py) ─────────────────────────
def rsvcp_signal(C, H, L, V, nf):
    score = vcp_score_matrix(C, H, L, V, nf)
    # regime: NIFTY close > NIFTY SMA50
    regime = nf[:, None] > matrix_roll(nf.reshape(-1, 1), 50).repeat(C.shape[1], axis=1)
    # RS: stock 6m (126-bar) return > NIFTY 6m return
    rs6m = matrix_ret(C, 126) - matrix_ret(nf[:, None], 126) > 0
    # fresh 20d high: max(last 5 bars incl today) >= max(prior 20 bars)
    recent = matrix_roll(H, 5, "max")
    prior = pd.DataFrame(matrix_roll(H, 20, "max")).shift(1).values
    fresh = recent >= prior
    sig = (score >= 11) & regime & rs6m & fresh
    return sig, score


# ── stops ────────────────────────────────────────────────────────────────────
def atr_matrix(H, L, C, span=14):
    dfH, dfL, dfC = pd.DataFrame(H), pd.DataFrame(L), pd.DataFrame(C)
    tr = np.maximum(dfH - dfL,
                    np.maximum((dfH - dfC.shift(1)).abs(),
                               (dfL - dfC.shift(1)).abs()))
    return tr.rolling(span, min_periods=span).mean().values


def ladder_matrix(C, e10, e20, e50):
    """main 2Swing get_ema_support_sl, vectorized:
    close>EMA10 -> EMA20 ; close>EMA20 -> EMA50 ; else EMA50 ; fallback 0.95*close."""
    sl = np.where(C > e10, e20, e50)
    sl = np.where(~np.isnan(sl) & (sl <= 0), np.nan, sl)
    fallback = C * 0.95
    sl = np.where(np.isnan(sl), fallback, sl)
    return sl


# ── simulation (identical engine to backtest_2swing_exp.py) ─────────────────
def simulate(idx, O, C, H, L, signals, sl_vals, tier_label):
    T, N = signals.shape
    busy_until = np.full(N, -1, dtype=np.int64)
    trades = []
    for t in range(300, T - 1):
        for j in np.flatnonzero(signals[t]):
            if busy_until[j] >= t:
                continue
            if np.isnan(O[t + 1, j]):
                continue
            entry = O[t + 1, j]
            sl = sl_vals[t, j]
            if np.isnan(sl) or entry <= sl:
                continue
            R = entry - sl
            t2 = entry + 3.0 * R
            outcome = None
            exit_day = None
            for k in range(t + 2, min(t + 22, T)):
                if np.isnan(L[k, j]) or np.isnan(H[k, j]):
                    continue
                if L[k, j] <= sl:
                    outcome = -1.0
                    exit_day = k
                    break
                if H[k, j] >= t2:
                    outcome = 3.0
                    exit_day = k
                    break
            if outcome is None:
                k = min(t + 21, T - 1)
                if not np.isnan(C[k, j]) and C[k, j] != 0:
                    outcome = (C[k, j] - entry) / R
                    exit_day = k
                else:
                    continue
            busy_until[j] = exit_day
            trades.append({
                "symbol": None,
                "entry_idx": t + 1,
                "entry": round(float(entry), 2),
                "sl": round(float(sl), 2),
                "outcomeR": round(float(outcome), 3),
                "tier": tier_label,
            })
    return trades


def summarize(trades, idx, label):
    if not trades:
        return {"tier": label, "trades": 0, "yearly": {}}
    Rs = np.array([x["outcomeR"] for x in trades])
    wins = Rs[Rs > 0]
    losses = Rs[Rs <= 0]
    equity = np.cumsum(Rs)
    dd = equity - np.maximum.accumulate(equity)
    by_year = {}
    for x in trades:
        y = str(idx[x["entry_idx"]].year)
        by_year.setdefault(y, []).append(x["outcomeR"])
    yearly = {y: {"trades": len(v),
                  "winRate": round(float((np.array(v) > 0).mean() * 100), 1),
                  "sumR": round(float(np.sum(v)), 1),
                  "sumRs": round(float(np.sum(v)) * RISK, 0)}
              for y, v in sorted(by_year.items())}
    return {
        "tier": label,
        "trades": int(len(trades)),
        "winRatePct": round(float((Rs > 0).mean() * 100), 1),
        "avgR": round(float(Rs.mean()), 2),
        "sumR": round(float(Rs.sum()), 1),
        "profitFactor": round(float(wins.sum() / max(1e-9, -losses.sum())), 2),
        "maxDrawdownR": round(float(dd.min()), 1),
        "bestR": round(float(Rs.max()), 1),
        "worstR": round(float(Rs.min()), 1),
        "totalPL_5kRisk": round(float(Rs.sum() * RISK), 0),
        "avgPL_5kRisk_perTrade": round(float(Rs.mean() * RISK), 0),
        "maxDrawdown_5kRisk": round(float(dd.min() * RISK), 0),
        "yearly": yearly,
    }


def write_csv(trades, symbols, idx, path, cap=5000):
    rows = []
    for x in trades[:cap]:
        j = 0  # symbol lookup needs j; store instead
        rows.append({"date": str(idx[x["entry_idx"]].date()),
                     "entry": x["entry"], "sl": x["sl"], "outcomeR": x["outcomeR"]})
    pd.DataFrame(rows).to_csv(path, index=False)
    print(f"📁 {path} ({min(len(trades), cap)} rows)")


def main():
    print(f"🔬 RS-VCP SL A/B backtest — {YEARS} years · ₹5K risk · daily candles")
    symbols = load_universe()
    idx, C, O, H, L, V = download_panel(symbols)
    T, N = C.shape

    nf_df = None
    for attempt in range(4):
        import time
        import yfinance as yf
        try:
            nf_df = yf.download("^NSEI", period=f"{YEARS}y", interval="1d",
                                auto_adjust=False, progress=False)
        except Exception as exc:
            print(f"⚠️ NIFTY fetch error: {exc}")
        if nf_df is not None and len(nf_df) >= 200:
            if isinstance(nf_df.columns, pd.MultiIndex):
                nf_df.columns = nf_df.columns.get_level_values(0)
            break
        print(f"⚠️ NIFTY download empty (attempt {attempt + 1}/4), retrying…")
        time.sleep(5)
    if nf_df is None or len(nf_df) < 200:
        print("❌ NIFTY data unavailable — aborting (regime + RS filters need it)")
        return 1
    nf = nf_df.reindex(idx)["Close"].values

    print("🧮 signals (VCP>=11 + regime + RS + fresh-high)…")
    sig, score = rsvcp_signal(C, H, L, V, nf)
    print(f"   signal cells: {int(np.nansum(sig))}")

    atr14 = atr_matrix(H, L, C)
    sl_b1 = C - 2.5 * atr14                       # live RS-VCP
    e10 = matrix_ema(C, 10)
    e20 = matrix_ema(C, 20)
    e50 = matrix_ema(C, 50)
    sl_b2 = ladder_matrix(C, e10, e20, e50)       # main 2Swing ladder

    print("🔍 simulating B1 (2.5×ATR14 SL)…")
    tradesB1 = simulate(idx, O, C, H, L, sig, sl_b1, "B1_atr25")
    print("🔍 simulating B2 (EMA ladder SL)…")
    tradesB2 = simulate(idx, O, C, H, L, sig, sl_b2, "B2_ema_ladder")

    s1 = summarize(tradesB1, idx, "B1_RSVCP_ATR2.5")
    s2 = summarize(tradesB2, idx, "B2_RSVCP_EMA_ladder")
    for s in (s1, s2):
        print(f"\n═══ {s['tier']} ═══")
        print(json.dumps({k: v for k, v in s.items() if k != "yearly"}, indent=1))
        print(" yearly:", json.dumps(s["yearly"]))

    payload = {
        "generatedAtIST": ist_now().strftime("%d.%m.%y %I:%M %p IST"),
        "years": YEARS,
        "universeSize": len(symbols),
        "days": int(T),
        "riskPerTrade": RISK,
        "signalFilter": "VCP>=11 + NIFTY>SMA50 + RS(6m)>0 + fresh 20d high",
        "tiers": {"B1_RSVCP_ATR2.5": s1, "B2_RSVCP_EMA_ladder": s2},
        "reference": {
            "old_B_vcp11_only_3xATR": {
                "trades": 4997, "winRatePct": 48.9, "avgR": 0.18,
                "profitFactor": 1.49, "maxDrawdownR": -100.8,
                "note": "from backtest_2swing_exp_10y.json (VCP>=11 only, 3xATR SL)"},
        },
        "caveats": [
            "Survivorship bias: universe = today's liquid list.",
            "VCP score = vectorized proxy of the locked engine's checks.",
            "Historical market caps = current caps (proxy).",
            "Entry = next open after signal; SL worst-first; 20-session time stop at close.",
            "Live RS-VCP sells HALF at T1=2R; this sim holds full size to a 3R cap.",
            "No commission/slippage; positions not size-limited.",
            "Rupee figures = R x 5,000; live qty is floored to multiples of 10.",
        ],
        "tradesB1": tradesB1[:800],
        "tradesB2": tradesB2[:800],
    }
    os.makedirs(os.path.dirname(OUT_JSON), exist_ok=True)
    with open(OUT_JSON, "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=1, ensure_ascii=False)
    write_csv(tradesB1, symbols, idx, OUT_CSV1)
    write_csv(tradesB2, symbols, idx, OUT_CSV2)
    print(f"\n📁 {OUT_JSON} written")
    return 0


if __name__ == "__main__":
    sys.exit(main())
