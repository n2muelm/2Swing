#!/usr/bin/env python3
"""pivot_ema_30m_scanner.py — PIVOT BOSS + EMA, 30m TF (user spec v2, 21 Aug 2026).
Pushes to TradingView '1Pre-Exp' (Account 1 only).

Daily reference = last completed daily bar BEFORE today (previous session OHLC):
    r  = H - L
    H3 = C + r * (1.1 / 4)           (Camarilla H3)
    H4 = C + r * (1.1 / 2)           (Camarilla H4)
    H5 = C + r * (1.1 * 1.168 / 2)   (Camarilla H5)
    L3 = C - r * (1.1 / 4)           (Camarilla L3)
    BC = (H + L) / 2                 (bottom central of the daily CPR)
    GPZ+ (bullish Golden Pivot Zone) = L3 > BC
    GPZ- (bearish Golden Pivot Zone) = H3 < BC
    (definitions match the suite's port of the 'FUTURE EA & GPZ TABLE' Pine)

SIGNAL — ALL conditions on the 30m TF:
  1. EMA LADDER      : EMA10 > EMA20 > EMA50
  2. OPEN            : today's session open between H4 and H5.
     Pre-open (no session bar yet) the previous close is used as the open
     proxy and rows are tagged '≈prevC'. Set ALLOW_PREOPEN_PROXY=0 to require
     the real session open (then pre-open runs simply find nothing).
  3. CLOSE > EMA10
  4. GPZ condition   : GPZ_MODE env — 'plus' (default: L3>BC, bullish levels),
     'minus' (H3<BC), 'either' (plus or minus), 'off' (no GPZ gate).
Rating: ⭐⭐⭐ single confluence signal.
"""

import json
import math
import os
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, timezone

import numpy as np
import pandas as pd
import requests
import yfinance as yf

from gann_1d_scanner import (
    get_tradingview_account1,
    load_universe_auto,
    tv_session,
)

TV_WATCHLIST_NAME = os.environ.get("TV_WATCHLIST_NAME", "1Pre-Exp")
TV_LIST_API = "https://www.tradingview.com/api/v1/symbols_list/"
RISK_PER_STOCK = int(os.environ.get("RISK_APPETITE", "5000"))
UNIVERSE_CAP = int(os.environ.get("UNIVERSE_CAP", "350"))

GPZ_MODE = os.environ.get("GPZ_MODE", "plus").strip().lower()  # plus|minus|either|off
ALLOW_PREOPEN_PROXY = os.environ.get("ALLOW_PREOPEN_PROXY", "1") == "1"

SIGNAL_TYPE = "PIVOT_BOSS_30M"


# ── pivot math ───────────────────────────────────────────────────────────────
def _naive(df: pd.DataFrame) -> pd.DataFrame:
    """Strip tz-awareness so comparisons with naive ISO dates never raise."""
    if df is not None and getattr(df.index, "tz", None) is not None:
        df = df.copy()
        df.index = df.index.tz_localize(None)
    return df


def daily_pivot_set(df_daily: pd.DataFrame, today_iso: str) -> dict:
    """Pivot set from the last COMPLETED daily bar (before today's session).
    Returns None when there is no completed bar."""
    if df_daily is None or len(df_daily) == 0:
        return None
    df = _naive(df_daily).dropna(subset=["High", "Low", "Close"])
    if len(df) == 0:
        return None
    past = df[df.index < pd.Timestamp(today_iso)]
    ref = past.iloc[-1] if len(past) > 0 else df.iloc[-1]
    h = float(ref["High"])
    l = float(ref["Low"])
    c = float(ref["Close"])
    r = h - l
    if r <= 0:
        return None
    bc = (h + l) / 2.0
    pp = (h + l + c) / 3.0
    tc = pp * 2.0 - bc
    h3 = c + r * (1.1 / 4.0)
    h4 = c + r * (1.1 / 2.0)
    h5 = c + r * (1.1 * 1.168 / 2.0)
    l3 = c - r * (1.1 / 4.0)
    return {
        "refDate": str(ref.name.date()),
        "range": round(r, 2),
        "PP": round(pp, 2), "BC": round(bc, 2), "TC": round(tc, 2),
        "H3": round(h3, 2), "H4": round(h4, 2), "H5": round(h5, 2),
        "L3": round(l3, 2),
        "gpzBullish": bool(l3 > bc),   # GPZ+ : L3 > BC
        "gpzBearish": bool(h3 < bc),   # GPZ- : H3 < BC
    }


def ema(series: pd.Series, span: int) -> float:
    """EMA of 30m closes (adjust=False). NaN when history is too short."""
    s = series.dropna()
    if len(s) < span:
        return float("nan")
    return float(s.ewm(span=span, adjust=False).mean().iloc[-1])


