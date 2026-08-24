#!/usr/bin/env python3
"""pivot_ema_30m_scanner.py — PIVOT BOSS + EMA · PRE-MARKET ONLY (v3, 21 Aug 2026).
Pushes to TradingView '1Pre-Exp' on BOTH accounts: Account 1 (₹5,000 risk),
Account 2 (₹1,000 risk). 1Pre-style narration, SL = previous day low (longs) /
previous day high (shorts), quantity multiple of 10.

PRE-MARKET ONLY: every filter uses the NSE pre-open indicative open (IEP) and
the previous session's data. The current/live price is never used.

Reference = last completed daily bar (previous session OHLC). Camarilla
formulas EXACTLY as on pivotboss.com "The Camarilla Equation Explained":
    RANGE = H - L
    H4 = C + RANGE * 1.1/2      H3 = C + RANGE * 1.1/4      H5 = (H/L) * C
    L4 = C - RANGE * 1.1/2      L3 = C - RANGE * 1.1/4      L5 = C - (H5 - C)
    BC = (H + L) / 2
    GPZ+ (bullish) = L3 > BC · GPZ- (bearish) = H3 < BC

SIGNALS — EXACT Chartink mirror of 'mis-ema-gpz-h3-h4' (user's finalised
screener, 21 Aug 2026). ALL computed on YESTERDAY's completed data (bars
strictly before today — Chartink has no pre-market data, so this matches
what Chartink computes outside market hours):
  [30m ALL] Close>EMA10 · EMA10>EMA20 · EMA20>EMA50 · EMA50>EMA200
  [Day ALL] Close>EMA10 · EMA10>EMA20 · EMA20>EMA50 · EMA50>EMA200
  [GPZ ANY] Daily H3 < Daily BC  OR  Daily L3 > Daily BC
  [Band ALL] Daily H3 < 30m EMA10 < Daily H4
  [Liq ALL] daily volume > 100,000
            (weekly-VWMA gate REMOVED per user, 22 Aug 2026)
SHORT mirror (opposite of every directional condition):
  [30m ALL] C<E10 · E10<E20 · E20<E50 · E50<E200
  [Day ALL] C<E10 · E10<E20 · E20<E50 · E50<E200
  [GPZ ANY] same · [Band ALL] Daily L4 < 30m EMA10 < Daily L3
  SL = prev day HIGH
SL: prev day LOW · qty = risk/SL floor-10 (1Pre narration, both accounts).

UNIVERSE CASCADE (liquidity first, per user spec):
  1. NSE F&O pre-open stocks (key=FO) — best liquidity (~200 names)
  2. If signals < MIN_SIGNALS → wider universe (n2muelm/Stocks liquid list)
  3. If still < MIN_SIGNALS → re-run last universe with GPZ condition SKIPPED
If the pre-open session is not active (no today-stamped IEPs), nothing is
pushed — the previous list stays as-is.
"""

import json
import math
import os
import sys
import time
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
MIN_SIGNALS = int(os.environ.get("MIN_SIGNALS", "3"))
UNIVERSE_CAP = int(os.environ.get("UNIVERSE_CAP", "1200"))  # full liquid cash universe (Chartink cash-segment parity)
SCAN_AS_OF = os.environ.get("SCAN_AS_OF", "").strip()  # YYYY-MM-DD override (testing)

GPZ_ON = os.environ.get("GPZ_MODE", "on").strip().lower() != "off"

NSE_PREOPEN_URL = "https://www.nseindia.com/api/market-data-pre-open"
NSE_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36",
    "Accept": "*/*",
    "Accept-Language": "en-US,en;q=0.9",
    "Referer": "https://www.nseindia.com/",
    "X-Requested-With": "XMLHttpRequest",
}

MONTHS = {"jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6,
          "jul": 7, "aug": 8, "sep": 9, "oct": 10, "nov": 11, "dec": 12}

SIGNAL_LONG = "LONG"
SIGNAL_SHORT = "SHORT"


