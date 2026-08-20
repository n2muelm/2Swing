#!/usr/bin/env python3
"""
gann_angle_scanner.py — STRATEGY RESEARCH: Gann Square Box × EMA Angle Fan
(n2mu2/GannSwing — independent repo, does not touch 2Swing)

Faithful Python translation of the Pine v6 indicators:

  1. 💠 Gann Square Box MTF (Swing Daily mode → 1D + 1W boxes)
       • Pivots: ta.pivothigh/low(high/low, lb, lb) — bar is extreme of the
         2*lb+1 window around it.
       • Box = latest pivot-high/pivot-low pair: t1=min(t), t2=max(t),
         top=max(v), bot=min(v), dT=t2-t1, dP=top-bot.
       • Gann forward projection: the square repeats in time —
         ox = floor((now - t2)/dT) → current box [left, right] = [t2+ox*dT, +dT].
       • Fib price: bot + dP×[0.382, 0.5, 0.618]; fib time: left + dT×[0.382, 0.5, 0.618, 0.786].
       • Diagonals: rising (left,bot)→(right,top), falling (left,top)→(right,bot).
       • Box position: τ = (now-left)/dT (time), π = (close-bot)/dP (price).

  2. EMA Angle Matrix (user's f_angle):
       angle = atan(((e - e[1]) / e[1]) * 100) * 180/π  on D and W EMAs.
       Bullish fan = D a10 ≥ 15° AND D a20 > 0 AND D a50 > 0 (Pine color rule).

SWING SIGNALS (daily chart):
  🔺 GANN_BREAK   close crosses above the current 1D box top + bullish fan
  🎯 GANN_SPRING  right-upper quadrant: π ≥ 0.618, τ ≥ 0.618, close ≥ 61.8%
                  fib, bullish fan, tight 3-day range ≤ 1.14 (coiled spring)
  ⚡ GANN_DIAG    close crosses above the rising diagonal + bullish fan

Filters (2Swing-style): price ≥ ₹50 · 20d avg volume ≥ 100k · swing-scale box
5 ≤ dT ≤ 120 · box completed. Weekly context recorded (W fan, W box room).

RESEARCH: event-study on historical boxes — for every past completed box,
did price break the box TOP within the first forward cycle, and what were
+10/+20 session returns after the break (with/without bullish fan at break)?
"""

import json
import math
import re
import os
import sys
from datetime import datetime, timedelta, timezone

import numpy as np
import pandas as pd
import requests
import yfinance as yf

TV_WATCHLIST_NAME = os.environ.get("TV_WATCHLIST_NAME", "2Swing-Exp2")
TV_LIST_API = "https://www.tradingview.com/api/v1/symbols_list/"
RISK_PER_STOCK = int(os.environ.get("RISK_APPETITE", "5000"))

# ── Gann box settings (Pine defaults) ────────────────────────────────────────
LB_D = 90        # daily pivot lookback (Pine input 90)
LB_W = 45        # weekly adaptive lookback = lookback/2
FIB_PRICE = (0.382, 0.5, 0.618)
FIB_TIME = (0.382, 0.5, 0.618, 0.786)
MIN_DT, MAX_DT = 5, 120          # swing-scale box (sessions)
MIN_PRICE, MIN_VOL = 50.0, 100_000.0
SPRING_RANGE3_MAX = 1.14          # tight-coil condition for GANN_SPRING
FAN_A10_MIN = 15.0                # Pine: >= 15° = strong green
FAN_A20_MIN = 0.0                 # Pine: > 0° = green
FAN_A50_MIN = 0.0


# ── EMA angle (user's exact formula) ─────────────────────────────────────────
def ema_angle(e_now: float, e_prev: float) -> float:
    if not e_prev or e_prev <= 0.0 or not e_now:
        return 0.0
    pct = ((e_now - e_prev) / e_prev) * 100.0
    return round(math.degrees(math.atan(pct)), 1)


def ema_fan(close: pd.Series) -> dict:
    out = {"a10": 0.0, "a20": 0.0, "a50": 0.0, "a200": 0.0}
    if close is None or len(close) < 12:
        return out
    for span, key in ((10, "a10"), (20, "a20"), (50, "a50"), (200, "a200")):
        if len(close) < span + 1:
            continue
        e = close.ewm(span=span, adjust=False).mean()
        out[key] = ema_angle(float(e.iloc[-1]), float(e.iloc[-2]))
    return out


