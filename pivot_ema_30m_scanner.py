#!/usr/bin/env python3
"""pivot_ema_30m_scanner.py — PIVOT BOSS + EMA, 30m TF (user spec v2, 21 Aug 2026).
Pushes to TradingView '1Pre-Exp' on BOTH accounts: Account 1 (₹5,000 risk)
and Account 2 (₹1,000 risk) — 1Pre-style narration, SL = previous day low.

Daily reference = last completed daily bar BEFORE today (previous session OHLC).
Formulas EXACTLY as on pivotboss.com "The Camarilla Equation Explained":
    RANGE = H - L
    H4 = C + RANGE * 1.1/2
    H3 = C + RANGE * 1.1/4
    L3 = C - RANGE * 1.1/4
    L4 = C - RANGE * 1.1/2
    H5 = (H / L) * C
    L5 = C - (H5 - C)
    BC = (H + L) / 2                 (bottom central of the daily CPR)
    GPZ+ (bullish Golden Pivot Zone) = L3 > BC
    GPZ- (bearish Golden Pivot Zone) = H3 < BC
    (definitions match the suite's port of the 'FUTURE EA & GPZ TABLE' Pine)

SIGNAL — ALL conditions on the 30m TF:
  1. EMA LADDER      : EMA10 > EMA20 > EMA50
  2. OPEN            : today's open between H4 and H5. Open source, in order:
     a) NSE pre-open indicative open (IEP) — the 9:00-9:15 pre-open session's
        equilibrium price, fetched from the NSE pre-open API; only accepted
        when its per-symbol timestamp is TODAY (stale feed = ignored).
     b) the real 9:15+ session's first 30m bar open.
     NOTE: H4/H5 always sit ABOVE the previous close (H4 = C + 0.55r), so
     without an open source nothing can pass this filter — by design.
  3. CLOSE > EMA10
  4. GPZ condition   : GPZ_MODE env — 'plus' (default: L3>BC, bullish levels),
     'minus' (H3<BC), 'either' (plus or minus), 'off' (no GPZ gate).

When NO open source exists yet (night / before 9:00), the run emits a
WATCH-READY section instead of staying empty: names passing conditions
1+3+4, sorted by smallest gap to the H4-H5 band, tagged 👀 — these are the
names most likely to fire once they open inside the band.

Rating: ⭐⭐⭐ full confluence signal · ⭐⭐ watch-ready.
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
    load_universe_auto,
    tv_session,
)

TV_WATCHLIST_NAME = os.environ.get("TV_WATCHLIST_NAME", "1Pre-Exp")
TV_LIST_API = "https://www.tradingview.com/api/v1/symbols_list/"
RISK_ACCOUNT1 = int(os.environ.get("RISK_ACCOUNT1", "5000"))
RISK_ACCOUNT2 = int(os.environ.get("RISK_ACCOUNT2", "1000"))
UNIVERSE_CAP = int(os.environ.get("UNIVERSE_CAP", "350"))

GPZ_MODE = os.environ.get("GPZ_MODE", "plus").strip().lower()  # plus|minus|either|off
WATCH_CAP = int(os.environ.get("WATCH_CAP", "25"))  # max watch-ready rows

NSE_PREOPEN_URL = "https://www.nseindia.com/api/market-data-pre-open?key=ALL"
NSE_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36",
    "Accept": "*/*",
    "Accept-Language": "en-US,en;q=0.9",
    "Referer": "https://www.nseindia.com/",
    "X-Requested-With": "XMLHttpRequest",
}

SIGNAL_TYPE = "PIVOT_BOSS_30M"
WATCH_TYPE = "WATCH_READY"

MONTHS = {"jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6,
          "jul": 7, "aug": 8, "sep": 9, "oct": 10, "nov": 11, "dec": 12}


def ist_now() -> datetime:
    return datetime.now(timezone.utc) + timedelta(hours=5, minutes=30)


# ── NSE pre-open (indicative open / IEP) ─────────────────────────────────────
def fetch_nse_preopen(today_iso: str) -> dict:
    """NSE pre-open feed -> {SYMBOL: {"iep": float, "when": "DD-Mon-YYYY HH:MM:SS"}}.
    Only entries whose per-symbol lastUpdateTime is TODAY are kept (the API
    serves the previous session's snapshot outside pre-open hours).
    Non-fatal: returns {} on any failure."""
    out = {}
    try:
        r = requests.get(NSE_PREOPEN_URL, headers=NSE_HEADERS, timeout=20)
        if r.status_code != 200:
            print(f"⚠️ NSE pre-open HTTP {r.status_code}")
            return {}
        data = r.json().get("data") or []
        for item in data:
            md = item.get("metadata") or {}
            sym = str(md.get("symbol") or "").upper()
            det = (item.get("detail") or {}).get("preOpenMarket") or {}
            iep = det.get("IEP")
            when = str(det.get("lastUpdateTime") or "")
            if not sym or iep in (None, "", "-"):
                continue
            # staleness guard: timestamp must carry today's date (IST day)
            m = __import__("re").search(r"(\d{2})-([A-Za-z]{3})-(\d{4})", when)
            if not m:
                continue
            when_iso = f"{m.group(3)}-{MONTHS[m.group(2).lower()]:02d}-{int(m.group(1)):02d}"
            if when_iso != today_iso:
                continue
            try:
                out[sym] = {"iep": float(iep), "when": when}
            except (TypeError, ValueError):
                continue
    except Exception as exc:
        print(f"⚠️ NSE pre-open fetch failed (non-fatal): {exc}")
    return out


def _norm_nse(sym: str) -> str:
    return "".join(ch for ch in (sym or "").upper() if ch.isalnum())


def iep_for(symbol: str, preopen: dict):
    if symbol in preopen:
        return preopen[symbol]
    # secondary match: NSE uses M&M / BAJAJ-AUTO style codes
    key = _norm_nse(symbol)
    for s, v in preopen.items():
        if _norm_nse(s) == key:
            return v
    return None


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
    h5 = (h / l) * c                 # pivotboss.com exact H5
    l3 = c - r * (1.1 / 4.0)
    l4 = c - r * (1.1 / 2.0)
    l5 = c - (h5 - c)                # pivotboss.com exact L5
    return {
        "refDate": str(ref.name.date()),
        "refLow": round(l, 2),
        "refHigh": round(h, 2),
        "range": round(r, 2),
        "PP": round(pp, 2), "BC": round(bc, 2), "TC": round(tc, 2),
        "H3": round(h3, 2), "H4": round(h4, 2), "H5": round(h5, 2),
        "L3": round(l3, 2), "L4": round(l4, 2), "L5": round(l5, 2),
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
                    preopen: dict = None) -> dict:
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

    close = float(df30["Close"].iloc[-1])
    h3, h4, h5, bc = ps["H3"], ps["H4"], ps["H5"], ps["BC"]

    # 3. close > EMA10 · 4. GPZ — computed once for both signal tiers
    cond_close = close > e10
    cond_gpz = gpz_ok(ps, gpz_mode)
    gpz_tag = "PLUS" if ps["gpzBullish"] else "MINUS" if ps["gpzBearish"] else "—"

    out["metrics"] = {
        "price": round(close, 2),
        "ema10": round(e10, 2),
        "ema20": round(e20, 2),
        "ema50": round(e50, 2),
        "ladder": bool(ladder),
        "gpzMode": gpz_mode,
        "pivots": ps,
        "gapToH4Pct": round((h4 - close) / close * 100.0, 2) if close else None,
    }

    # 2. OPEN source: NSE pre-open IEP (today) → real session open → none
    open_val = None
    open_tag = None
    iep = iep_for(symbol, preopen or {})
    if iep:
        open_val = iep["iep"]
        open_tag = "PRE"
    else:
        today = pd.Timestamp(today_iso)
        t30 = df30[df30.index >= today]
        if len(t30) > 0:
            open_val = float(t30["Open"].iloc[0])
            open_tag = "OPEN"

    if open_val is not None:
        cond_open = h4 < open_val < h5
        out["metrics"]["open"] = round(open_val, 2)
        out["metrics"]["openTag"] = open_tag
        if ladder and cond_open and cond_close and cond_gpz:
            out["signals"].append({
                "type": SIGNAL_TYPE,
                "stars": "⭐⭐⭐",
                "open": round(open_val, 2),
                "openTag": open_tag,
                "ema10": round(e10, 2),
                "h3": h3, "h4": h4, "h5": h5, "bc": bc,
                "gpz": gpz_tag,
                "refDate": ps["refDate"],
                "refLow": ps["refLow"],
            })
    else:
        # No open source yet (night / pre 9:00) → watch-ready tier:
        # conditions 1+3+4 only; the open filter stays pending.
        out["metrics"]["open"] = None
        out["metrics"]["openTag"] = "NONE"
        if ladder and cond_close and cond_gpz:
            out["signals"].append({
                "type": WATCH_TYPE,
                "stars": "⭐⭐",
                "ema10": round(e10, 2),
                "h3": h3, "h4": h4, "h5": h5, "bc": bc,
                "gpz": gpz_tag,
                "gapToH4Pct": out["metrics"]["gapToH4Pct"],
                "refDate": ps["refDate"],
                "refLow": ps["refLow"],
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


# ── TV push — BOTH accounts (same custom/replace flow as the Gann scanner) ──
def get_tradingview_accounts():
    """Account 1 (₹5,000 risk) + Account 2 (₹1,000 risk). Missing sessions
    are skipped — the list is updated on every account that has credentials."""
    accounts = []
    spec = (
        ("TradingView Account 1", "TV_SESSIONID", "TV_SESSIONID_SIGN", RISK_ACCOUNT1),
        ("TradingView Account 2", "TV_SESSIONID_2", "TV_SESSIONID_SIGN_2", RISK_ACCOUNT2),
    )
    for label, sid_env, sign_env, risk in spec:
        sid = os.environ.get(sid_env, "").strip()
        if not sid:
            continue
        accounts.append({
            "label": label,
            "session_id": sid,
            "sessionid_sign": os.environ.get(sign_env, "").strip(),
            "risk": risk,
        })
    return accounts
def _sl_and_qty(price: float, ref_low: float, risk: int):
    """Prev-day-low stop + multiple-of-10 quantity (1Pre narration rule)."""
    sl_price = round(ref_low, 2)
    sl_pts = max(1, math.ceil(abs(price - sl_price)))
    qty = max(10, int((risk / sl_pts) // 10 * 10))
    return sl_price, sl_pts, qty


def build_rows(results, risk: int):
    """1Pre-style narration per account risk:
    '⭐⭐⭐ BUY Q 550 · SL 9 · SL ₹313 · ₹321 · GPZPLUS PRE'"""
    rows = []
    watch = []
    for ev in results:
        m = ev["metrics"]
        sym = ev["symbol"]
        price = m["price"]
        for sg in ev["signals"]:
            sl_price, sl_pts, qty = _sl_and_qty(price, sg.get("refLow") or price, risk)
            if sg["type"] == SIGNAL_TYPE:
                parts = [
                    f"{sg.get('stars','⭐')} BUY Q {qty}",
                    f"SL {sl_pts}",
                    f"SL ₹{int(sl_price)}",
                    f"₹{int(price)}",
                    f"GPZ{sg['gpz']} {sg['openTag']}",
                ]
                rows.append((SIGNAL_TYPE, sym, " · ".join(parts)))
            else:  # watch-ready
                parts = [
                    f"{sg.get('stars','⭐')} WATCH {sym}",
                    f"SL ₹{int(sl_price)}",
                    f"₹{int(price)}",
                    f"gapH4 {sg['gapToH4Pct']}%",
                    f"GPZ{sg['gpz']}",
                ]
                watch.append((WATCH_TYPE, sym, " · ".join(parts), sg["gapToH4Pct"]))
    rows.sort(key=lambda r: r[1])
    watch.sort(key=lambda r: r[3])  # nearest to the band first
    return rows + [w[:3] for w in watch[:WATCH_CAP]]


def push_watchlist(rows_by_account):
    """Push the same watchlist to EVERY TradingView account that has
    credentials — each with its own risk-adjusted narration."""
    accounts = get_tradingview_accounts()
    if not accounts:
        print("⚠️ TV push skipped: no TradingView sessions set")
        return
    now_ist = ist_now()
    for account in accounts:
        rows = rows_by_account.get(account["label"]) or []
        try:
            session = tv_session(account)
        except Exception as exc:
            print(f"⚠️ {account['label']}: TV session setup failed: {exc}")
            continue
        payload = [
            f"###Last updated: {now_ist.strftime('%d.%m.%y %I:%M %p IST')}",
            f"###{account['risk']} RISK PER STOCK",
            "###ORDER: ALL BUY FIRST. THEN SELL",
            "###⭐⭐⭐ / ⭐⭐ / ⭐",
            f"###GPZ: DAILY ({GPZ_MODE})",
            "###30M CONFIRM: EMA10>20>50 · Open H4-H5 · Close>EMA10",
            "###SL = PREV DAY LOW · QTY = MULTIPLE OF 10",
        ]
        cur = None
        for sig, sym, caption in rows:
            if sig != cur:
                payload.append(f"###{sig}")
                cur = sig
            payload.append(f"###{caption}")
            payload.append(f"NSE:{sym}")
        if not rows:
            payload.append("###0 signals — no open data yet (re-run after 09:00/09:15)")
        try:
            lresp = session.get(TV_LIST_API + "custom/", timeout=20)
            if lresp.status_code != 200:
                print(f"⚠️ {account['label']}: custom list fetch HTTP {lresp.status_code}: {lresp.text[:200]}")
                continue
            wl = next((x for x in lresp.json() if x.get("name") == TV_WATCHLIST_NAME), None)
            if not wl:
                cresp = session.post(TV_LIST_API + "custom/", json={"name": TV_WATCHLIST_NAME, "symbols": []}, timeout=20)
                wl = cresp.json() if cresp.status_code in (200, 201) else {}
            wid = wl.get("id")
            if not wid:
                print(f"⚠️ {account['label']}: could not find/create watchlist id")
                continue
            resp = session.post(
                f"{TV_LIST_API}custom/{wid}/replace/?unsafe=true",
                json=payload, timeout=30,
            )
            ok = resp.status_code in (200, 201, 204)
            print(f"{'✅' if ok else '❌'} {account['label']}: updated '{TV_WATCHLIST_NAME}' (HTTP {resp.status_code})")
            if not ok:
                print(resp.text[:300])
        except Exception as exc:
            print(f"⚠️ {account['label']}: TV push failed: {exc}")


def main() -> int:
    symbols = load_universe_auto(UNIVERSE_CAP)
    print(f"💠 Pivot Boss + EMA 30m scan — universe {len(symbols)} | GPZ mode: {GPZ_MODE}")
    if not symbols:
        print("❌ No universe — aborting (nothing to push).")
        return 1
    today = ist_now()
    today_iso = today.strftime("%Y-%m-%d")

    preopen = fetch_nse_preopen(today_iso)
    print(f"📡 NSE pre-open IEPs for today: {len(preopen)} symbols")

    yf_30m = [f"{s}.NS" for s in symbols]
    print("📥 fetching 30m bars (5d) + daily pivots (5d) in parallel...")
    frames_30m = _download_batched(yf_30m, period="5d", interval="30m", batch_size=40)
    frames_d = _download_batched(yf_30m, period="5d", interval="1d", batch_size=80)
    print(f"📥 30m: {len(frames_30m)}/{len(symbols)} · daily: {len(frames_d)}/{len(symbols)}")

    results = []
    for s in symbols:
        ev = evaluate_symbol(s, frames_30m.get(f"{s}.NS"), frames_d.get(f"{s}.NS"),
                             today_iso, gpz_mode=GPZ_MODE, preopen=preopen)
        if ev["signals"]:
            results.append(ev)

    full = [e for e in results if any(g["type"] == SIGNAL_TYPE for g in e["signals"])]
    watch = [e for e in results if all(g["type"] == WATCH_TYPE for g in e["signals"])]
    results.sort(key=lambda x: x["metrics"]["price"])

    payload = {
        "generatedAt": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "generatedAtIST": today.strftime("%d.%m.%y %I:%M %p IST"),
        "scanName": "1Pre-Exp · Pivot Boss + EMA 30m",
        "gpzMode": GPZ_MODE,
        "universeSize": len(symbols),
        "fetched30m": len(frames_30m),
        "fetchedDaily": len(frames_d),
        "nsePreopenIepCount": len(preopen),
        "signalCount": len(full),
        "watchReadyCount": min(len(watch), WATCH_CAP),
        "signals": results,
    }
    with open("latest_results.json", "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2, ensure_ascii=False)
    print("📁 latest_results.json written (Pivot Boss + EMA 30m)")

    rows_by_account = {
        a["label"]: build_rows(results, a["risk"])
        for a in get_tradingview_accounts()
    }
    push_watchlist(rows_by_account)
    for label, rows in rows_by_account.items():
        print(f"📺 TV '1Pre-Exp' [{label}]: {len(rows)} rows "
              f"({len(full)} signals + {min(len(watch), WATCH_CAP)} watch-ready)")

    print("\n═══ signals ═══")
    for ev in results[:40]:
        m = ev["metrics"]
        p = m["pivots"]
        for sg in ev["signals"]:
            if sg["type"] == SIGNAL_TYPE:
                print(f"  {ev['symbol']:12s} ₹{m['price']:9.2f} O{sg['openTag']} {sg['open']:9.2f} "
                      f"EMA {m['ema10']:.2f}>{m['ema20']:.2f}>{m['ema50']:.2f} "
                      f"H4 {p['H4']:.2f} H5 {p['H5']:.2f} GPZ{sg['gpz']} ref {p['refDate']}")
            else:
                print(f"  {ev['symbol']:12s} ₹{m['price']:9.2f} 👀 WATCH gapH4 {sg['gapToH4Pct']:5.2f}% "
                      f"EMA {m['ema10']:.2f}>{m['ema20']:.2f}>{m['ema50']:.2f} "
                      f"H4 {p['H4']:.2f} H5 {p['H5']:.2f} GPZ{sg['gpz']} ref {p['refDate']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