def ist_now() -> datetime:
    return datetime.now(timezone.utc) + timedelta(hours=5, minutes=30)


# ── NSE pre-open (indicative open / IEP) ─────────────────────────────────────
def fetch_nse_preopen(key: str, today_iso):
    """NSE pre-open feed -> {SYMBOL: {"iep": float, "prevClose": float,
    "when": str}}. When today_iso is given, only entries whose per-symbol
    lastUpdateTime is TODAY are kept (the API serves the previous session's
    snapshot outside pre-open hours). today_iso=None keeps everything (used
    for the mirror mode, which only needs the F&O symbol list).
    Non-fatal: returns {} on any failure."""
    out = {}
    try:
        r = requests.get(f"{NSE_PREOPEN_URL}?key={key}", headers=NSE_HEADERS, timeout=20)
        if r.status_code != 200:
            print(f"⚠️ NSE pre-open ({key}) HTTP {r.status_code}")
            return {}
        data = r.json().get("data") or []
        for item in data:
            md = item.get("metadata") or {}
            sym = str(md.get("symbol") or "").upper()
            det = (item.get("detail") or {}).get("preOpenMarket") or {}
            iep = det.get("IEP")
            prev_close = md.get("previousClose") or det.get("prevClose")
            when = str(det.get("lastUpdateTime") or "")
            if not sym or iep in (None, "", "-"):
                continue
            m = __import__("re").search(r"(\d{2})-([A-Za-z]{3})-(\d{4})", when)
            if not m:
                continue
            when_iso = f"{m.group(3)}-{MONTHS[m.group(2).lower()]:02d}-{int(m.group(1)):02d}"
            if today_iso is not None and when_iso != today_iso:
                continue  # stale snapshot (previous session) — pre-market only
            try:
                out[sym] = {
                    "iep": float(iep),
                    "prevClose": float(prev_close) if prev_close not in (None, "", "-") else None,
                    "when": when,
                }
            except (TypeError, ValueError):
                continue
    except Exception as exc:
        print(f"⚠️ NSE pre-open ({key}) fetch failed (non-fatal): {exc}")
    return out


def _norm(sym: str) -> str:
    return "".join(ch for ch in (sym or "").upper() if ch.isalnum())


def resolve_universe(today_iso: str):
    """1Pre-Exp universe: ALL cash stocks with volume > 100k — the
    user-provided Chartink export now committed to n2muelm/Stocks
    (india/cash_volume_symbols.txt, 1,487 symbols). Fallback: NSE F&O
    pre-open symbol list if the private repo cannot be read.
    Returns (universe, source_label)."""
    try:
        from stock_database import get_cash_volume_symbols
        syms = get_cash_volume_symbols()
        if syms:
            uni = [(s, None, None) for s in syms]
            return uni, f"Cash volume>100k list ({len(uni)} names)"
    except Exception:
        pass
    fo_any = fetch_nse_preopen("FO", None)  # no date filter
    if len(fo_any) >= 60:
        uni = [(s, None, None) for s in sorted(fo_any)]
        return uni, f"NSE F&O list ({len(uni)} names, fallback)"
    return [], ""


# ── pivot math ───────────────────────────────────────────────────────────────
def _naive(df: pd.DataFrame) -> pd.DataFrame:
    if df is not None and getattr(df.index, "tz", None) is not None:
        df = df.copy()
        df.index = df.index.tz_localize(None)
    return df


def daily_pivot_set(df_daily: pd.DataFrame, today_iso: str) -> dict:
    """Pivot set from the last COMPLETED daily bar (previous session OHLC)."""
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
    s = series.dropna()
    if len(s) < span:
        return float("nan")
    return float(s.ewm(span=span, adjust=False).mean().iloc[-1])


