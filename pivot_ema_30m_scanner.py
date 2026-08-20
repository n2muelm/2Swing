#!/usr/bin/env python3
"""pivot_ema_30m_scanner.py — PIVOT BOSS + EMA, 30m TF (user spec 20 Aug 2026).
Pushes to TradingView '2Swing-Exp' (Account 1 only).

Definitions (Secrets of a Pivot Boss / suite's port of the 'FUTURE EA & GPZ
TABLE' PineScript):
  Daily reference bar = the last COMPLETED daily bar BEFORE today
  (yesterday's H/L/C — today's session pivots are computed from it).
    r  = H - L
    H3 = C + r * (1.1 / 4)          (Camarilla H3 — matches the ported engine)
    H4 = C + r * (1.1 / 2)          (Camarilla H4)
    H5 = C + r * (1.1 * 1.168 / 2)  (Camarilla H5, standard companion multiplier)
    BC = (H + L) / 2                (bottom central of the daily CPR)
    GPZ- (bearish Golden Pivot Zone breach) = H3 < BC  ← user's "DH3 < DBC" ✓

SIGNAL (all three must be true on the last completed 30m bar):
  1. EMA10(30m closes) > H3  AND  EMA10 < H4
  2. Close > H4  AND  Close < H5
  3. Daily GPZ breached: H3 < BC

Rating: ⭐⭐⭐ when the full confluence fires (single signal type).
No SL/TP invented here — the spec defines entry conditions only.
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

TV_WATCHLIST_NAME = os.environ.get("TV_WATCHLIST_NAME", "2Swing-Exp")
TV_LIST_API = "https://www.tradingview.com/api/v1/symbols_list/"
RISK_PER_STOCK = int(os.environ.get("RISK_APPETITE", "5000"))
UNIVERSE_CAP = int(os.environ.get("UNIVERSE_CAP", "350"))

SIGNAL_TYPE = "PIVOT_BOSS_30M"


# ── pivot math ───────────────────────────────────────────────────────────────
def daily_pivot_set(df_daily: pd.DataFrame, today_iso: str) -> dict:
    """Pivot set from the last COMPLETED daily bar (before today's session).
    Returns None when there is no completed bar."""
    if df_daily is None or len(df_daily) == 0:
        return None
    df = df_daily.dropna(subset=["High", "Low", "Close"])
    if len(df) == 0:
        return None
    # Reference = last bar strictly before today (today's bar may be live).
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
    return {
        "refDate": str(ref.name.date()),
        "range": round(r, 2),
        "PP": round(pp, 2), "BC": round(bc, 2), "TC": round(tc, 2),
        "H3": round(h3, 2), "H4": round(h4, 2), "H5": round(h5, 2),
        "gpzBearish": bool(h3 < bc),   # "DH3 < DBC"
        "gpzBullish": False,           # bullish variant would be L3 > BC (not used)
    }


def ema10(series: pd.Series) -> float:
    """EMA(10) of 30m closes (Wilder/standard, adjust=False)."""
    s = series.dropna()
    if len(s) < 10:
        return float("nan")
    return float(s.ewm(span=10, adjust=False).mean().iloc[-1])


def evaluate_symbol(symbol: str, df_30m: pd.DataFrame, df_daily: pd.DataFrame,
                    today_iso: str) -> dict:
    out = {"symbol": symbol, "signals": [], "metrics": {}}
    if df_30m is None or len(df_30m) < 30:
        return out
    ps = daily_pivot_set(df_daily, today_iso)
    if ps is None:
        return out

    close = float(df_30m["Close"].iloc[-1])
    e10 = ema10(df_30m["Close"])
    if math.isnan(e10):
        return out

    h3, h4, h5, bc = ps["H3"], ps["H4"], ps["H5"], ps["BC"]
    out["metrics"] = {
        "price": round(close, 2),
        "ema10": round(e10, 2),
        "pivots": ps,
    }

    cond1 = e10 > h3 and e10 < h4
    cond2 = close > h4 and close < h5
    cond3 = ps["gpzBearish"]  # daily GPZ breached: H3 < BC
    if cond1 and cond2 and cond3:
        out["signals"].append({
            "type": SIGNAL_TYPE,
            "stars": "⭐⭐⭐",
            "ema10": round(e10, 2),
            "h3": h3, "h4": h4, "h5": h5, "bc": bc,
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
                f"EMA10 {m['ema10']}",
                f"H3 {sg['h3']} • H4 {sg['h4']} • H5 {sg['h5']}",
                f"BC {sg['bc']}",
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
        "###2Swing-Exp · Pivot Boss + EMA 30m",
        "###EMA10 H3-H4 · Close H4-H5 · Daily GPZ breach H3<BC",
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
            json={"symbols": payload}, timeout=30,
        )
        print(f"{'✅' if resp.status_code == 200 else '❌'} {account['label']}: updated '{TV_WATCHLIST_NAME}' (HTTP {resp.status_code})")
        if resp.status_code != 200:
            print(resp.text[:200])
    except Exception as exc:
        print(f"⚠️ TV push failed: {exc}")


def main() -> int:
    symbols = load_universe_auto(UNIVERSE_CAP)
    print(f"💠 Pivot Boss + EMA 30m scan — universe {len(symbols)}")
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
    for s in symbols:
        ev = evaluate_symbol(s, frames_30m.get(f"{s}.NS"), frames_d.get(f"{s}.NS"), today_iso)
        if ev["signals"]:
            results.append(ev)

    results.sort(key=lambda x: x["metrics"]["price"])

    payload = {
        "generatedAt": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "generatedAtIST": (datetime.now(timezone.utc) + timedelta(hours=5, minutes=30)).strftime("%d.%m.%y %I:%M %p IST"),
        "scanName": "2Swing-Exp · Pivot Boss + EMA 30m",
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
    print(f"📺 TV '2Swing-Exp': {len(rows)} rows (Account 1 only)")

    print("\n═══ signals ═══")
    for ev in results[:40]:
        m = ev["metrics"]
        p = m["pivots"]
        print(f"  {ev['symbol']:12s} ₹{m['price']:9.2f} EMA10 {m['ema10']:8.2f} "
              f"H3 {p['H3']:8.2f} H4 {p['H4']:8.2f} H5 {p['H5']:8.2f} BC {p['BC']:8.2f} ref {p['refDate']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