def fan_label(fan: dict) -> str:
    return f"{fan.get('a10', 0):.0f}°/{fan.get('a20', 0):.0f}°/{fan.get('a50', 0):.0f}°/{fan.get('a200', 0):.0f}°"


def is_bullish_fan(fan: dict) -> bool:
    return bool(fan.get("a10", 0.0) >= FAN_A10_MIN
                and fan.get("a20", 0.0) > FAN_A20_MIN
                and fan.get("a50", 0.0) > FAN_A50_MIN)


# ── Gann box ─────────────────────────────────────────────────────────────────
def pivots(series: pd.Series, lb: int):
    """ta.pivothigh/low equivalent: bar is the max/min of the 2*lb+1 window."""
    s = series.values
    n = len(s)
    if n < 2 * lb + 1:
        return [], []
    # rolling center max/min — boolean mask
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
    """Latest event confirmed by the current bar (idx <= n-1-lb)."""
    for idx, val in reversed(events):
        if idx <= n - 1 - lb:
            return idx, val
    return None


def build_box(ph, pl):
    """Box from a pivot pair (t1=min, t2=max, top=max, bot=min)."""
    (t_h, v_h), (t_l, v_l) = ph, pl
    t1, t2 = min(t_h, t_l), max(t_h, t_l)
    top, bot = max(v_h, v_l), min(v_h, v_l)
    return {"t1": t1, "t2": t2, "top": top, "bot": bot, "dT": t2 - t1, "dP": top - bot}


def project_box(box: dict, now: int):
    """Gann forward repetition: ox = floor((now - t2)/dT). Current cycle box."""
    dT = box["dT"]
    ox = (now - box["t2"]) // dT
    left = box["t2"] + ox * dT
    right = left + dT
    return {**box, "left": left, "right": right, "ox": ox}


def box_metrics(box, close_now, now):
    """τ (time 0..1), π (price 0..1), fib price/time levels, diagonals at now."""
    proj = project_box(box, now)
    dT, dP, bot = proj["dT"], proj["dP"], proj["bot"]
    tau = (now - proj["left"]) / dT if dT > 0 else 0.0
    pi = (close_now - bot) / dP if dP > 0 else 0.0
    fibs = {f"{round(f*100,1):g}%": bot + dP * f for f in FIB_PRICE}
    # rising diagonal value at 'now'
    diag_up = bot + dP * (now - proj["left"]) / dT if dT > 0 else bot
    diag_dn = proj["top"] - dP * (now - proj["left"]) / dT if dT > 0 else proj["top"]
    return {
        **proj,
        "tau": round(tau, 3),
        "pi": round(pi, 3),
        "fibs": {k: round(v, 2) for k, v in fibs.items()},
        "diag_up": round(diag_up, 2),
        "diag_dn": round(diag_dn, 2),
    }


def current_daily_box(df: pd.DataFrame, lb: int = LB_D):
    """Latest confirmed 1D box (as the indicator draws it at the last bar)."""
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


