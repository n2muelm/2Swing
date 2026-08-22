#!/usr/bin/env python3
"""backtest_2swing_exp.py — 10-year swing backtest of the 2Swing-Exp system.

WHAT IS BACKTESTED
  Tier C (2Swing-Exp): VCP proxy score >= 11  AND  EMA10-retest fires.
  Tier A (timing alone): EMA10-retest on every symbol (no VCP gate).
  Tier B (VCP alone): VCP proxy score >= 11, entry next open, SL = 3*ATR14.

RULES (honest, documented)
  * Signal computed on bar t (all data through the close of t).
  * Entry at the OPEN of t+1 (no lookahead).
  * Tier C/A SL = retest-candle low; Tier B SL = 3*ATR14. R = entry - SL.
  * T2 target = entry + 3R. Exit = first of {low<=SL -> -1R (worst-first
    same-day), high>=T2 -> +3R, 20-session time stop -> (close-entry)/R}.
  * One position per symbol at a time (no pyramiding).

PROXIES & CAVEATS (the locked engine is scalar — 2,500 days x 1,168 symbols
  would take days, so the VCP score is a VECTORIZED approximation of the
  same documented checks; it is cross-validated against the real engine on
  the latest day and the mismatch rate is reported):
    1 close>SMA50  2 close>SMA150  3 close>SMA200
    4 SMA50>SMA150 5 SMA50>SMA200  6 SMA150>SMA200
    7 SMA200 rising (22d)          8 within 25% of 52w high
    9 >=30% above 52w low         10 RS rank >= 70 (1m/3m/6m/12m weighted)
   11 volume dry-up (V5<V20 & V5<V5[5])
   12 VCP contraction: rng(t-60..t-40) > rng(t-40..t-20) > rng(t-20..t)
  Universe = today's liquid list (SURVIVORSHIP BIAS — delisted names absent).
  Market caps = current (historical caps not available).

Output: results/backtest_2swing_exp_10y.json + .csv + printed summary.
"""

import json
import os
import sys
from datetime import datetime, timedelta, timezone

import numpy as np
import pandas as pd

import swing_engine_original as eng  # scalar engine, used for cross-validation only

OUT_JSON = os.environ.get("BACKTEST_JSON", "results/backtest_2swing_exp_10y.json")
OUT_CSV = os.environ.get("BACKTEST_CSV", "results/backtest_2swing_exp_10y.csv")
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
    """10y daily OHLCV matrices aligned on a common business-day index."""
    tickers = [f"{s}.NS" for s in symbols]
    frames = eng._download_yahoo_batched(tickers, period=f"{YEARS}y", batch_size=40)
    # common index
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
    return idx, C, O, H, L, V


def matrix_ema(M):
    """EMA matrix via pandas (ewm) along axis 0."""
    out = np.full_like(M, np.nan)
    df = pd.DataFrame(M)
    ema = df.ewm(span=10, adjust=False).mean().values
    return ema


def matrix_roll(M, win, fn="mean"):
    df = pd.DataFrame(M)
    if fn == "mean":
        return df.rolling(win, min_periods=win).mean().values
    if fn == "max":
        return df.rolling(win, min_periods=win).max().values
    if fn == "min":
        return df.rolling(win, min_periods=win).min().values
    raise ValueError(fn)