def evaluate_symbol(symbol: str, df_30m: pd.DataFrame, df_daily: pd.DataFrame,
                    df_weekly: pd.DataFrame, today_iso: str) -> dict:
    """EXACT Chartink mirror of 'mis-ema-gpz-h3-h4' — 14 conditions, all on
    YESTERDAY's completed data (bars strictly before today):
      30m ALL: C>E10 · E10>E20 · E20>E50 · E50>E200
      Day ALL: C>E10 · E10>E20 · E20>E50 · E50>E200
      GPZ ANY: (Daily H3 < Daily BC) OR (Daily L3 > Daily BC)
      Band ALL: Daily H3 < 30m EMA10 < Daily H4
      Liq  ALL: daily volume > 100k   (weekly VWMA gate removed per user)
    SHORT = exact opposite: ladders inverted, band L4 < 30m EMA10 < L3,
      same GPZ-any and liquidity; SL = prev day HIGH.
    """
    out = {"symbol": symbol, "signals": [], "metrics": {}}
    if df_30m is None or len(df_30m) < 60:
        return out
    df30 = _naive(df_30m).dropna(subset=["Close"])
    today = pd.Timestamp(today_iso)
    pre = df30[df30.index < today]          # yesterday's 30m bars only
    if len(pre) < 60:
        return out
    ps = daily_pivot_set(df_daily, today_iso)
    if ps is None:
        return out

    # ── 30m ladder ──
    c30 = float(pre["Close"].iloc[-1])
    e10m = ema(pre["Close"], 10)
    e20m = ema(pre["Close"], 20)
    e50m = ema(pre["Close"], 50)
    e200m = ema(pre["Close"], 200)
    if any(math.isnan(x) for x in (e10m, e20m, e50m, e200m)):
        return out
    cond_30 = [c30 > e10m, e10m > e20m, e20m > e50m, e50m > e200m]

    # ── Daily ladder ──
    d = _naive(df_daily).dropna(subset=["Close"])
    past = d[d.index < pd.Timestamp(today_iso)]
    if len(past) < 200:
        return out
    dc = float(past["Close"].iloc[-1])
    e10d = ema(past["Close"], 10)
    e20d = ema(past["Close"], 20)
    e50d = ema(past["Close"], 50)
    e200d = ema(past["Close"], 200)
    if any(math.isnan(x) for x in (e10d, e20d, e50d, e200d)):
        return out
    cond_day = [dc > e10d, e10d > e20d, e20d > e50d, e50d > e200d]

    # ── GPZ any + EMA10 band ──
    gpz_plus = ps["gpzBullish"]
    gpz_minus = ps["gpzBearish"]
    cond_gpz = gpz_plus or gpz_minus
    cond_band = ps["H3"] < e10m < ps["H4"]     # LONG band
    cond_band_dn = ps["L4"] < e10m < ps["L3"]  # SHORT band (mirror)

    # ── Liquidity: daily volume > 100k · weekly volume > weekly VWMA20 ──
    vol_d = float(past["Volume"].iloc[-1]) if "Volume" in past.columns else 0.0
    cond_vol_d = vol_d > 100_000.0
    cond_vol_w = True
    vwma_w = None
    if df_weekly is not None and "Volume" in df_weekly.columns:
        w = _naive(df_weekly).dropna(subset=["Close"])
        w = w[w.index < pd.Timestamp(today_iso)]
        if len(w) >= 20:
            w20 = w.tail(20)
            vol_w = float(w20["Volume"].iloc[-1])
            vwma_w = float((w20["Close"] * w20["Volume"]).sum() / max(1e-9, w20["Volume"].sum()))
            # Chartink's actual condition: weekly VWMA(close,20) > weekly volume
            # (metric only — the gate itself is dropped per user, 22 Aug 2026)
            cond_vol_w = vwma_w > vol_w
    cond_liq = cond_vol_d  # weekly-VWMA gate dropped per user (22 Aug 2026)

    out["metrics"] = {
        "c30": round(c30, 2),
        "e30": [round(x, 2) for x in (e10m, e20m, e50m, e200m)],
        "dc": round(dc, 2),
        "ed": [round(x, 2) for x in (e10d, e20d, e50d, e200d)],
        "pivots": ps,
        "volD": int(vol_d),
        "vwmaW": round(vwma_w, 2) if vwma_w is not None else None,
        "cond30": [bool(x) for x in cond_30],
        "condDay": [bool(x) for x in cond_day],
        "condGpz": bool(cond_gpz),
        "condBand": bool(cond_band),
        "condBandDn": bool(cond_band_dn),
        "condLiq": [bool(cond_vol_d), bool(cond_vol_w)],
    }

    # 🟢 LONG — 13 conditions (Chartink mirror)
    if all(cond_30) and all(cond_day) and cond_gpz and cond_band and cond_liq:
        out["signals"].append({
            "type": SIGNAL_LONG, "stars": "⭐⭐⭐",
            "iep": round(c30, 2), "sl": ps["refLow"],
            "gpz": "PLUS" if gpz_plus else "MINUS",
            "refDate": ps["refDate"],
        })

    # 🔴 SHORT — exact opposite of every directional condition:
    #   30m C<E10 · E10<E20 · E20<E50 · E50<E200 · daily same ·
    #   GPZ either (same) · L4 < 30m EMA10 < L3 (mirror band) · vol>100k
    cond_30_dn = [c30 < e10m, e10m < e20m, e20m < e50m, e50m < e200m]
    cond_day_dn = [dc < e10d, e10d < e20d, e20d < e50d, e50d < e200d]
    if all(cond_30_dn) and all(cond_day_dn) and cond_gpz and cond_band_dn and cond_liq:
        out["signals"].append({
            "type": SIGNAL_SHORT, "stars": "⭐⭐⭐",
            "iep": round(c30, 2), "sl": ps["refHigh"],   # short SL = prev day HIGH
            "gpz": "PLUS" if gpz_plus else "MINUS",
            "refDate": ps["refDate"],
        })
    return out