# ── Signals ──────────────────────────────────────────────────────────────────
def evaluate_symbol(symbol: str, df: pd.DataFrame, weekly: pd.DataFrame) -> dict:
    out = {"symbol": symbol, "signals": [], "metrics": {}}
    if df is None or len(df) < 2 * LB_D + 30:
        return out
    df = df.dropna(subset=["Close"])
    close = df["Close"]
    n = len(df)
    now = n - 1
    price = float(close.iloc[-1])
    avg_vol = float(df["Volume"].tail(20).mean())

    box = current_daily_box(df)
    fan = ema_fan(close)
    out["metrics"]["price"] = round(price, 2)
    out["metrics"]["avgVol"] = int(avg_vol)
    out["metrics"]["ema10"] = round(float(close.ewm(span=10, adjust=False).mean().iloc[-1]), 2)
    out["metrics"]["ema20"] = round(float(close.ewm(span=20, adjust=False).mean().iloc[-1]), 2)
    out["metrics"]["fan"] = fan
    out["metrics"]["fanBull"] = is_bullish_fan(fan)

    if box is None:
        return out
    m = box_metrics(box, price, now)
    out["metrics"]["box"] = m
    if not is_bullish_fan(fan):
        return out
    if price < MIN_PRICE or avg_vol < MIN_VOL:
        return out

    prev = float(close.iloc[-2])
    top, bot = m["top"], m["bot"]
    diag_up = m["diag_up"]
    r3 = float(df["High"].iloc[-3:].max()) / max(1e-9, float(df["Low"].iloc[-3:].min()))

    # 🔺 GANN_BREAK — crossed the current box top today
    if prev < top <= price:
        out["signals"].append({
            "type": "GANN_BREAK", "stars": "⭐⭐⭐", "top": round(top, 2),
            "tau": m["tau"], "pi": m["pi"], "fan": fan_label(fan),
        })
    # 🎯 GANN_SPRING — right-upper quadrant coiled spring (must still be INSIDE
    #    the box: π < 1.0 — π ≥ 1.0 means already broken above the top)
    if (0.618 <= m["pi"] < 1.0 and m["tau"] >= 0.618 and price >= m["fibs"]["61.8%"]
            and r3 <= SPRING_RANGE3_MAX):
        out["signals"].append({
            "type": "GANN_SPRING", "stars": "⭐⭐", "fib618": m["fibs"]["61.8%"],
            "tau": m["tau"], "pi": m["pi"], "r3": round(r3, 3), "fan": fan_label(fan),
        })
    # ⬆ EXTENDED — price already above the current box top (broke earlier in
    #    this cycle); flagged, not a fresh entry
    if m["pi"] >= 1.0:
        out["signals"].append({
            "type": "GANN_EXTENDED", "stars": "—", "top": round(top, 2),
            "tau": m["tau"], "pi": m["pi"], "fan": fan_label(fan),
        })

    # ⚡ GANN_DIAG — crossed above the rising diagonal today
    if float(diag_up) > 0 and prev < diag_up <= price:
        out["signals"].append({
            "type": "GANN_DIAG", "stars": "⭐", "diag_up": round(diag_up, 2),
            "tau": m["tau"], "pi": m["pi"], "fan": fan_label(fan),
        })

    # weekly context
    if weekly is not None and len(weekly) >= 12:
        w_fan = ema_fan(weekly["Close"])
        out["metrics"]["wFan"] = w_fan
        out["metrics"]["wFanBull"] = is_bullish_fan(w_fan)
        try:
            w_box = current_daily_box(weekly, LB_W)
            if w_box is not None and not (2 <= w_box["dT"] <= 90):
                w_box = None
            if w_box:
                wm = project_box(w_box, len(weekly) - 1)
                out["metrics"]["wBoxTop"] = round(wm["top"], 2)
                out["metrics"]["wRoom"] = round((wm["top"] - price) / price * 100.0, 1) if price else 0.0
        except Exception:
            pass
    return out


# ── Event study (research): do historical box tops get broken in the first
#    forward cycle, and what do +10/+20d returns look like after a break? ─────
def event_study(df: pd.DataFrame, lb: int = LB_D) -> dict:
    stats = {"boxes": 0, "breaks": 0, "with_fan": 0,
             "ret10_break": [], "ret20_break": [],
             "ret10_nobreak": [], "ret20_nobreak": []}
    if df is None or len(df) < 3 * lb + 40:
        return stats
    close = df["Close"]
    high = df["High"]
    low = df["Low"]
    n = len(df)
    hi, lo = pivots(high, lb)
    # alternating pivot sequence
    events = sorted(hi + lo, key=lambda x: x[0])
    # walk: find consecutive high-low or low-high pairs
    i = 0
    while i < len(events) - 1:
        idx_a, v_a = events[i]
        idx_b, v_b = events[i + 1]
        t1, t2 = min(idx_a, idx_b), max(idx_a, idx_b)
        if t2 + 2 * lb + 25 >= n:  # need the full forward cycle + horizon
            break
        if not (MIN_DT <= (t2 - t1) <= MAX_DT):
            i += 1
            continue
        top, bot = max(v_a, v_b), min(v_a, v_b)
        dP = top - bot
        if dP <= 0:
            i += 1
            continue
        stats["boxes"] += 1
        # first forward cycle window: (t2, t2 + dT]
        win_end = min(t2 + (t2 - t1), n - 1)
        seg = close.iloc[t2 + 1:win_end + 1]
        broke = bool((seg > top).any())
        if broke:
            k = int(np.argmax(seg.values > top)) + t2 + 1   # first break bar
            stats["breaks"] += 1
            # fan at break bar (hindsight angles; note in report)
            f = ema_fan(close.iloc[:k + 1])
            if is_bullish_fan(f):
                stats["with_fan"] += 1
            if k + 20 < n:
                stats["ret10_break"].append(float(close.iloc[k + 10] / close.iloc[k] - 1) * 100.0)
                stats["ret20_break"].append(float(close.iloc[k + 20] / close.iloc[k] - 1) * 100.0)
        else:
            if t2 + 20 < n:
                stats["ret10_nobreak"].append(float(close.iloc[t2 + 10] / close.iloc[t2] - 1) * 100.0)
                stats["ret20_nobreak"].append(float(close.iloc[t2 + 20] / close.iloc[t2] - 1) * 100.0)
        i += 1
    return stats