def gpz_ok(ps: dict, mode: str) -> bool:
    if mode == "plus":
        return ps["gpzBullish"]
    if mode == "minus":
        return ps["gpzBearish"]
    if mode == "either":
        return ps["gpzBullish"] or ps["gpzBearish"]
    return True  # 'off'


def evaluate_symbol(symbol: str, df_30m: pd.DataFrame, df_daily: pd.DataFrame,
                    today_iso: str, gpz_mode: str = GPZ_MODE,
                    preopen_proxy: bool = ALLOW_PREOPEN_PROXY) -> dict:
    out = {"symbol": symbol, "signals": [], "metrics": {}}
    if df_30m is None or len(df_30m) < 60:
        return out
    df30 = _naive(df_30m).dropna(subset=["Close", "Open"])
    if len(df30) < 60:
        return out
    ps = daily_pivot_set(df_daily, today_iso)
    if ps is None:
        return out

    # 1. EMA ladder on 30m
    e10 = ema(df30["Close"], 10)
    e20 = ema(df30["Close"], 20)
    e50 = ema(df30["Close"], 50)
    if math.isnan(e10) or math.isnan(e20) or math.isnan(e50):
        return out
    ladder = e10 > e20 > e50

    # 2. Session open between H4 and H5
    today = pd.Timestamp(today_iso)
    t30 = df30[df30.index >= today]
    if len(t30) > 0:
        session_open = float(t30["Open"].iloc[0])
        open_is_actual = True
    else:
        if not preopen_proxy:
            return out
        prev = df30[df30.index < today]
        if len(prev) == 0:
            return out
        session_open = float(prev["Close"].iloc[-1])  # pre-open proxy = prev close
        open_is_actual = False

    close = float(df30["Close"].iloc[-1])
    h3, h4, h5, bc = ps["H3"], ps["H4"], ps["H5"], ps["BC"]

    cond_open = h4 < session_open < h5
    cond_close = close > e10
    cond_gpz = gpz_ok(ps, gpz_mode)

    out["metrics"] = {
        "price": round(close, 2),
        "open": round(session_open, 2),
        "openActual": open_is_actual,
        "ema10": round(e10, 2),
        "ema20": round(e20, 2),
        "ema50": round(e50, 2),
        "ladder": bool(ladder),
        "gpzMode": gpz_mode,
        "pivots": ps,
    }

    if ladder and cond_open and cond_close and cond_gpz:
        out["signals"].append({
            "type": SIGNAL_TYPE,
            "stars": "⭐⭐⭐",
            "open": round(session_open, 2),
            "openActual": open_is_actual,
            "ema10": round(e10, 2),
            "h3": h3, "h4": h4, "h5": h5, "bc": bc,
            "gpz": "PLUS" if ps["gpzBullish"] else "MINUS" if ps["gpzBearish"] else "—",
            "refDate": ps["refDate"],
        })
    return out


# ── data fetch (parallel, same pattern as the main-branch engine) ────────────
def _download_batched(tickers, period, interval, batch_size, workers=3):
    import time
    frames = {}
    chunks = [tickers[i:i + batch_size] for i in range(0, len(tickers), batch_size)]

    def _fetch(chunk):
        for attempt in (1, 2):
            try:
                data = yf.download(
                    chunk, period=period, interval=interval, group_by="ticker",
                    progress=False, threads=False, auto_adjust=False,
                )
                break
            except Exception as exc:
                if attempt == 2:
                    print(f"⚠️ batch failed twice, skipped: {exc}")
                    return {}
                time.sleep(3)
        out = {}
        for tkr in chunk:
            try:
                df = data if len(chunk) == 1 else data[tkr]
                if df is not None and len(df) > 0:
                    out[tkr] = df
            except Exception:
                continue
        return out

    with ThreadPoolExecutor(max_workers=workers) as ex:
        futs = [ex.submit(_fetch, c) for c in chunks]
        for fut in as_completed(futs):
            try:
                frames.update(fut.result())
            except Exception:
                continue
    return frames


# ── TV push (Account 1 ONLY, same custom/replace flow as the Gann scanner) ───
def build_rows(results):
    rows = []
    for ev in results:
        m = ev["metrics"]
        sym = ev["symbol"]
        for sg in ev["signals"]:
            parts = [
                f"{sg.get('stars','⭐')} {sg['type']} 🟢 BUY {sym}",
                f"₹ {int(m['price'])}",
                f"O {sg['open']}{'' if sg['openActual'] else ' ≈prevC'}",
                "EMA10>20>50",
                f"H4 {sg['h4']} • H5 {sg['h5']}",
                f"GPZ{sg['gpz']}",
            ]
            rows.append((SIGNAL_TYPE, sym, " • ".join(parts)))
    rows.sort(key=lambda r: r[1])
    return rows