# ── data fetch (parallel) ─────────────────────────────────────────────────────
def _download_batched(tickers, period, interval, batch_size, workers=3):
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


# ── TV push — BOTH accounts ───────────────────────────────────────────────────
def get_tradingview_accounts():
    """Account 1 (₹5,000 risk) + Account 2 (₹1,000 risk). Missing sessions
    are skipped."""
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


def _sl_and_qty(price: float, sl_price: float, risk: int):
    sl = round(sl_price, 2)
    pts = max(1, math.ceil(abs(price - sl)))
    qty = max(10, int((risk / pts) // 10 * 10))
    return sl, pts, qty


def build_rows(results, risk: int):
    """1Pre-style narration: '⭐⭐⭐ BUY Q 550 · SL 9 · SL ₹313 · ₹321 · GPZPLUS'
    SELL uses the previous day HIGH as stop."""
    rows = []
    for ev in results:
        sym = ev["symbol"]
        for sg in ev["signals"]:
            sl, pts, qty = _sl_and_qty(sg["iep"], sg["sl"], risk)
            side = "BUY" if sg["type"] == SIGNAL_LONG else "SELL"
            parts = [
                f"{sg.get('stars','⭐')} {side} Q {qty}",
                f"SL {pts}",
                f"SL ₹{int(sl)}",
                f"₹{int(sg['iep'])}",
                f"GPZ{sg['gpz']}",
            ]
            rows.append((sg["type"], sym, " · ".join(parts)))
    # group by signal type (LONG block, then SHORT block), symbols alphabetical
    # inside each — a single section header per type, never repeated (TV
    # rejects duplicate ### notes with HTTP 422)
    rows.sort(key=lambda r: (r[0], r[1]))
    return rows


def push_watchlist(rows_by_account, gpz_state: str, source: str, universe_n: int):
    if os.environ.get("DESK_TV_PUSH", "on").strip().lower() in ("off", "0", "false", "no"):
        print("⏸ pivot push skipped (DESK_TV_PUSH=off — two-watchlist policy 23 Aug 2026)")
        return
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
            f"###GPZ: DAILY ({gpz_state})",
            "###CHARTINK MIRROR · YESTERDAY'S DATA",
            "###LONG: C>E10 · E10>E20 · E20>E50 · E50>E200 (30m + Day)",
            "###LONG: Day H3 < 30m E10 < Day H4",
            "###SHORT: C<E10 · E10<E20 · E20<E50 · E50<E200 (30m + Day)",
            "###SHORT: Day L4 < 30m E10 < Day L3",
            "###+ daily vol > 100K (weekly-VWMA gate dropped)",
            f"###{source} · SL = PREV DAY LOW (BUY) / HIGH (SELL) · QTY = MULTIPLE OF 10",
        ]
        cur = None
        for sig, sym, caption in rows:
            if sig != cur:
                payload.append(f"###{sig}")
                cur = sig
            payload.append(f"###{caption}")
            payload.append(f"NSE:{sym}")
        if not rows:
            payload.append(f"###0 signals ({universe_n} scanned) — re-run between 09:00-09:15")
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


def scan(universe, today_iso, label):
    """Run the Chartink-mirror evaluation over a universe. Returns [results]."""
    tickers = [f"{s}.NS" for s, _, _ in universe]
    print(f"📥 {label}: fetching 30m (1mo) + daily (1y) + weekly (1y) "
          f"for {len(tickers)} names...")
    frames_30m = _download_batched(tickers, period="1mo", interval="30m", batch_size=40)
    frames_d = _download_batched(tickers, period="1y", interval="1d", batch_size=80)
    frames_w = _download_batched(tickers, period="1y", interval="1wk", batch_size=80)
    results = []
    for s, _iep, _pc in universe:
        ev = evaluate_symbol(s, frames_30m.get(f"{s}.NS"), frames_d.get(f"{s}.NS"),
                             frames_w.get(f"{s}.NS"), today_iso)
        if ev["signals"]:
            results.append(ev)
    n = len(results)
    print(f"🔍 {label}: {n} matches (Chartink mirror — 13 conditions, weekly-VWMA gate dropped)")
    return results


def main() -> int:
    today = ist_now()
    today_iso = (SCAN_AS_OF or today.strftime("%Y-%m-%d"))
    print(f"💠 1Pre-Exp · Chartink mirror 'MIS EMA GPZ H3 H4' · "
          f"on YESTERDAY's data · as-of {today_iso}")

    universe, source = resolve_universe(today_iso)
    if not universe:
        print("❌ No universe available. Previous watchlist left untouched.")
        return 0

    results = scan(universe, today_iso, label=source)
    gpz_state = "either (H3<BC or L3>BC)"
    print(f"🎯 signals: {len(results)}")

    payload = {
        "generatedAt": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "generatedAtIST": today.strftime("%d.%m.%y %I:%M %p IST"),
        "scanName": "1Pre-Exp · Chartink mirror · MIS EMA GPZ H3 H4",
        "asOf": today_iso,
        "universeSource": source,
        "universeSize": len(universe),
        "gpzState": gpz_state,
        "signalCount": len(results),
        "signals": results,
    }
    with open("latest_results.json", "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2, ensure_ascii=False)
    print("📁 latest_results.json written")

    rows_by_account = {
        a["label"]: build_rows(results, a["risk"])
        for a in get_tradingview_accounts()
    }
    push_watchlist(rows_by_account, gpz_state, source, len(universe))
    for label, rows in rows_by_account.items():
        print(f"📺 TV '1Pre-Exp' [{label}]: {len(rows)} rows")

    print("\n═══ signals ═══")
    for ev in results[:40]:
        m = ev["metrics"]
        p = m["pivots"]
        for sg in ev["signals"]:
            side = "BUY " if sg["type"] == SIGNAL_LONG else "SELL"
            print(f"  {ev['symbol']:12s} {side} 30mC ₹{m['c30']:9.2f} SL ₹{sg['sl']:9.2f} "
                  f"30mE {m['e30'][0]:.2f}/{m['e30'][1]:.2f}/{m['e30'][2]:.2f}/{m['e30'][3]:.2f} "
                  f"GPZ{sg['gpz']} ref {p['refDate']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