def _median(lst):
    return round(float(np.median(lst)), 2) if lst else None


def summarize_study(stats: dict) -> dict:
    return {
        "boxes": stats["boxes"],
        "breaks": stats["breaks"],
        "break_rate_pct": round(stats["breaks"] / stats["boxes"] * 100, 1) if stats["boxes"] else 0.0,
        "breaks_with_fan": stats["with_fan"],
        "median_ret10_after_break_pct": _median(stats["ret10_break"]),
        "median_ret20_after_break_pct": _median(stats["ret20_break"]),
        "median_ret10_no_break_pct": _median(stats["ret10_nobreak"]),
        "median_ret20_no_break_pct": _median(stats["ret20_nobreak"]),
    }


# ── Universe + data ──────────────────────────────────────────────────────────
def load_universe(path: str, cap: int = 350):
    syms = []
    try:
        with open(path, encoding="utf-8") as f:
            for line in f:
                s = line.strip().upper()
                if s and re.fullmatch(r"[A-Z0-9&-]+", s):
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


# ── TradingView push (ACCOUNT 1 ONLY — Account 2 stays 1Pre/2Swing) ──────────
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
        "###2Swing-Exp2 · Gann Box × EMA angle (research)",
    ]
    cur_section = None
    for sig, sym, caption in rows:
        if sig != cur_section:
            payload.append(f"###{sig}")
            cur_section = sig
        payload.append(f"###{caption}")
        payload.append(f"NSE:{sym}")
    try:
        lresp = session.get(TV_LIST_API + "custom/", timeout=20)
        if lresp.status_code != 200:
            print(f"⚠️ custom list fetch HTTP {lresp.status_code}: {lresp.text[:200]}")
            return
        lists = lresp.json()
        wl = next((x for x in lists if x.get("name") == TV_WATCHLIST_NAME), None)
        if wl:
            print(f"✅ {account['label']}: found watchlist '{TV_WATCHLIST_NAME}' (ID {wl['id']})")
        else:
            cresp = session.post(TV_LIST_API + "custom/", json={"name": TV_WATCHLIST_NAME, "symbols": []}, timeout=20)
            if cresp.status_code not in (200, 201, 204):
                print(f"⚠️ create watchlist HTTP {cresp.status_code}: {cresp.text[:200]}")
                return
            wl = cresp.json()
            print(f"➕ {account['label']}: created watchlist '{TV_WATCHLIST_NAME}' (ID {wl.get('id')})")
        base = f"{TV_LIST_API}custom/{wl['id']}/"
        resp = session.post(base + "replace/?unsafe=true", json=payload, timeout=30)
        ok = resp.status_code in (200, 201, 204)
        print(f"{'✅' if ok else '❌'} {account['label']}: updated '{TV_WATCHLIST_NAME}' (HTTP {resp.status_code})")
        if not ok:
            print(resp.text[:300])
    except Exception as exc:
        print(f"⚠️ TV push failed (non-fatal — results saved to gann_results.json): {exc}")


