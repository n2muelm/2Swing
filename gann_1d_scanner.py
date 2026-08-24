#!/usr/bin/env python3
"""
gann_1d_scanner.py — GANN SQUARE BOX, 1D ONLY (user spec 20 Aug 2026).
Pushes to TradingView '2Swing-Exp' (Account 1 only).

Pure square-box geometry (MUFIN 1D reference chart): latest confirmed
pivot-high/pivot-low pair → box [t1,t2] × [bot,top] → Gann forward time
projection (square repeats) → fib price 38.2/50/61.8% → fib time
38.2/50/61.8/78.6% → diagonals. NO EMA-angle gate, NO weekly box.

Signals (daily):
  🔺 GANN_BREAK   close crosses ABOVE the current box top today
  🎯 GANN_SPRING  right-upper quadrant: 0.618 ≤ π < 1.0, τ ≥ 0.618,
                  close ≥ 61.8% fib, tight 3-day range ≤ 1.14
  ⚡ GANN_DIAG    close crosses above the rising diagonal today
  ⬆ GANN_EXTENDED π ≥ 1.0 (broke top earlier this cycle) — JSON only,
                  not pushed to TV

Liquidity floors: price ≥ ₹50, 20d avg volume ≥ 100k, box 5 ≤ dT ≤ 120.
Risk: ₹5,000/stock, SL = 3-day low, T1/T2 = 2R/3R. Uniform ⭐ display.
"""

import json
import math
import os
import sys
from datetime import datetime, timedelta, timezone

import numpy as np
import pandas as pd
import requests
import yfinance as yf

TV_WATCHLIST_NAME = os.environ.get("TV_WATCHLIST_NAME", "2Swing-Exp")
TV_LIST_API = "https://www.tradingview.com/api/v1/symbols_list/"
RISK_PER_STOCK = int(os.environ.get("RISK_APPETITE", "5000"))
UNIVERSE_CAP = int(os.environ.get("UNIVERSE_CAP", "350"))

LB = 90                      # daily pivot lookback (Pine input)
FIB_PRICE = (0.382, 0.5, 0.618)
FIB_TIME = (0.382, 0.5, 0.618, 0.786)
MIN_DT, MAX_DT = 5, 120
MIN_PRICE, MIN_VOL = 50.0, 100_000.0
SPRING_RANGE3_MAX = 1.14
SIGNAL_ORDER = {"GANN_BREAK": 0, "GANN_SPRING": 1, "GANN_DIAG": 2}


# ── Gann box ─────────────────────────────────────────────────────────────────
def pivots(series: pd.Series, lb: int):
    """ta.pivothigh/low equivalent: bar is extreme of the 2*lb+1 window."""
    s = series.values
    n = len(s)
    if n < 2 * lb + 1:
        return [], []
    ph_mask = np.zeros(n, dtype=bool)
    pl_mask = np.zeros(n, dtype=bool)
    for i in range(lb, n - lb):
        win = s[i - lb:i + lb + 1]
        if s[i] == win.max():
            ph_mask[i] = True
        if s[i] == win.min():
            pl_mask[i] = True
    hi = [(int(i), float(s[i])) for i in np.where(ph_mask)[0]]
    lo = [(int(i), float(s[i])) for i in np.where(pl_mask)[0]]
    return hi, lo


def latest_confirmed(events, n, lb):
    for idx, val in reversed(events):
        if idx <= n - 1 - lb:
            return idx, val
    return None


def build_box(ph, pl):
    (t_h, v_h), (t_l, v_l) = ph, pl
    t1, t2 = min(t_h, t_l), max(t_h, t_l)
    top, bot = max(v_h, v_l), min(v_h, v_l)
    return {"t1": t1, "t2": t2, "top": top, "bot": bot, "dT": t2 - t1, "dP": top - bot}


