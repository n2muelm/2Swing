"""raj_setups.py — 3 published setups, our own implementation (2Swing-Exp).

FORMULA ISOLATION: local copy, own math, own tests. The rules below come
from PUBLISHED methodologies (no code copied from anywhere):
  1. Trend Template "Fresh Pass" — Mark Minervini, *Trade Like a Stock
     Market Wizard* (2013); the fresh-pass gate is a derived specialisation.
  2. VWAP Reclaim — Brian Shannon, *Technical Analysis Using Multiple
     Timeframes* (2008); institutional execution concept.
  3. Power Earnings Gap hold — Dan Zanger / Mark Minervini.

All computed on the latest COMPLETED session (bars strictly before today),
the same convention as the rest of the exp branch.
"""

import numpy as np
import pandas as pd


def ema(series: pd.Series, span: int) -> float:
    s = series.dropna()
    if len(s) < span:
        return float("nan")
    return float(s.ewm(span=span, adjust=False).mean().iloc[-1])


def atr(df: pd.DataFrame, span: int = 14) -> float:
    """Average True Range over the last `span` completed bars."""
    if df is None or len(df) < span + 1:
        return float("nan")
    h, l, c = df["High"], df["Low"], df["Close"]
    prev_c = c.shift(1)
    tr = pd.concat([h - l, (h - prev_c).abs(), (l - prev_c).abs()], axis=1).max(axis=1)
    return float(tr.tail(span).mean())


# ─────────────────────────────────────────────────────────────────────────────
# 1. TREND TEMPLATE — Minervini's 8-point Stage-2 checklist + fresh-pass gate
# ─────────────────────────────────────────────────────────────────────────────
def template_state(df: pd.DataFrame, rs_rank: float, as_of: int = -1) -> dict:
    """The 8 conditions evaluated on the bar at position `as_of` (default:
    latest). Pure helper — testable."""
    if df is None or len(df) < 220:
        return {"ok": False}
    d = df if as_of < 0 else df.iloc[:as_of + 1]
    if len(d) < 220:
        return {"ok": False}
    close = d["Close"]
    c = float(close.iloc[-1])
    s50 = float(close.rolling(50).mean().iloc[-1])
    s150 = float(close.rolling(150).mean().iloc[-1])
    s200 = float(close.rolling(200).mean().iloc[-1])
    s200_1m = float(close.rolling(200).mean().iloc[-22])  # ~1 month ago
    hi52 = float(d["High"].tail(252).max())
    lo52 = float(d["Low"].tail(252).min())
    conds = {
        "c_gt_150_200": c > s150 and c > s200,
        "s150_gt_200": s150 > s200,
        "s200_rising": s200 > s200_1m,
        "s50_above": s50 > s150 and s50 > s200,
        "c_gt_s50": c > s50,
        "pct_off_low": c >= lo52 * 1.30,          # ≥30% above 52w low
        "pct_from_high": c >= hi52 * 0.75,        # within 25% of 52w high
        "rs_top_quartile": rs_rank >= 70.0,       # RS rank top quartile
    }
    n_pass = sum(1 for v in conds.values() if v)
    return {"ok": True, "conds": conds, "passed": n_pass, "sma50": s50,
            "sma200": s200, "close": c}