SIGNAL_ORDER = {"GANN_BREAK": 0, "GANN_SPRING": 1, "GANN_DIAG": 2}


def build_rows(results):
    rows = []
    for ev in results:
        m = ev["metrics"]
        sym = ev["symbol"]
        price = m["price"]
        ema20 = m.get("ema20") or price
        sl_price = ema20 if price > ema20 else round(price * 0.97, 2)
        sl_pts = max(1, math.ceil(abs(price - sl_price)))
        qty = max(10, int((RISK_PER_STOCK / sl_pts) // 10 * 10))
        t1 = round(price + 2 * sl_pts, 2)
        t2 = round(price + 3 * sl_pts, 2)
        for sg in ev["signals"]:
            if sg["type"] == "GANN_EXTENDED":
                continue
            caption = (
                f"{sg.get('stars','⭐')} {sg['type'].replace('GANN_','')} 🟢 BUY Q {qty} • "
                f"SL {sl_pts} • SL ₹ {int(sl_price)} • T1 ₹ {int(t1)} • T2 ₹ {int(t2)} • ₹ {int(price)} • "
                f"fan {sg['fan']} • τ {sg['tau']:.2f} π {sg['pi']:.2f}"
            )
            rows.append((sg["type"], sym, caption))
    rows.sort(key=lambda r: SIGNAL_ORDER.get(r[0], 9))
    return rows


def main() -> int:
    universe_file = os.environ.get("UNIVERSE_FILE", "/home/user/repos/Stocks/india/liquid_symbols.txt")
    cap = int(os.environ.get("UNIVERSE_CAP", "350"))
    symbols = load_universe(universe_file, cap)
    print(f"🎯 GannSwing research — universe {len(symbols)} liquid NSE names")
    tickers = [f"{s}.NS" for s in symbols]
    frames = download(tickers)
    print(f"📥 downloaded {len(frames)}/{len(symbols)}")

    results, study_all = [], {"boxes": 0, "breaks": 0, "with_fan": 0,
                              "ret10_break": [], "ret20_break": [],
                              "ret10_nobreak": [], "ret20_nobreak": []}
    for s in symbols:
        df = frames.get(f"{s}.NS")
        if df is None:
            continue
        weekly = df.resample("W-FRI").last().dropna(subset=["Close"])
        ev = evaluate_symbol(s, df, weekly)
        if ev["signals"]:
            results.append(ev)
        st = event_study(df)
        for k in study_all:
            if isinstance(study_all[k], list):
                study_all[k].extend(st[k])
            else:
                study_all[k] += st[k]

    results.sort(key=lambda x: (len(x["signals"]), x["metrics"].get("fan", {}).get("a10", 0)), reverse=True)

    payload = {
        "generatedAt": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "generatedAtIST": (datetime.now(timezone.utc) + timedelta(hours=5, minutes=30)).strftime("%d.%m.%y %I:%M %p IST"),
        "universeSize": len(symbols),
        "fetched": len(frames),
        "signalCount": len(results),
        "study": summarize_study(study_all),
        "signals": results,
    }
    with open("gann_results.json", "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2, ensure_ascii=False)
    print("📁 gann_results.json written")

    rows = build_rows(results)
    push_watchlist(rows)
    print(f"📺 TV '2Swing-Exp2': {len(rows)} rows (Account 1 only)")

    print("\n═══ EVENT STUDY (all historical boxes across the universe) ═══")
    print(json.dumps(payload["study"], indent=2))

    print(f"\n═══ TODAY'S SIGNALS: {len(results)} symbols ═══")
    for ev in results[:40]:
        m = ev["metrics"]
        tags = ",".join(sg["type"].split("_")[1] for sg in ev["signals"])
        extra = ""
        if "GANN_BREAK" in tags:
            b = next(sg for sg in ev["signals"] if sg["type"] == "GANN_BREAK")
            extra = f" top {b['top']}"
        print(f"  {ev['symbol']:12s} ₹{m['price']:9.2f} fan {fan_label(m['fan']):18s} [{tags}]{extra}"
              f" τ={m['box']['tau']:.2f} π={m['box']['pi']:.2f} wTop {m.get('wBoxTop', '—')}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