def project_box(box: dict, now: int):
    dT = box["dT"]
    ox = (now - box["t2"]) // dT
    left = box["t2"] + ox * dT
    return {**box, "left": left, "right": left + dT, "ox": ox}


def box_metrics(box, close_now, now):
    proj = project_box(box, now)
    dT, dP, bot = proj["dT"], proj["dP"], proj["bot"]
    tau = (now - proj["left"]) / dT if dT > 0 else 0.0
    pi = (close_now - bot) / dP if dP > 0 else 0.0
    fibs = {f"{round(f*100,1):g}%": bot + dP * f for f in FIB_PRICE}
    ftimes = {f"{round(f*100,1):g}%": proj["left"] + dT * f for f in FIB_TIME}
    diag_up = bot + dP * (now - proj["left"]) / dT if dT > 0 else bot
    diag_dn = proj["top"] - dP * (now - proj["left"]) / dT if dT > 0 else proj["top"]
    return {
        **proj,
        "tau": round(tau, 3),
        "pi": round(pi, 3),
        "fibs": {k: round(v, 2) for k, v in fibs.items()},
        "ftimes": {k: int(v) for k, v in ftimes.items()},
        "diag_up": round(diag_up, 2),
        "diag_dn": round(diag_dn, 2),
    }


def current_daily_box(df: pd.DataFrame, lb: int = LB):
    n = len(df)
    hi, lo = pivots(df["High"], lb)
    ph = latest_confirmed(hi, n, lb)
    pl = latest_confirmed(lo, n, lb)
    if not ph or not pl or ph[0] == pl[0]:
        return None
    box = build_box(ph, pl)
    if not (MIN_DT <= box["dT"] <= MAX_DT):
        return None
    return box


def evaluate_symbol(symbol: str, df: pd.DataFrame) -> dict:
    out = {"symbol": symbol, "signals": [], "metrics": {}}
    if df is None or len(df) < 2 * LB + 30:
        return out
    df = df.dropna(subset=["Close"])
    if df is None or len(df) == 0:
        return out
    close = df["Close"]
    n = len(df)
    now = n - 1
    price = float(close.iloc[-1])
    avg_vol = float(df["Volume"].tail(20).mean())
    out["metrics"]["price"] = round(price, 2)
    out["metrics"]["avgVol"] = int(avg_vol)

    box = current_daily_box(df)
    if box is None or price < MIN_PRICE or avg_vol < MIN_VOL:
        return out
    m = box_metrics(box, price, now)
    out["metrics"]["box"] = m

    prev = float(close.iloc[-2])
    top, bot = m["top"], m["bot"]
    diag_up = m["diag_up"]
    r3 = float(df["High"].iloc[-3:].max()) / max(1e-9, float(df["Low"].iloc[-3:].min()))

    if prev < top <= price:
        out["signals"].append({
            "type": "GANN_BREAK", "stars": "⭐⭐⭐", "top": round(top, 2),
            "tau": m["tau"], "pi": m["pi"], "fib618": m["fibs"]["61.8%"],
        })
    if 0.618 <= m["pi"] < 1.0 and m["tau"] >= 0.618 and price >= m["fibs"]["61.8%"] and r3 <= SPRING_RANGE3_MAX:
        out["signals"].append({
            "type": "GANN_SPRING", "stars": "⭐⭐", "fib618": m["fibs"]["61.8%"],
            "tau": m["tau"], "pi": m["pi"], "r3": round(r3, 3),
        })
    if float(diag_up) > 0 and prev < diag_up <= price:
        out["signals"].append({
            "type": "GANN_DIAG", "stars": "⭐", "diag_up": round(diag_up, 2),
            "tau": m["tau"], "pi": m["pi"],
        })
    if m["pi"] >= 1.0:
        out["signals"].append({
            "type": "GANN_EXTENDED", "stars": "—", "top": round(top, 2),
            "tau": m["tau"], "pi": m["pi"],
        })
    return out