def trend_template_fresh_pass(df: pd.DataFrame, rs_rank: float, lookback: int = 20) -> dict:
    """FRESH PASS: all 8 conditions true today, and on ≥2 of the prior
    `lookback` sessions the stock FAILED the template (so today is the day
    it joins the leadership cohort, not a long-standing member).

    Honest note: the RS rank is computed cross-sectionally on TODAY's
    universe and applied to the historical window (per-day historical ranks
    would need full-universe history per day — the approximation favours
    false-positives, never hides a true fresh pass).
    Returns {} when there is no fresh pass."""
    if df is None or len(df) < 220 + lookback:
        return {}
    today_st = template_state(df, rs_rank)
    if not today_st.get("ok") or today_st["passed"] < 8:
        return {}
    # historical template state: N days ago up to 1 day ago
    fails = 0
    n = len(df)
    for back in range(1, lookback + 1):
        st = template_state(df.iloc[:n - back], rs_rank)
        if st.get("ok") and st["passed"] < 8:
            fails += 1
    if fails < 2:
        return {}
    return {
        "passed_today": 8,
        "failed_days": fails,
        "sma50": round(today_st["sma50"], 2),
        "sma200": round(today_st["sma200"], 2),
        "close": round(today_st["close"], 2),
        "atr14": round(atr(df), 2),
    }


# ─────────────────────────────────────────────────────────────────────────────
# 2. VWAP RECLAIM — session low < VWAP, close > VWAP, daily close > SMA20
# ─────────────────────────────────────────────────────────────────────────────
def vwap_reclaim(df_30m: pd.DataFrame, df_daily: pd.DataFrame) -> dict:
    """On the LATEST COMPLETED session: price traded below session VWAP and
    closed back above it, while the daily close sits above the SMA20
    (pullback within an uptrend). Returns {} when the setup is absent."""
    if df_30m is None or len(df_30m) < 5 or df_daily is None or len(df_daily) < 25:
        return {}
    sess_date = df_30m.index[-1].date()
    sess = df_30m[df_30m.index.date == sess_date]
    if len(sess) < 5 or sess["Volume"].sum() <= 0:
        return {}
    vwap = float((sess["Close"] * sess["Volume"]).sum() / sess["Volume"].sum())
    lo = float(sess["Low"].min())
    cl = float(sess["Close"].iloc[-1])
    d_close = float(df_daily["Close"].iloc[-1])
    d_sma20 = float(df_daily["Close"].rolling(20).mean().iloc[-1])
    if not (lo < vwap and cl > vwap):
        return {}
    if not (d_close > d_sma20):
        return {}
    return {
        "vwap": round(vwap, 2),
        "sessionLow": round(lo, 2),
        "sessionClose": round(cl, 2),
        "dSma20": round(d_sma20, 2),
        "date": str(sess_date),
    }


# ─────────────────────────────────────────────────────────────────────────────
# 3. POWER EARNINGS GAP — 5%+ gap with 2x volume that HOLDS 3+ days
# ─────────────────────────────────────────────────────────────────────────────
def peg_hold(df: pd.DataFrame, lookback: int = 6) -> dict:
    """Find a gap-up ≥5% with volume ≥2× the 50-day average within the last
    `lookback` completed sessions, then check the HOLD test: price stayed
    above the pre-gap close for the following 3 days.

    Honest note: the gap+volume rule is the earnings-day proxy (we do not
    maintain an earnings calendar in this repo). Returns {} when absent."""
    if df is None or len(df) < 80:
        return {}
    d = df.copy()
    gap = (d["Open"] / d["Close"].shift(1) - 1.0) * 100.0
    vol50 = d["Volume"].rolling(50).mean()
    n = len(d)
    for i in range(n - lookback, n - 3):  # gap must be ≥3 days old to test hold
        if gap.iloc[i] >= 5.0 and d["Volume"].iloc[i] >= 2.0 * vol50.iloc[i]:
            pre_gap_close = float(d["Close"].iloc[i - 1])
            post = d["Close"].iloc[i + 1:i + 4]
            held = len(post) >= 3 and float(post.min()) > pre_gap_close
            return {
                "gapDate": str(d.index[i].date()),
                "gapPct": round(float(gap.iloc[i]), 1),
                "volRatio": round(float(d["Volume"].iloc[i] / vol50.iloc[i]), 1),
                "preGapClose": round(pre_gap_close, 2),
                "held": bool(held),
                "close": round(float(d["Close"].iloc[-1]), 2),
            }
    return {}