def push_watchlist(rows):
    account = get_tradingview_account1()
    if not account:
        print("⚠️ TV push skipped: TV_SESSIONID not set")
        return
    try:
        session = tv_session(account)
    except Exception as exc:
        print(f"⚠️ TV session setup failed: {exc}")
        return
    ist_now = datetime.now(timezone.utc) + timedelta(hours=5, minutes=30)
    payload = [
        f"###Last updated: {ist_now.strftime('%d.%m.%y %I:%M %p IST')}",
        f"###₹{account['risk']} risk per stock",
        "###1Pre-Exp · Pivot Boss + EMA 30m",
        f"###EMA10>20>50 · Open H4-H5 · Close>EMA10 · GPZ {GPZ_MODE}",
    ]
    for sig, sym, caption in rows:
        payload.append(f"###{caption}")
        payload.append(f"NSE:{sym}")
    try:
        lresp = session.get(TV_LIST_API + "custom/", timeout=20)
        if lresp.status_code != 200:
            print(f"⚠️ custom list fetch HTTP {lresp.status_code}: {lresp.text[:200]}")
            return
        wl = next((x for x in lresp.json() if x.get("name") == TV_WATCHLIST_NAME), None)
        if not wl:
            cresp = session.post(TV_LIST_API + "custom/", json={"name": TV_WATCHLIST_NAME, "symbols": []}, timeout=20)
            wl = cresp.json() if cresp.status_code in (200, 201) else {}
        wid = wl.get("id")
        if not wid:
            print("⚠️ could not find/create watchlist id")
            return
        resp = session.post(
            f"{TV_LIST_API}custom/{wid}/replace/?unsafe=true",
            json=payload, timeout=30,
        )
        ok = resp.status_code in (200, 201, 204)
        print(f"{'✅' if ok else '❌'} {account['label']}: updated '{TV_WATCHLIST_NAME}' (HTTP {resp.status_code})")
        if not ok:
            print(resp.text[:300])
    except Exception as exc:
        print(f"⚠️ TV push failed: {exc}")


def main() -> int:
    symbols = load_universe_auto(UNIVERSE_CAP)
    print(f"💠 Pivot Boss + EMA 30m scan — universe {len(symbols)} | "
          f"GPZ mode: {GPZ_MODE} | pre-open proxy: {ALLOW_PREOPEN_PROXY}")
    if not symbols:
        print("❌ No universe — aborting (nothing to push).")
        return 1
    today_iso = (datetime.now(timezone.utc) + timedelta(hours=5, minutes=30)).strftime("%Y-%m-%d")

    yf_30m = [f"{s}.NS" for s in symbols]
    print("📥 fetching 30m bars (5d) + daily pivots (5d) in parallel...")
    frames_30m = _download_batched(yf_30m, period="5d", interval="30m", batch_size=40)
    frames_d = _download_batched(yf_30m, period="5d", interval="1d", batch_size=80)
    print(f"📥 30m: {len(frames_30m)}/{len(symbols)} · daily: {len(frames_d)}/{len(symbols)}")

    results = []
    skipped_preopen = 0
    for s in symbols:
        ev = evaluate_symbol(s, frames_30m.get(f"{s}.NS"), frames_d.get(f"{s}.NS"),
                             today_iso, gpz_mode=GPZ_MODE, preopen_proxy=ALLOW_PREOPEN_PROXY)
        if ev["signals"]:
            results.append(ev)
        elif "price" not in ev["metrics"]:
            skipped_preopen += 1
    if skipped_preopen:
        print(f"⏳ {skipped_preopen} names skipped: no session bars yet "
              f"(pre-open proxy {'on' if ALLOW_PREOPEN_PROXY else 'off'})")

    results.sort(key=lambda x: x["metrics"]["price"])

    payload = {
        "generatedAt": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "generatedAtIST": (datetime.now(timezone.utc) + timedelta(hours=5, minutes=30)).strftime("%d.%m.%y %I:%M %p IST"),
        "scanName": "1Pre-Exp · Pivot Boss + EMA 30m",
        "gpzMode": GPZ_MODE,
        "universeSize": len(symbols),
        "fetched30m": len(frames_30m),
        "fetchedDaily": len(frames_d),
        "signalCount": len(results),
        "signals": results,
    }
    with open("latest_results.json", "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2, ensure_ascii=False)
    print("📁 latest_results.json written (Pivot Boss + EMA 30m)")

    rows = build_rows(results)
    push_watchlist(rows)
    print(f"📺 TV '1Pre-Exp': {len(rows)} rows (Account 1 only)")

    print("\n═══ signals ═══")
    for ev in results[:40]:
        m = ev["metrics"]
        p = m["pivots"]
        open_tag = "O" if m["openActual"] else "O≈prevC"
        print(f"  {ev['symbol']:12s} ₹{m['price']:9.2f} {open_tag} {m['open']:9.2f} "
              f"EMA {m['ema10']:.2f}>{m['ema20']:.2f}>{m['ema50']:.2f} "
              f"H3 {p['H3']:.2f} H4 {p['H4']:.2f} H5 {p['H5']:.2f} BC {p['BC']:.2f} ref {p['refDate']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