# ── VCP proxy score ──────────────────────────────────────────────────────────
def vcp_score_matrix(C, H, L, V, nifty_c):
    """Returns score matrix (0..12) + the 12 condition matrices for stats."""
    T, N = C.shape
    e10 = matrix_ema(C)
    s50 = matrix_roll(C, 50)
    s150 = matrix_roll(C, 150)
    s200 = matrix_roll(C, 200)
    s200_lag = matrix_roll(C, 200)  # same; rising via shift below
    hi52 = matrix_roll(H, 252, "max")
    lo52 = matrix_roll(L, 252, "min")
    v5 = matrix_roll(V, 5)
    v20 = matrix_roll(V, 20)
    rng20 = matrix_roll(H, 20, "max") - matrix_roll(L, 20, "min")
    # RS vs NIFTY: relative returns
    def ret(M, d):
        out = np.full_like(M, np.nan)
        out[d:] = M[d:] / M[:-d] - 1.0
        return out
    nr = nifty_c[:, None]
    rs = (0.4 * (ret(C, 21) - ret(nr, 21))
          + 0.2 * (ret(C, 63) - ret(nr, 63))
          + 0.2 * (ret(C, 126) - ret(nr, 126))
          + 0.2 * (ret(C, 252) - ret(nr, 252)))

    score = np.zeros((T, N), dtype=np.int8)
    conds = {}
    conds["c_gt_s50"] = C > s50
    conds["c_gt_s150"] = C > s150
    conds["c_gt_s200"] = C > s200
    conds["s50_gt_s150"] = s50 > s150
    conds["s50_gt_s200"] = s50 > s200
    conds["s150_gt_s200"] = s150 > s200
    conds["s200_rising"] = s200 > pd.DataFrame(s200).shift(22).values
    conds["near_hi"] = C >= hi52 * 0.75
    conds["off_low"] = C >= lo52 * 1.30
    conds["dry"] = (v5 < v20) & (V < pd.DataFrame(V).shift(5).values)
    conds["contraction"] = (np.roll(rng20, 40, axis=0) > np.roll(rng20, 20, axis=0)) & \
                           (np.roll(rng20, 20, axis=0) > rng20)
    # RS rank per day (cross-sectional percentile)
    rs_rank = np.full_like(rs, np.nan)
    for t in range(T):
        row = rs[t]
        vals = row[~np.isnan(row)]
        if len(vals) < 20:
            continue
        order = np.argsort(vals)
        ranks = np.empty(len(vals))
        ranks[order] = np.linspace(0, 100, len(vals))
        # map back
        full = np.full(N, np.nan)
        full[~np.isnan(row)] = ranks
        rs_rank[t] = full
    conds["rs70"] = rs_rank >= 70.0

    valid = ~np.isnan(C)
    for cnd in conds.values():
        score += np.where(valid & (cnd == True), 1, 0)  # noqa: E712
    score = np.where(valid, score, -1)
    return score, conds, rs_rank, e10


# ── EMA10 retest ─────────────────────────────────────────────────────────────
def retest_matrix(C, H, L, e10):
    """True where the EMA10-retest fires on bar t (calibrated on MUNJALAU).
    Uses shift (NaN at the top) — never wrap-around."""
    prev = np.stack([pd.DataFrame(C).shift(k).values for k in range(1, 7)], axis=0)
    runup = np.nanmax(prev, axis=0)
    touch = (L >= e10 * 0.98) & (L <= e10 * 1.01)
    hold = C > e10
    ok = runup >= e10 * 1.03
    e20 = pd.DataFrame(C).ewm(span=20, adjust=False).mean().values
    not_extended = (C <= e10 * 1.05) & (C <= e20 * 1.05)
    return ok, touch & hold & ok & not_extended


# ── trade simulation ─────────────────────────────────────────────────────────
def simulate(idx, O, C, H, L, signals, sl_vals, tier_label, doji_flag=None):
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
                continue  # unmanageable risk / gap below stop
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
                "entry_idx": t + 1,
                "entry": round(float(entry), 2),
                "sl": round(float(sl), 2),
                "outcomeR": round(float(outcome), 3),
                "doji": bool(doji_flag[t, j]) if doji_flag is not None else None,
                "tier": tier_label,
            })
    return trades


def summarize(trades, idx, label):
    if not trades:
        return {"tier": label, "trades": 0}
    Rs = np.array([x["outcomeR"] for x in trades])
    wins = Rs[Rs > 0]
    losses = Rs[Rs <= 0]
    equity = np.cumsum(Rs)
    dd = equity - np.maximum.accumulate(equity)
    by_year = {}
    for x in trades:
        y = str(idx[x["entry_idx"]].year)
        d = by_year.setdefault(y, [])
        d.append(x["outcomeR"])
    yearly = {y: {"trades": len(v), "winRate": round(float((np.array(v) > 0).mean() * 100), 1),
                  "sumR": round(float(np.sum(v)), 1)} for y, v in sorted(by_year.items())}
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
        "pL_5kRisk": round(float(Rs.sum() * RISK), 0),
        "yearly": yearly,
    }


# ── cross-validation vs the locked scalar engine ─────────────────────────────
def validate_against_engine(symbols, frames_map, idx, score, T):
    """Compare proxy score>=11 membership with the real engine on the latest
    day (last 60 symbols with enough history, for speed)."""
    sample = [s for s in symbols if frames_map.get(f"{s}.NS") is not None][-60:]
    engine_ok = {}
    nifty_meta = {"nClose": 24000, "nSMA50": 23900, "nRet50": 1.02}
    for s in sample:
        try:
            df = frames_map[f"{s}.NS"]
            df = df.dropna(subset=["Close"])
            if len(df) < 252:
                continue
            weekly = df.resample("W-FRI").last().dropna(subset=["Close"])
            if len(weekly) < 50:
                continue
            res = eng.screen_mega_vcp(s, df, weekly, nifty_meta,
                                      eng.NSE_UNIVERSE_CAPS.get(s, 10000), {})
            if res:
                engine_ok[s] = int(res.get("score") or 0) >= 11
        except Exception:
            continue
    j_map = {s: j for j, s in enumerate(symbols)}
    agree = total = 0
    for s, ok in engine_ok.items():
        j = j_map.get(s)
        if j is None:
            continue
        proxy_ok = bool(score[T - 1, j] >= 11)
        total += 1
        agree += int(proxy_ok == ok)
    return {"checked": total, "agree": agree,
            "agreePct": round(agree / total * 100, 1) if total else None}