# ── TradingView push (Account 1 ONLY) ────────────────────────────────────────
def get_tradingview_account1():
    sid = os.environ.get("TV_SESSIONID", "").strip()
    if not sid:
        return None
    return {
        "label": "TradingView Account 1",
        "session_id": sid,
        "sessionid_sign": os.environ.get("TV_SESSIONID_SIGN", "").strip(),
        "risk": RISK_PER_STOCK,
    }


def tv_session(account):
    session = requests.Session()
    session.cookies.set("sessionid", account["session_id"], domain=".tradingview.com")
    if account.get("sessionid_sign"):
        session.cookies.set("sessionid_sign", account["sessionid_sign"], domain=".tradingview.com")
    session.headers.update({
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)",
        "Origin": "https://www.tradingview.com",
        "Referer": "https://www.tradingview.com/",
        "X-Requested-With": "XMLHttpRequest",
    })
    session.get("https://www.tradingview.com/", timeout=20)
    csrf = session.cookies.get("csrftoken")
    session.headers["X-Csrftoken"] = csrf or ""
    session.headers["Content-Type"] = "application/json"
    return session


def build_rows(results):
    rows = []
    for ev in results:
        m = ev["metrics"]
        sym = ev["symbol"]
        price = m["price"]
        df_low_3d = m.get("low3d") or round(price * 0.97, 2)
        sl_price = df_low_3d
        sl_pts = max(1, math.ceil(abs(price - sl_price)))
        qty = max(10, int((RISK_PER_STOCK / sl_pts) // 10 * 10))
        t1 = round(price + 2 * sl_pts, 2)
        t2 = round(price + 3 * sl_pts, 2)
        for sg in ev["signals"]:
            if sg["type"] == "GANN_EXTENDED":
                continue
            parts = [
                f"{sg.get('stars','⭐')} {sg['type'].replace('GANN_','')} 🟢 BUY Q {qty}",
                f"SL {sl_pts} • SL ₹ {int(sl_price)}",
                f"T1 ₹ {int(t1)} • T2 ₹ {int(t2)}",
                f"₹ {int(price)}",
                f"τ {sg['tau']:.2f} π {sg['pi']:.2f}",
            ]
            if sg.get("fib618"):
                parts.append(f"fib61.8 ₹ {sg['fib618']}")
            rows.append((sg["type"], sym, " • ".join(parts)))
    # one row per symbol — TV rejects duplicate symbols in a list (HTTP 422).
    # Keep the highest-priority signal per SIGNAL_ORDER (BREAK > SPRING > DIAG).
    best = {}
    for sig, sym, caption in rows:
        if sym not in best or SIGNAL_ORDER.get(sig, 9) < SIGNAL_ORDER.get(best[sym][0], 9):
            best[sym] = (sig, sym, caption)
    rows = [best[s] for s in sorted(best)]
    rows.sort(key=lambda r: SIGNAL_ORDER.get(r[0], 9))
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
        "###2Swing-Exp · Gann Square Box 1D",
        "###Pivot box · fib 38.2/50/61.8 · fib time · diagonals",
    ]
    cur = None
    for sig, sym, caption in rows:
        if sig != cur:
            payload.append(f"###{sig}")
            cur = sig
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
            if cresp.status_code not in (200, 201, 204):
                print(f"⚠️ create watchlist HTTP {cresp.status_code}: {cresp.text[:200]}")
                return
            wl = cresp.json()
            print(f"➕ {account['label']}: created '{TV_WATCHLIST_NAME}' (ID {wl.get('id')})")
        resp = session.post(f"{TV_LIST_API}custom/{wl['id']}/replace/?unsafe=true", json=payload, timeout=30)
        ok = resp.status_code in (200, 201, 204)
        print(f"{'✅' if ok else '❌'} {account['label']}: updated '{TV_WATCHLIST_NAME}' (HTTP {resp.status_code})")
        if not ok:
            print(resp.text[:300])
    except Exception as exc:
        print(f"⚠️ TV push failed (non-fatal): {exc}")


# ── universe + data ──────────────────────────────────────────────────────────
def load_universe(path, cap=UNIVERSE_CAP):
    syms = []
    try:
        with open(path, encoding="utf-8") as f:
            for line in f:
                s = line.strip().upper()
                if s and all(ch.isalnum() or ch in "&-" for ch in s):
                    syms.append(s)
    except Exception:
        pass
    return syms[:cap]


def download(tickers, period="3y"):
    frames = {}
    for i in range(0, len(tickers), 80):
        chunk = tickers[i:i + 80]
        try:
            data = yf.download(chunk, period=period, interval="1d", group_by="ticker",
                               progress=False, threads=True, auto_adjust=False)
        except Exception as exc:
            print(f"⚠️ batch {i // 80} failed: {exc}")
            continue
        for tkr in chunk:
            try:
                df = data[tkr] if len(chunk) > 1 else data
                if df is not None and len(df) > 60:
                    frames[tkr] = df
            except Exception:
                pass
    return frames


def load_universe_auto(cap=UNIVERSE_CAP):
    """Local liquid_symbols.txt first, else the Stocks-universe loader
    (stock_database, same as swing_engine uses on the runner)."""
    universe_file = os.environ.get("UNIVERSE_FILE", "liquid_symbols.txt")
    syms = load_universe(universe_file)
    if not syms:
        try:
            from stock_database import get_nse_scan_symbols
            syms = [str(s).strip().upper() for s in (get_nse_scan_symbols() or [])][:cap]
            print(f"📚 universe from n2muelm/Stocks loader: {len(syms)}")
        except Exception as exc:
            print(f"⚠️ Stocks universe loader failed: {exc}")
    return syms


def main() -> int:
    symbols = load_universe_auto()
    print(f"💠 Gann 1D box scan — universe {len(symbols)}")
    if not symbols:
        print("❌ No universe — aborting (nothing to push).")
        return 1
    frames = download([f"{s}.NS" for s in symbols])
    print(f"📥 downloaded {len(frames)}/{len(symbols)}")

    results = []
    for s in symbols:
        df = frames.get(f"{s}.NS")
        if df is None or len(df.dropna(subset=["Close"])) == 0:
            continue
        # SL = 3-day low
        low3d = float(df["Low"].iloc[-3:].min())
        ev = evaluate_symbol(s, df)
        if ev["signals"]:
            ev["metrics"]["low3d"] = round(low3d, 2)
            results.append(ev)

    results.sort(key=lambda x: -len([g for g in x["signals"] if g["type"] != "GANN_EXTENDED"]))

    payload = {
        "generatedAt": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "generatedAtIST": (datetime.now(timezone.utc) + timedelta(hours=5, minutes=30)).strftime("%d.%m.%y %I:%M %p IST"),
        "scanName": "2Swing-Exp · Gann Square Box 1D",
        "universeSize": len(symbols),
        "fetched": len(frames),
        "signalCount": len(results),
        "signals": results,
    }
    with open("latest_results.json", "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2, ensure_ascii=False)
    print("📁 latest_results.json written (Gann 1D)")

    rows = build_rows(results)
    push_watchlist(rows)
    print(f"📺 TV '2Swing-Exp': {len(rows)} rows (Account 1 only)")

    print("\n═══ signals ═══")
    for ev in results[:40]:
        m = ev["metrics"]
        tags = ",".join(sg["type"].split("_")[1] for sg in ev["signals"] if sg["type"] != "GANN_EXTENDED")
        b = m["box"]
        print(f"  {ev['symbol']:12s} ₹{m['price']:9.2f} [{tags:8s}] τ={b['tau']:.2f} π={b['pi']:.2f} "
              f"top {b['top']:.1f} fib618 {b['fibs']['61.8%']:.1f}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