def main():
    print(f"🔬 2Swing-Exp backtest — {YEARS} years, swing (1R stop / 3R target / 20d)")
    symbols = load_universe()
    idx, C, O, H, L, V = download_panel(symbols)
    T, N = C.shape

    nifty = eng._download_yahoo_batched(["^NSEI"], period=f"{YEARS}y", batch_size=1)
    nf = nifty.get("^NSEI")
    nf = nf.reindex(idx)["Close"].values if nf is not None else np.full(T, np.nan)

    score, conds, rs_rank, e10 = vcp_score_matrix(C, H, L, V, nf)

    runup_ok, retest = retest_matrix(C, H, L, e10)

    doji = None
    # doji flag matrix (body <= 20% of range)
    rng = H - L
    with np.errstate(divide="ignore", invalid="ignore"):
        doji = (np.abs(C - O) <= 0.30 * rng) & (rng > 0)  # user spec: body≤30%, wicks≥70%

    a_sig = retest & (score >= 0)
    c_sig = retest & (score >= 11)
    b_sig = score >= 11

    atr14 = None
    dfH = pd.DataFrame(H); dfL = pd.DataFrame(L); dfC = pd.DataFrame(C)
    tr = np.maximum(dfH - dfL,
                    np.maximum((dfH - dfC.shift(1)).abs(), (dfL - dfC.shift(1)).abs()))
    atr14 = tr.rolling(14, min_periods=14).mean().values

    frames_map = {}
    # rebuild frame map lazily only for validation
    print("🔍 simulating tier A (retest, all symbols)…")
    tradesA = simulate(idx, O, C, H, L, a_sig, L, "A_retest_only", doji)
    print("🔍 simulating tier C (retest + VCP>=11 = 2Swing-Exp)…")
    tradesC = simulate(idx, O, C, H, L, c_sig, L, "C_2swing_exp", doji)
    print("🔍 simulating tier B (VCP>=11 alone)…")
    tradesB = simulate(idx, O, C, H, L, b_sig, C - 3 * atr14, "B_vcp11_only", None)

    for label, trs in (("A_retest_only", tradesA), ("C_2swing_exp", tradesC), ("B_vcp11_only", tradesB)):
        s = summarize(trs, idx, label)
        print(f"\n═══ {label} ═══")
        print(json.dumps({k: v for k, v in s.items() if k != "yearly"}, indent=1))
        print(" yearly:", json.dumps(s["yearly"]))

    # validation vs locked engine
    print("\n🔒 cross-validating proxy vs locked engine on the latest day…")
    raw_frames = eng._download_yahoo_batched(
        [f"{s}.NS" for s in symbols[-60:]], period="2y", batch_size=40)
    val = validate_against_engine(symbols[-60:], raw_frames, idx, score, T)
    print(" validation:", json.dumps(val))

    payload = {
        "generatedAtIST": ist_now().strftime("%d.%m.%y %I:%M %p IST"),
        "years": YEARS,
        "universeSize": len(symbols),
        "days": int(T),
        "riskPerTrade": RISK,
        "tiers": {
            "C_2swing_exp": summarize(tradesC, idx, "C_2swing_exp"),
            "A_retest_only": summarize(tradesA, idx, "A_retest_only"),
            "B_vcp11_only": summarize(tradesB, idx, "B_vcp11_only"),
        },
        "validation": val,
        "caveats": [
            "Survivorship bias: universe = today's liquid list (delisted names absent).",
            "VCP score is a vectorized proxy of the locked engine's checks; cross-validated on the latest day.",
            "Historical market caps = current caps (proxy).",
            "Entry = next open after signal; SL worst-first; 20-session time stop at close.",
            "No commission/slippage; concurrent positions not position-limited.",
        ],
        "tradesC": tradesC[:800],
    }
    os.makedirs(os.path.dirname(OUT_JSON), exist_ok=True)
    with open(OUT_JSON, "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=1, ensure_ascii=False)
    if tradesC:
        rows = []
        for x in tradesC:
            rows.append({"date": str(idx[x["entry_idx"]].date()), "entry": x["entry"],
                         "sl": x["sl"], "outcomeR": x["outcomeR"], "doji": x["doji"]})
        pd.DataFrame(rows).to_csv(OUT_CSV, index=False)
    print(f"\n📁 {OUT_JSON} + {OUT_CSV} written")
    return 0


if __name__ == "__main__":
    sys.exit(main())
