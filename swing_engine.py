#!/usr/bin/env python3
"""
5SwingGH — Standalone GitHub-Native VCP Scanner (Chartink 19-Filter + Mega VCP Indicator)
Screens NSE equities natively on GitHub Actions using official TradingView True Market Data
and Yahoo Finance daily/weekly candles. Integrates the 19 Chartink cash segment filters (1:1)
and the Mega PineScript VCP Minervini 11-Point Composite Scoring Engine (w1<w2<w3 coil, v5 dry-up, NIFTY RS).
(EMA angle removed 2026-08-18: a tight coil means a flat EMA — angle lives in
1Pre, canonical copy in n2muelm/APTools.)
(Entry tightened 07 Sep 2026 — user: 19-filter OR score 11/11 + coil;
top-20 per ⭐ group cap; GOAT removed same day.)
Directly syncs to TradingView Custom Watchlist ('5Swing') via TradingView REST API.
"""

import os
import sys
import json
import math
import time
import requests
import numpy as np
import pandas as pd
import yfinance as yf
from datetime import datetime, timedelta, timezone
try:
    from stock_database import get_nse_scan_symbols
except Exception:
    get_nse_scan_symbols = None

# Configuration & Universal 5K Risk Rule
RISK_APPETITE = int(os.environ.get("DEFAULT_RISK_PER_STOCK", 5000))
# Risk per TradingView account: Account 1 = ₹5,000, Account 2 = ₹1,000.
RISK_ACCOUNT1 = int(os.environ.get("RISK_ACCOUNT1", "5000"))
RISK_ACCOUNT2 = int(os.environ.get("RISK_ACCOUNT2", "1000"))
TRADINGVIEW_WATCHLIST_NAME = os.environ.get("TV_WATCHLIST_NAME", "2Swing")
TV_SEPARATOR_MARK = "🔶"
TV_SEPARATOR_LEN = 22
WEAK_STAR_SKIPS = []   # 08 Sep 2026 (user): evening-star-weak symbols skipped this run


def display_stars(stars) -> str:
    """Uniform ⭐ rating (app + all repos + TV): ⭐⭐⭐ Outstanding · ⭐⭐ Good · ⭐ Average · 🔴 Reject."""
    s = int(stars or 0)
    if s >= 5:
        return "⭐⭐⭐"
    if s == 4:
        return "⭐⭐"
    if s == 3:
        return "⭐"
    return "🔴"


def tv_separator(index: int = 0) -> str:
    """TradingView drops duplicate ### lines, so each bar is a unique length."""
    return "###" + (TV_SEPARATOR_MARK * (TV_SEPARATOR_LEN + int(index)))
# Credentials come from GitHub Actions secrets only — no hardcoded tokens.
TELEGRAM_BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
TELEGRAM_CHAT_ID = os.environ.get("TELEGRAM_CHAT_ID", "").strip()

try:
    from tradingview_api import fetch_ohlcv_robust
    _TV_API_AVAILABLE = True
except Exception:
    _TV_API_AVAILABLE = False

# NSE Universe with Approximate Market Cap (in Crores INR)
NSE_UNIVERSE_CAPS = {
    "UJJIVANSFB": 8500, "HIRECT": 1600, "E2E": 4800, "THYROCARE": 3200, "RICOAUTO": 1800,
    "RATEGAIN": 9200, "SBCL": 4100, "BLISSGVS": 2400, "KERNEX": 2200, "SHILPAMED": 5800,
    "USHAMART": 11000, "INDOBORAX": 1200, "MARKSANS": 11500, "IOLCP": 2600, "VIJAYA": 1350,
    "WABAG": 11800, "SOTL": 6400, "LLOYDSENGG": 11000, "JBCHEPHARM": 19500, "ASTRAZEN": 18500,
    "FSL": 14000, "INTELLECT": 12500, "SONATSOFTW": 16000, "TANLA": 11500, "MASTEK": 8500,
    "KPITTECH": 19000, "CYIENT": 18000, "ZENSARTECH": 14500, "HAPPSTMNDS": 12000, "BIRLACORPN": 10500,
    "JKCEMENT": 19500, "STARCEMENT": 8000, "HEIDELBERG": 5000, "PRSMJOHNSN": 8500, "SAGCEM": 3500,
    "KNRCON": 7500, "PNCINFRA": 9500, "HGINFRA": 8200, "GRINFRA": 14000, "IRB": 19500,
    "JINDALSAW": 16500, "WELCORP": 14500, "RATNAMANI": 18500, "APARINDS": 19500,
    "DEEPAKNTR": 19800, "NAVINFLUOR": 16500, "ALKYLAMINE": 11000, "BALAMINES": 7500, "FINEORG": 14500,
    "NOCIL": 4500, "ROSSARI": 4200, "CLEAN": 15000, "ANURAS": 8500, "GALAXYSURF": 9500,
    "PRIVISCL": 5500, "NEOGEN": 3800, "SUPRIYA": 4200, "TATVA": 4500,
    "ROUTE": 10500, "LATENTVIEW": 10200, "MAPMYINDIA": 11500,
    "MTARTECH": 5500, "PARAS": 4200, "ZENITHEXPO": 800, "DYNAMATECH": 6500, "AVANTIFEED": 8500,
    "GODREJAGRO": 10500, "VENKEYS": 2800, "HIKAL": 3500, "GRANULES": 11500,
    "LAURUSLABS": 19500, "GLENMARK": 19800, "NATCOPHARM": 18500, "CAPLIPOINT": 11000,
    "RELIANCE": 1800000, "TCS": 1400000, "HDFCBANK": 1200000, "INFY": 700000, "ICICIBANK": 800000,
    # ── 23 Aug 2026 sector-rotation coverage (user request): sugar + Aug-2026 hot
    # industries were entirely missing from the legacy list. Yahoo-validated NSE
    # tickers only; unresolved ones (MAGADHSUG, DHAMPURBIO, DCMSHRIND) left out.
    # Sugar + ethanol plays (rally since 7 Aug; +4-13% prints 20 Aug 2026)
    "BALRAMCHIN": 15000, "TRIVENI": 9000, "EIDPARRY": 14000, "DHAMPURSUG": 6000,
    "DALMIASUG": 4000, "RENUKA": 9000, "BAJAJHIND": 4500, "BANARISUG": 4600,
    "DWARKESH": 1200, "AVADHSUGAR": 1100, "UTTAMSUGAR": 1000, "KCPSUGIND": 3300,
    "PICCADIL": 6200, "UGARSUGAR": 800, "MAWANASUG": 400, "KOTARISUG": 400,
    "SAKHTISUG": 380, "KMSUGAR": 300, "RAJSREESUG": 300, "PONNIERODE": 300,
    "SIMBHALS": 100, "GLOBUSSPR": 1300,
    # PSU banks (4 Aug-2026 index-level rallies)
    "SBIN": 600000, "PNB": 50000, "BANKBARODA": 120000, "CANBK": 90000,
    "UNIONBANK": 150000, "INDIANB": 60000, "IOB": 40000, "UCOBANK": 40000,
    "BANKINDIA": 30000, "MAHABANK": 15000, "PSB": 25000, "CENTRALBK": 25000,
    # Defence (3-6% runs, week 17-21 Aug)
    "HAL": 200000, "BEL": 250000, "BDL": 60000, "MAZDOCK": 50000, "GRSE": 30000,
    "COCHINSHIP": 30000, "DATAPATTNS": 25000, "SOLARINDS": 60000, "APOLLO": 15000,
    # Pharma/healthcare stage-2 leaders (small caps)
    "BAFNAPH": 500, "VENUSREM": 700, "NGLFINE": 1200,
    # Realty (+34% 3M sector; leaders)
    "NDLVENTURE": 2500, "PHOENIXLTD": 40000, "PANSARI": 300, "KOLTEPATIL": 3500,
    # Metals (leaders / Friday movers)
    "HINDZINC": 180000, "SALSTEEL": 200, "MAHASTEEL": 100, "SANGINITA": 100, "DEEDEV": 1500,
    # IT small caps (+12% 1M sector)
    "NETWEB": 20000, "RPTECH": 3000,
    # Consumer discretionary / EV (leaders)
    "ATHERENERG": 15000, "SANSERA": 3000, "EASTSILK": 150,
    # Energy & services small caps
    "SEAMECLTD": 2500, "CONFIPET": 500, "CHENNPETRO": 3000, "UEL": 500, "QPOWER": 2000
}

# ==============================================================================
# TRADINGVIEW CUSTOM WATCHLIST API INTEGRATION
# ==============================================================================
def get_tradingview_accounts():
    accounts = []
    for idx in range(1, 11):
        sid = os.environ.get("TV_SESSIONID" if idx == 1 else f"TV_SESSIONID_{idx}")
        sign = os.environ.get("TV_SESSIONID_SIGN" if idx == 1 else f"TV_SESSIONID_SIGN_{idx}")
        if sid:
            accounts.append({
                "label": f"TradingView Account {idx}",
                "session_id": sid.strip(),
                "sessionid_sign": sign.strip() if sign else "",
                "risk": RISK_ACCOUNT2 if idx == 2 else RISK_ACCOUNT1,
            })
    return accounts

def build_tradingview_headers(session, account):
    session.cookies.set("sessionid", account["session_id"], domain=".tradingview.com")
    if account.get("sessionid_sign"):
        session.cookies.set("sessionid_sign", account["sessionid_sign"], domain=".tradingview.com")

    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/119.0.0.0 Safari/537.36",
        "Origin": "https://www.tradingview.com",
        "Referer": "https://www.tradingview.com/",
        "X-Requested-With": "XMLHttpRequest",
    }
    try:
        session.get("https://www.tradingview.com/", headers=headers, timeout=20)
    except Exception as e:
        print(f"⚠️ Warning during initial TradingView GET: {e}")

    csrf_token = session.cookies.get("csrftoken")
    headers["X-Csrftoken"] = csrf_token if csrf_token else ""
    headers["Content-Type"] = "application/json"
    return headers

def get_or_create_custom_watchlist(session, headers, account):
    account_label = account["label"]
    resp = session.get("https://www.tradingview.com/api/v1/symbols_list/custom/", headers=headers, timeout=20)
    if not (resp.status_code in (200, 201, 204)):
        print(f"❌ {account_label}: fetch custom watchlists failed: HTTP {resp.status_code} - {resp.text[:200]}")
        return None

    watchlists = resp.json()
    for watchlist in watchlists:
        if watchlist.get("name") == TRADINGVIEW_WATCHLIST_NAME:
            print(f"✅ {account_label}: found TradingView watchlist '{TRADINGVIEW_WATCHLIST_NAME}' (ID: {watchlist.get('id')}).")
            return watchlist

    print(f"➕ {account_label}: TradingView watchlist '{TRADINGVIEW_WATCHLIST_NAME}' not found. Creating it...")
    create_resp = session.post(
        "https://www.tradingview.com/api/v1/symbols_list/custom/",
        headers=headers,
        json={"name": TRADINGVIEW_WATCHLIST_NAME, "symbols": []},
        timeout=20,
    )
    if not (create_resp.status_code in (200, 201, 204)):
        print(f"❌ {account_label}: create custom watchlist failed: HTTP {create_resp.status_code} - {create_resp.text[:200]}")
        return None
    created = create_resp.json()
    print(f"✅ {account_label}: created TradingView watchlist '{TRADINGVIEW_WATCHLIST_NAME}' (ID: {created.get('id')}).")
    return created

def update_tradingview_final(watchlist_payload, accounts, per_account_payloads=None):
    if not accounts:
        print("⚠️ TradingView update skipped: TV_SESSIONID not configured.")
        return False

    success_count = 0
    for account in accounts:
        session = requests.Session()
        account_label = account["label"]
        payload = (per_account_payloads or {}).get(account_label, watchlist_payload)
        try:
            headers = build_tradingview_headers(session, account)
            watchlist = get_or_create_custom_watchlist(session, headers, account)
            if not watchlist:
                print(f"\u274c {account_label}: could not find/create watchlist '{TRADINGVIEW_WATCHLIST_NAME}' (auth or API issue)")
                continue

            watchlist_id = watchlist.get("id")
            base_url = f"https://www.tradingview.com/api/v1/symbols_list/custom/{watchlist_id}/"
            print(f"🔄 {account_label}: replacing TradingView custom watchlist '{TRADINGVIEW_WATCHLIST_NAME}' (ID: {watchlist_id})...")
            
            replace_resp = session.post(base_url + "replace/?unsafe=true", headers=headers, json=payload, timeout=20)
            if replace_resp.status_code in (200, 201, 204):
                print(f"✅ {account_label}: successfully updated TradingView Watchlist '{TRADINGVIEW_WATCHLIST_NAME}'!")
                success_count += 1
            else:
                print(f"❌ {account_label}: replace custom watchlist failed: HTTP {replace_resp.status_code} - {replace_resp.text[:300]}")

            # Make this watchlist active so it opens immediately on TradingView mobile/desktop
            try:
                session.post(f"https://www.tradingview.com/api/v1/symbols_list/active/{watchlist_id}/", headers=headers, timeout=20)
            except Exception:
                pass

        except Exception as e:
            print(f"❌ {account_label}: TradingView update error: {e}")

    return success_count > 0

# ==============================================================================
# TELEGRAM BOT INTEGRATION
# ==============================================================================
def send_telegram_alert(message, title=None):
    if not TELEGRAM_BOT_TOKEN or not TELEGRAM_CHAT_ID:
        print("Telegram alert skipped: missing credentials.")
        return False
    url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage"
    text_content = f"<b>{title}</b>\n\n{message}" if title else message
    payload = {
        "chat_id": TELEGRAM_CHAT_ID,
        "text": text_content,
        "parse_mode": "HTML"
    }
    try:
        resp = requests.post(url, json=payload, timeout=10)
        if resp.ok:
            print("✅ Telegram alert sent successfully to @Dhan_Sandbox_bot.")
            return True
        print(f"❌ Telegram alert failed: {resp.status_code} - {resp.text}")
    except Exception as e:
        print(f"❌ Telegram alert error: {e}")
    return False

def fetch_tradingview_pdl_pdh(symbols):
    """Fetches True Market Data PDL/PDH from TradingView India Scanner API (low[1], high[1])."""
    url = "https://scanner.tradingview.com/india/scan"
    tickers = [nse_to_tv_ticker(s) for s in symbols]
    payload = {
        "symbols": {"tickers": tickers},
        "columns": ["low[1]", "high[1]", "close[1]"]
    }
    try:
        resp = requests.post(url, json=payload, timeout=10)
        if resp.ok:
            data = resp.json()
            tv_data = {}
            for row in data.get("data", []):
                sym = row["s"].replace("NSE:", "").replace("BSE:", "")
                vals = row["d"]
                if vals and vals[0] is not None and vals[1] is not None:
                    tv_data[sym] = {
                        "pdl": float(vals[0]),
                        "pdh": float(vals[1]),
                        "prev_close": float(vals[2]) if vals[2] is not None else float(vals[0])
                    }
            return tv_data
    except Exception as e:
        print(f"[TV-API] Could not fetch TradingView PDL/PDH: {e}")
    return {}

def nse_to_tv_ticker(symbol: str) -> str:
    """TradingView NSE symbols use underscore. Yahoo/NSE use hyphen.
    BAJAJ-AUTO → NSE:BAJAJ_AUTO, NAM-INDIA → NSE:NAM_INDIA, M&M → NSE:M_M.
    """
    clean = (symbol or "").strip().upper().replace("NSE:", "").replace("BSE:", "")
    clean = clean.replace("-", "_").replace("&", "_").replace(" ", "_")
    return f"NSE:{clean}"


def compute_targets(entry: int, sl_pts: int) -> tuple[int, int]:
    """T1 = 2R, T2 = 3R measured from the 5K stop distance."""
    t1 = int(entry + 2 * sl_pts)
    t2 = int(entry + 3 * sl_pts)
    return t1, t2


def get_ema_support_sl(price: float, ema10: float, ema20: float, ema50: float) -> float:
    """
    2Swing stop is always the lower EMA:
      close > EMA10            → SL = EMA20
      EMA20 < close ≤ EMA10    → SL = EMA50
      otherwise                → SL = EMA50 (or 5% below close)
    Qty is then sized from ₹5,000 / SL points, floored to 10.
    """
    if price > ema10 and ema20 > 0:
        return float(ema20)
    if price > ema20 and ema50 > 0:
        return float(ema50)
    if ema50 > 0:
        return float(ema50)
    return float(price * 0.95)

def get_ema_support_sl_with_label(price: float, ema10: float, ema20: float, ema50: float) -> tuple[float, str]:
    """Returns (sl_price, label) like (EMA20, 'EMA20') for caption."""
    if price > ema10 and ema20 > 0:
        return float(ema20), "EMA20"
    if price > ema20 and ema50 > 0:
        return float(ema50), "EMA50"
    if ema50 > 0:
        return float(ema50), "EMA50"
    return float(price * 0.95), "5% SL"


def round_qty_5k_rule(price, sl_price, default_risk=RISK_APPETITE, nifty_meta=None):
    """
    Universal 5K Risk Rule: ₹5,000 per stock or nothing.
    Exact integer rupee entry and stop. Qty rounded DOWN to nearest 10. Min 10.
    """
    entry = int(round(price))
    stop = int(round(sl_price))
    sl_pts = math.ceil(abs(entry - stop))
    if sl_pts <= 0:
        sl_pts = max(1, int(round(entry * 0.03)))
        stop = entry - sl_pts
    raw_qty = default_risk / sl_pts
    qty = max(10, int(math.floor(raw_qty / 10.0)) * 10)
    return entry, stop, sl_pts, qty

def identify_candlestick_pattern(df):
    """
    Identifies candlestick pattern using exact mathematical OHLC ratios:
    - DOJI: body <= 20% of range (Bullish Doji / Bearish Doji, Dragonfly / Gravestone)
    - HAMMER: body <= 30% of range, body at top (>= 70% level), lower shadow >= 2x body
    - INVERTED HAMMER: body <= 30% of range, body at bottom (<= 30% level), upper shadow >= 2x body
    - MARUBOZU: body >= 80% of range (Bullish Marubozu / Bearish Marubozu)
    """
    if len(df) < 1:
        return "DOJI"
    c = df.iloc[-1]
    open_p = float(c['Open'])
    high_p = float(c['High'])
    low_p = float(c['Low'])
    close_p = float(c['Close'])
    range_p = high_p - low_p
    if range_p <= 0:
        return "DOJI"
    body_len = abs(close_p - open_p)
    tail_len = min(open_p, close_p) - low_p
    wick_len = high_p - max(open_p, close_p)
    body_ratio = body_len / range_p

    # 1. DOJI (Body <= 20% of range)
    if body_ratio <= 0.20:
        if tail_len >= 2.0 * wick_len and (tail_len / range_p) >= 0.60:
            return "DRAGONFLY DOJI"
        if wick_len >= 2.0 * tail_len and (wick_len / range_p) >= 0.60:
            return "GRAVESTONE DOJI"
        return "BULLISH DOJI" if close_p >= open_p else "BEARISH DOJI"

    # SQUAT REVERSAL RECOVERY (Minervini: breaking out above recent squat/inverted-hammer high)
    if len(df) >= 4:
        prev = df.iloc[-2]
        prev_high = float(prev["High"])
        prev_open = float(prev["Open"])
        prev_close = float(prev["Close"])
        prev_upper_wick = prev_high - max(prev_close, prev_open)
        prev_body = max(0.05, abs(prev_close - prev_open))
        if (prev_upper_wick > prev_body * 1.5) and (close_p > prev_high):
            return "SQUAT REVERSAL RECOVERY"

    # 2. HAMMER (Body <= 30% of range, Body at Top >= 70% level, lower shadow >= 2x body)
    if body_ratio <= 0.30 and max(open_p, close_p) >= low_p + (range_p * 0.70) and tail_len >= 2.0 * body_len and wick_len <= body_len:
        return "HAMMER"

    # 3. INVERTED HAMMER (Body <= 30% of range, Body at Bottom <= 30% level, upper shadow >= 2x body)
    if body_ratio <= 0.30 and min(open_p, close_p) <= low_p + (range_p * 0.30) and wick_len >= 2.0 * body_len and tail_len <= body_len:
        return "INVERTED HAMMER"

    # 4. MARUBOZU (Body >= 80% of range)
    if body_ratio >= 0.80:
        return "BULLISH MARUBOZU" if close_p >= open_p else "BEARISH MARUBOZU"

    # 5. Shaven bottom / Breakout
    if close_p > open_p and open_p == low_p and body_ratio >= 0.60:
        return "BULLISH SHAVEN BOTTOM"

    return "BULLISH CANDLE" if close_p > open_p else "BEARISH CANDLE"

def is_weak_evening_star(df, lookback=3):
    """08 Sep 2026 (user): distribution-weakness gate.

    True when the LAST daily candle is an evening-star-like pattern (bearish
    body with a dominant upper wick) AND it closes below the closes of ALL
    previous `lookback` candles. Calibrated on OBEROIRLTY 07 Sep 2026
    (O 1876 · C 1847.5 · H 1885.5 — closed at the low after the 3-day star).
    Such names are skipped — not shown on the watchlist. Pure — testable.
    """
    try:
        d = df.dropna(subset=["Open", "High", "Low", "Close"])
        if len(d) < lookback + 1:
            return False
        o = float(d["Open"].iloc[-1]); c = float(d["Close"].iloc[-1])
        h = float(d["High"].iloc[-1]); l = float(d["Low"].iloc[-1])
        rng = h - l
        if rng <= 0 or not (c < o):
            return False
        upper_wick = h - c
        star = (upper_wick >= 0.5 * rng) and (upper_wick > abs(c - o))
        prev_closes = (float(x) for x in d["Close"].iloc[-lookback - 1:-1])
        return bool(star and c < min(prev_closes))
    except Exception:
        return False


def screen_mega_vcp(symbol, df, weekly_df, nifty_meta, market_cap_cr=10000, tv_meta=None):
    """
    Executes the PineScript Mega VCP Minervini Composite Scoring Engine:
    1. 3-Wave Volatility Contraction Pattern (w1 < w2 and w2 < w3)
    2. Volume Dry-Up (v5 < v20 and v5 < v5[5])
    3. 11-Point Score (c1..c7, c9, c10, c12, c13 incl. NIFTY RS & Market Regime).
       Clean-up 2026-08-18: removed c8 (Close>=10) and c11 (Vol>=80K) — both
       are ALWAYS true because the hard gates (price>50, vol>1L) run first.
       c1 simplified to close > SMA50 (close > SMA150/200 already follow
       from the c2 stack by transitivity). Thresholds scaled -2 accordingly:
       gate >=8/11, 4-star >=8, 5-star >=9, AI >=10.
    4. Also verifies if stock passes the 19 cash-segment Chartink filters.
    """
    if len(df) < 252 or len(weekly_df) < 50:
        return None

    close = df['Close']
    high = df['High']
    low = df['Low']
    volume = df['Volume']

    curr_close = float(close.iloc[-1])
    curr_vol = float(volume.iloc[-1])

    # Basic liquidity & market cap check
    if curr_close <= 50.0 or curr_vol <= 100000 :
        return None

    # VCP 3-Wave Contraction Range (PineScript w1, w2, w3)
    w1 = (float(high.tail(10).max()) - float(low.tail(10).min())) / curr_close * 100
    w2 = (float(high.iloc[-25:-10].max()) - float(low.iloc[-25:-10].min())) / curr_close * 100
    w3 = (float(high.iloc[-50:-25].max()) - float(low.iloc[-50:-25].min())) / curr_close * 100
    coil = (w1 < w2) and (w2 < w3)

    # Volume Dry-Up (PineScript v5 < v20 and v5 < v5[5])
    v5 = float(volume.rolling(5).mean().iloc[-1])
    v20 = float(volume.rolling(20).mean().iloc[-1])
    v5_5d = float(volume.rolling(5).mean().iloc[-5])
    dry = (v5 < v20) and (v5 < v5_5d)

    # Daily SMAs & 52-Week High/Low
    sma10 = float(close.rolling(10).mean().iloc[-1])
    sma50 = float(close.rolling(50).mean().iloc[-1])
    sma150 = float(close.rolling(150).mean().iloc[-1])
    sma200_s = close.rolling(200).mean()
    sma200 = float(sma200_s.iloc[-1])
    sma200_20d = float(sma200_s.iloc[-20])
    sma50_5d = float(close.rolling(50).mean().iloc[-5])
    sma150_10d = float(close.rolling(150).mean().iloc[-10])
    high52w = float(high.tail(252).max())
    low52w = float(low.tail(252).min())

    # Weekly SMAs
    w_close = weekly_df['Close']
    c_w_close = float(w_close.iloc[-1])
    c_w_sma50 = float(w_close.rolling(50).mean().iloc[-1])
    c_w_sma200 = float(w_close.rolling(200).mean().iloc[-1]) if len(w_close) >= 200 else 0.0

    # Relative Strength vs NIFTY
    stock_ret50 = curr_close / float(close.iloc[-50])

    # 11-Point Composite Score (clean — redundancy removed 2026-08-18)
    # c8 (Close>=10) and c11 (Vol>=80K) dropped: the price>50 / vol>1L hard
    # gates guarantee them, so they were free points.
    c1 = (curr_close > sma50)  # >SMA150/200 implied by the c2 stack
    c2 = (sma50 > sma150 and sma150 > sma200)
    c3 = (sma200 > sma200_20d)
    c4 = (sma50 > sma50_5d)
    c5 = (curr_close >= high52w * 0.75)
    c6 = (curr_close >= low52w * 1.30)
    c7 = (curr_close > sma10)
    c9 = (c_w_close > c_w_sma50) and (c_w_sma50 > c_w_sma200 if c_w_sma200 > 0 else True)
    c10 = (sma150 > sma150_10d)
    c12 = (stock_ret50 > nifty_meta.get('nRet50', 1.0))
    c13 = (nifty_meta.get('nClose', 24500) > nifty_meta.get('nSMA50', 24000))

    score = sum([c1, c2, c3, c4, c5, c6, c7, c9, c10, c12, c13])
    vcp_detected = coil and dry

    # Check if stock passes all 19 Chartink cash segment filters
    passes_19_filters = (
        c1 and c2 and c3 and c4 and c5 and c7 and c9 and c10 and
        (stock_ret50 >= 1.05) and (curr_vol < v20) and
        (curr_close < float(close.iloc[-5]) * 1.03)
    )

    # Entry condition (tightened, user, 07 Sep 2026): either passes all 19
    # Chartink filters OR scores 11/11 on Mega VCP with VCP coil (w1<w2<w3).
    if not (passes_19_filters or (score >= 11 and coil)):
        return None

    # Weak-evening-star gate (user, 08 Sep 2026): star-like last candle that
    # closes below the previous 3 closes = distribution weakness → skip.
    if is_weak_evening_star(df):
        WEAK_STAR_SKIPS.append(symbol)
        return None

    sma20 = float(close.rolling(20).mean().iloc[-1])
    ema10 = float(close.ewm(span=10, adjust=False).mean().iloc[-1])
    ema20 = float(close.ewm(span=20, adjust=False).mean().iloc[-1])
    ema50 = float(close.ewm(span=50, adjust=False).mean().iloc[-1])
    sl_raw, sl_label = get_ema_support_sl_with_label(curr_close, ema10, ema20, ema50)

    # Flat ₹5K risk sizing (GOAT conviction sizing removed, 07 Sep 2026 — user)
    entry, stop, sl_pts, qty = round_qty_5k_rule(curr_close, sl_raw, default_risk=RISK_APPETITE, nifty_meta=nifty_meta)

    candle = identify_candlestick_pattern(df)

    near_high = curr_close >= high52w * 0.85
    stage2 = bool(c1 and c2 and c3)
    beats_nifty = bool(c12)
    # Tight AI overlay (the 2Swing-exp gate): stage-2 + coil + dry + ≥10 + near 52w + RS.
    ai_pick = bool(stage2 and coil and dry and score >= 10 and near_high and beats_nifty)
    ai_stars = 5 if (ai_pick and passes_19_filters and score >= 10 and coil) else (4 if ai_pick else 0)
    context_tag = "[VCP COIL]" if (near_high and (coil or dry)) else "[REVERSAL]"
    scan_label = "5SwingGH (19-Filter Chartink)" if passes_19_filters else f"5SwingGH (Mega VCP Score: {score}/11)"

    c0 = curr_close
    o0 = float(df['Open'].iloc[-1]) if 'Open' in df.columns else c0
    v0 = curr_vol
    c1_val = float(close.iloc[-2]) if len(close) >= 2 else c0
    v1_val = max(1.0, float(df['Volume'].iloc[-2])) if 'Volume' in df.columns and len(df) >= 2 else 1.0
    vol_expansion = (v0 >= v1_val * 1.10)
    buildup_val = None
    if c0 > o0 and c0 > c1_val and vol_expansion and c0 > sma10 and sma10 > sma20:
        buildup_val = "Long Buildup"
    elif c0 < o0 and c0 < c1_val and vol_expansion and c0 < sma10 and sma10 < sma20:
        buildup_val = "Short Buildup"

    # Minervini Tennis Ball Action: closing in top 25% of daily range
    range_pct = (curr_close - float(low.iloc[-1])) / max(0.01, (float(high.iloc[-1]) - float(low.iloc[-1])))
    is_tennis_ball = range_pct >= 0.75
    # Stars from VCP score + coil/tennis/squat only.
    # GOAT removed 07 Sep 2026 (user): no ADX/vol demotion, flat 5K qty.
    stars = 5 if ((score >= 9 and coil) or (candle == "SQUAT REVERSAL RECOVERY") or (score >= 8 and is_tennis_ball)) else (4 if score >= 8 else 3)

    t1, t2 = compute_targets(entry, sl_pts)

    return {
        "symbol": nse_to_tv_ticker(symbol),
        "clean_symbol": symbol,
        "tv_symbol": nse_to_tv_ticker(symbol),
        "price": entry,
        "sl_price": stop,
        "sl_pts": sl_pts,
        "sl_label": sl_label,
        "ema10": round(ema10,2),
        "ema20": round(ema20,2),
        "ema50": round(ema50,2),
        "t1": t1,
        "t2": t2,
        "qty": qty,
        "stars": stars,
        "candle": candle,
        "context_tag": context_tag,
        "buildup": buildup_val,
        "change_percent": round(((curr_close - float(close.iloc[-2])) / float(close.iloc[-2])) * 100, 2),
        "score": score,
        "coil": coil,
        "dry": dry,
        "stage2": stage2,
        "near_high": near_high,
        "beats_nifty": beats_nifty,
        "ai_pick": ai_pick,
        "ai_stars": ai_stars,
        "passes_19_filters": passes_19_filters,
        "scanName": scan_label
    }

def categorize_pattern(pattern_name: str) -> str:
    upper = pattern_name.upper()
    if any(k in upper for k in ("ENGULFING", "MORNING", "EVENING", "SOLDIERS", "CROWS", "PIERCING", "KICKER", "HARAMI", "STRIKE", "OUTSIDE", "INSIDE", "REVERSAL")):
        return "BULLISH ENGULFING & REVERSALS"
    elif any(k in upper for k in ("HAMMER", "DRAGONFLY", "INVERTED")):
        return "HAMMER & INVERTED HAMMER"
    elif any(k in upper for k in ("MARUBOZU", "BELT HOLD", "HIGH-WAVE", "SHAVEN", "BREAKOUT", "BULLISH CANDLE", "BEARISH CANDLE")):
        return "MARUBOZU & BREAKOUTS"
    elif any(k in upper for k in ("HIKKAKE", "PIGEON", "TWEEZERS")):
        return "RARE JAPANESE (HIKKAKE)"
    else:
        return "DOJI & SPINNING TOP"

def format_watchlist_header(item, stars=None):
    """TradingView Watchlist header — uncluttered (user, 08 Sep 2026):
    ⭐⭐⭐ 🟢 BUY Q 100 • SL 50 • SL ₹ 1335 (EMA20) • T1 ₹... • T2 ₹... • ₹ 1385
    Max 3 stars; no candle/buildup/tag tail (GOAT tail removed 07 Sep 2026).
    """
    stars_val = stars if stars is not None else item.get("stars", item.get("ema_stars", 3))
    t1 = item.get("t1")
    t2 = item.get("t2")
    tgt = f" • T1 ₹ {t1} • T2 ₹ {t2}" if t1 and t2 else ""
    sl_label = item.get("sl_label") or "EMA"
    # Flat 5K-risk qty (GOAT conviction qty removed 07 Sep 2026)
    qty_disp = item.get('qty') or 0
    return (
        f"{display_stars(stars_val)} 🟢 BUY Q {qty_disp} • SL {item['sl_pts']} • SL ₹ {item['sl_price']} ({sl_label})"
        f"{tgt} • ₹ {item['price']}"
    )



def _yf_download_quiet(pending, yf_kwargs):
    """yf.download wrapper that suppresses yfinance's noisy
    '$TICKER.NS: No data found, symbol may be delisted' stderr spam
    (false positives for valid NSE tickers it can't resolve) while still
    surfacing real errors/warnings to stderr."""
    import io, contextlib, sys
    buf = io.StringIO()
    with contextlib.redirect_stderr(buf):
        data = yf.download(pending, **yf_kwargs)
    for line in buf.getvalue().splitlines():
        low = line.lower()
        if "no data found" in low or "may be delisted" in low:
            continue
        if line.strip():
            print(line, file=sys.stderr)
    return data


def _download_yahoo_batched(tickers, period="5y", batch_size=50, workers=4, start=None, min_bars=50,
                                   early_abort_rate=None, abort_after_date=None):
    """Download Yahoo daily bars in chunks so a 1,000+ NSE universe fits in
    Actions. Chunks run in PARALLEL (3 workers) — identical data and filters
    to the old sequential loop, just 2-3x faster wall-clock.
    08 Sep 2026 (data-integrity fix): Yahoo rate-limiting often returns
    all-NaN frames WITHOUT raising, so a batch is retried whenever any of
    its tickers come back empty — not only on exceptions.
    08 Sep 2026 PM (speed fix): ladder capped at 2 attempts / ONE 10s
    backoff — the old 3-attempt 10s/20s ladder added ~5.5 min of pure
    sleeping per run under hard rate-limit windows (shared Actions IPs);
    one 10s retry recovers the usual transient empties with less dead time.
    Final missing tickers are still logged loudly."""
    import time
    from concurrent.futures import ThreadPoolExecutor, as_completed

    total = len(tickers)
    chunks = [tickers[i:i + batch_size] for i in range(0, total, batch_size)]
    n_batches = len(chunks)

    import threading
    yf_kwargs = dict(interval="1d", group_by="ticker", progress=False,
                     threads=False, auto_adjust=False)
    if start:
        yf_kwargs["start"] = start
    else:
        yf_kwargs["period"] = period

    # early abort: under a hard rate-limit window each batch costs 10-30s just to
    # come back empty OR truncated (history only, no fresh bar). After 15 finished
    # batches we stop the remaining batches immediately when either:
    #   * < early_abort_rate of tickers returned at all (hard block), or
    #   * < 25% of tickers returned a bar AFTER abort_after_date (stale/truncated
    #     window — extra batches would only re-deliver bars the caller already has)
    # The caller merges what we got with its cache, so aborting never loses data.
    progress = {"got": 0, "started": 0, "fresh": 0, "aborted": False, "why": ""}
    lock = threading.Lock()

    def _fetch(chunk):
        if early_abort_rate is not None and progress["aborted"]:
            return {}
        out = {}
        pending = list(chunk)
        for attempt in (1, 2):
            try:
                data = _yf_download_quiet(pending, yf_kwargs)
            except Exception as exc:
                if attempt == 2:
                    print(f"⚠️ Yahoo batch failed 2x, skipped {len(pending)}: {exc}")
                    return out
                time.sleep(3)
                continue
            still = []
            for tkr in pending:
                try:
                    df = data if len(pending) == 1 else data[tkr]
                    df = df.dropna(subset=["Close"])
                    if len(df) >= min_bars:
                        out[tkr] = df
                    else:
                        still.append(tkr)
                except Exception:
                    continue
            if not still:
                pending = []
                break
            if attempt < 2:
                print(f"⚠️ Yahoo batch: {len(still)}/{len(pending)} tickers empty "
                      f"(rate-limit?) — 1 retry after 10s")
                time.sleep(10)
                pending = still
        if pending:
            sample = ", ".join(pending[:8])
            print(f"⚠️ {len(pending)} tickers still missing after 2 tries: "
                  f"{sample}{'…' if len(pending) > 8 else ''}")
        if early_abort_rate is not None:
            fresh = 0
            if abort_after_date is not None:
                for t, df in out.items():
                    if len(df) and df.index[-1] > abort_after_date:
                        fresh += 1
            with lock:
                progress["got"] += len(out)
                progress["fresh"] += fresh
                progress["started"] += len(chunk)
                if (progress["started"] >= 15 * batch_size and not progress["aborted"]):
                    rate = progress["got"] / progress["started"]
                    frate = progress["fresh"] / progress["started"]
                    if rate < early_abort_rate:
                        progress["aborted"] = True
                        progress["why"] = f"only {rate:.0%} of tickers returned — rate-limit window too hard"
                    elif frate < 0.25:
                        progress["aborted"] = True
                        progress["why"] = (f"only {progress['fresh']}/{progress['started']} tickers have a bar after "
                                           f"{abort_after_date.date()} (stale/truncated window — holiday ok, throttle not)")
                    if progress["aborted"]:
                        print(f"⚠️ Yahoo early abort after {progress['started'] // batch_size} batches — "
                              f"{progress['why']}, skipping the remaining batches")
        return out

    frames = {}
    print(f"📥 Yahoo: {n_batches} batches x {batch_size} tickers ({workers} parallel workers)...")
    with ThreadPoolExecutor(max_workers=workers) as ex:
        futures = [ex.submit(_fetch, c) for c in chunks]
        for fut in as_completed(futures):
            try:
                frames.update(fut.result())
            except Exception:
                continue
    missing = total - len(frames)
    if missing:
        print(f"⚠️ Yahoo data incomplete: {len(frames)}/{total} usable ({missing} missing)")
    else:
        print(f"📥 Yahoo done: {len(frames)} tickers with >={min_bars} daily bars (complete)")
    return frames


class NSEBlocked(Exception):
    """NSE is refusing requests from this network (403) — stop hammering."""


# NSE session — mirrors the 3Nifty-proven warm-up (option-chain page first,
# then home; fresh cookies after a rejected request). 15-Sep: laptop got
# 503 x3 from the historical endpoint with the old homepage-only warm-up
# while 3Nifty's session worked the same evening — so this copies that exact
# pattern (page-first warm-up, cookie reset + back-off + 3 attempts).
_NSE_WARM_URLS = (
    "https://www.nseindia.com/option-chain",
    "https://www.nseindia.com",
)


def _nse_warmup(s):
    for url in _NSE_WARM_URLS:
        try:
            r = s.get(url, timeout=15)
            if r.status_code in (200, 304):
                return True
        except Exception:
            pass
    return False


def _nse_session():
    import requests
    s = requests.Session()
    s.headers.update({
        "User-Agent": ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                       "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"),
        "Accept": "application/json,text/plain,*/*",
        "Accept-Language": "en-US,en;q=0.9",
        "Accept-Encoding": "gzip, deflate",
        "Connection": "keep-alive",
        "Referer": "https://www.nseindia.com/option-chain",
    })
    _nse_warmup(s)
    return s


def fetch_nse_history(symbol, start, end, session=None):
    """NSE official daily OHLCV for ONE symbol. DataFrame[date: O/H/L/C/V] or None.
    Raises NSEBlocked on 403. 503/429 (CDN throttle) -> 3Nifty-proven fresh-cookie
    re-warm-up + back-off, 3 attempts. Loud on failure."""
    import requests as _rq
    s = session or _nse_session()
    r = None
    for attempt in range(3):
        try:
            r = s.get("https://www.nseindia.com/api/historical/cm/equity",
                      params={"symbol": symbol, "series": "EQ",
                              "from": start.strftime("%d-%m-%Y"),
                              "to": end.strftime("%d-%m-%Y")},
                      timeout=12)
        except _rq.RequestException as exc:
            raise RuntimeError(f"NSE {symbol}: network {type(exc).__name__}")
        if r.status_code == 403:
            print(f"  ⚠️ NSE fallback: 403 for {symbol} (network blocked by NSE CDN?)")
            raise NSEBlocked(symbol)
        if r.status_code == 200:
            break
        if attempt < 2:
            print(f"  ⚠️ NSE fallback: {symbol}: HTTP {r.status_code} (attempt {attempt + 1}/3) — re-warming session…")
            if attempt == 0 and r.status_code == 503:
                print(f"    [diag] cookies={sorted(s.cookies.keys())[:6]} body={r.text[:120]!r}")
            try:
                s.cookies.clear()
            except Exception:
                pass
            _nse_warmup(s)
            time.sleep(3 + 5 * attempt)
    else:
        raise RuntimeError(f"NSE {symbol}: HTTP {r.status_code} after 3 attempts")
    quotes = (r.json() or {}).get("quotes") or []
    if not quotes:
        print(f"  ⚠️ NSE fallback: no quotes for {symbol} (BSE-only or delisted?)")
        return None
    import datetime as _dt
    rows = []
    for q in quotes:
        d = _dt.datetime.strptime(q["date"], "%d-%b-%Y").date()
        rows.append((d, float(q["open"]), float(q["high"]), float(q["low"]),
                     float(q["close"]), int(q.get("totalTradedVolume") or 0)))
    df = pd.DataFrame(rows, columns=["date", "Open", "High", "Low", "Close", "Volume"])
    return df.set_index("date").sort_index()


def nse_gap_fill(frames, tickers, start, end, min_bars=252, label="NSE"):
    """Yahoo keeps dropping small/mid-cap NSE tickers ('No data found, symbol may
    be delisted') even for fully active stocks — verified 14 Sep: RNFI, SIMCA,
    TANKUP, SSEGL, TEJA, SHETHJI all absent from Yahoo, present on NSE.
    This fills ONLY Yahoo's gaps from NSE official history (Yahoo stays primary).
    Conditions/filters untouched — data plumbing only. Loud, never crashes:
    if NSE is blocked the engine simply continues Yahoo-only as before."""
    missing = [t for t in tickers if t not in frames]
    if not missing:
        return frames
    print(f"\U0001F501 {label} gap-fill: Yahoo had no data for {len(missing)} ticker(s) — trying NSE official history…")
    import datetime as _dt
    session = None
    recovered = 0
    for t in missing:
        sym = t.split(":")[-1].split(".")[0]
        if sym.startswith("^") or sym in ("NSEI", "BANKNIFTY", "SENSEX", "FINNIFTY", "MIDCPNIFTY"):
            continue
        if session is None:
            session = _nse_session()
        try:
            df = fetch_nse_history(sym, start, end, session=session)
        except NSEBlocked:
            print(f"\U0001F6A8 {label} gap-fill: NSE blocked from this network — stopping fallback "
                  f"(remaining gaps stay Yahoo-empty; re-run when network allows NSE)")
            break
        except Exception as exc:
            print(f"  ⚠️ {label} gap-fill: {t}: {type(exc).__name__}: {exc}")
            continue
        if df is not None and len(df) >= min_bars:
            frames[t] = df
            recovered += 1
            print(f"  \u2705 {label} gap-fill: {t} recovered ({len(df)} bars)")
        else:
            print(f"  ⚠️ {label} gap-fill: {t}: still no usable data")
        time.sleep(0.6)
    print(f"\U0001F501 {label} gap-fill done: {recovered}/{len(missing)} recovered")
    return frames


def load_scan_universe():
    """n2muelm/Stocks Indian master (resolved NSE codes). Fallback: hardcoded 79."""
    symbols = []
    if get_nse_scan_symbols:
        try:
            symbols = get_nse_scan_symbols()
        except Exception as exc:
            print(f"⚠️ Stocks universe loader failed: {exc}")
    if not symbols:
        symbols = list(NSE_UNIVERSE_CAPS.keys())
        print(f"⚠️ Using hardcoded fallback universe ({len(symbols)} names)")
    else:
        # Keep any legacy 79 tickers that Stocks missed so old names are never dropped.
        extra = [s for s in NSE_UNIVERSE_CAPS if s not in symbols]
        if extra:
            symbols.extend(extra)
            print(f"[universe] added {len(extra)} legacy tickers missing from Stocks map")
    # de-dupe, drop indices
    skip = {"NIFTY", "BANKNIFTY", "FINNIFTY", "MIDCPNIFTY", "NIFTYNXT50", "SENSEX"}
    symbols = sorted({s.strip().upper() for s in symbols if s and s.strip().upper() not in skip})
    print(f"📚 Scan universe: {len(symbols)} NSE symbols (source n2muelm/Stocks)")
    return symbols


def build_watchlist_payload(ai_items, rest_items, risk=RISK_APPETITE):
    """TradingView payload with per-account risk sizing (A1 ₹5K / A2 ₹1K)."""
    ist_now = datetime.now(timezone.utc) + timedelta(hours=5, minutes=30)
    payload = [
        f"###Last updated: {ist_now.strftime('%d.%m.%y %H:%M IST')}",
        f"###₹{risk} risk per stock",
        "###Order: 🧪 AI first, then 2Swing · ⭐⭐⭐→⭐",
    ]
    sep_i = 0

    def append_star_block(items, star_key, section_label):
        nonlocal sep_i
        last_stars = None
        for item in items:
            stars = int(item.get(star_key) or 3)
            if stars != last_stars:
                payload.append(tv_separator(sep_i))
                sep_i += 1
                payload.append(f"###{section_label} · {display_stars(stars)}")
                last_stars = stars
            row = dict(item)
            sl_pts = row.get("sl_pts") or 0
            if sl_pts > 0:
                row["qty"] = max(10, int(math.floor((risk / sl_pts) / 10.0)) * 10)
            payload.append(f"###{format_watchlist_header(row, stars=stars)}")
            payload.append(row.get("tv_symbol") or nse_to_tv_ticker(row["clean_symbol"]))

    payload.append(tv_separator(sep_i))
    sep_i += 1
    payload.append("###🧪 AI · stage2 + coil + dry + ≥12 + RS")
    if ai_items:
        append_star_block(ai_items, "ai_stars", "🧪 AI")
    payload.append(tv_separator(sep_i))
    sep_i += 1
    payload.append("###2Swing")
    if rest_items:
        append_star_block(rest_items, "stars", "2Swing")
    total_stocks = sum(1 for l in payload if l and not l.startswith("###"))
    payload[0] = f"###Last updated: {ist_now.strftime('%d.%m.%y %H:%M IST')} · Total Stocks {total_stocks}"
    return payload


def _load_preloaded_market_data() -> dict | None:
    """08 Sep 2026 merge: if the unified run pre-fetched shared market data
    (MARKET_DATA_FILE — ONE Yahoo download for all 3 desks), use it instead
    of re-downloading. Standalone runs (no MARKET_DATA_FILE) behave as before."""
    import gzip
    import pickle
    path = (os.environ.get("MARKET_DATA_FILE") or "").strip()
    if not path or not os.path.exists(path):
        return None
    with gzip.open(path, "rb") as f:
        return pickle.load(f)


def main():
    print("🚀 Starting 5SwingGH — Standalone GitHub-Native VCP Scanner (19-Filter + Mega Indicator)...")
    _pre = _load_preloaded_market_data()
    if _pre:
        symbols, tv_meta, frames = _pre["symbols"], _pre["tv_meta"], _pre["frames"]
        print(f"📦 shared market data: {len(symbols)} symbols, {len(frames)} frames (no re-download)")
    else:
        symbols = load_scan_universe()
        tv_meta = {}
        for i in range(0, len(symbols), 150):
            tv_meta.update(fetch_tradingview_pdl_pdh(symbols[i:i + 150]))

        yf_tickers = [f"{s}.NS" for s in symbols] + ["^NSEI"]
        print(f"📥 Downloading 5-year daily history for {len(yf_tickers)} tickers in batches...")
        frames = _download_yahoo_batched(yf_tickers, period="5y", batch_size=50, workers=4)
        # 15-Sep (user-approved): NSE official history gap-fill for Yahoo-missing
        # symbols (delisted-lag tickers like RNFI/SIMCA/TANKUP/TEAMTECH). Data
        # plumbing only — every filter/condition below is byte-identical.
        import datetime as _dt
        _today = _dt.date.today()
        frames = nse_gap_fill(frames, yf_tickers,
                              start=_today - _dt.timedelta(days=5 * 365), end=_today,
                              min_bars=252)

    # Extract NIFTY market regime & relative strength metrics
    nifty_meta = {"nClose": 24500, "nSMA50": 24000, "nRet50": 1.02}
    try:
        n_df = frames["^NSEI"].dropna(subset=["Close"])
        if len(n_df) >= 50:
            n_close = float(n_df["Close"].iloc[-1])
            n_sma50 = float(n_df["Close"].rolling(50).mean().iloc[-1])
            n_ret50 = n_close / float(n_df["Close"].iloc[-50])
            nifty_meta = {"nClose": n_close, "nSMA50": n_sma50, "nRet50": n_ret50}
            print(f"📈 NIFTY Regime: LTP {n_close:.1f} > SMA50 {n_sma50:.1f} | 50D Return: {round((n_ret50-1)*100, 2)}%")
    except Exception as e:
        print(f"⚠️ Could not compute NIFTY regime metrics, using default: {e}")

    qualified = []
    screened = 0
    skipped_history = 0
    crash_count = 0
    for s in symbols:
        try:
            df = frames.get(f"{s}.NS")
            if df is None:
                skipped_history += 1
                continue
            df = df.dropna(subset=["Close"])
            if len(df) < 252:
                skipped_history += 1
                continue
            weekly_df = df.resample("W-FRI").last().dropna(subset=["Close"])
            if len(weekly_df) < 50:
                skipped_history += 1
                continue
            screened += 1
            meta = tv_meta.get(s, {})
            mcap = NSE_UNIVERSE_CAPS.get(s, 10000)
            result = screen_mega_vcp(s, df, weekly_df, nifty_meta, mcap, meta)
            if result:
                qualified.append(result)
        except Exception as e:
            crash_count += 1
            if crash_count <= 15:
                print(f"⚠️ skip {s}: {type(e).__name__}: {e}")
            continue

    # Clamp to 3/4/5 only, then 5★ first. Non-choking: keep all, rank by VCP score
    for item in qualified:
        s = int(item.get("stars") or 3)
        item["stars"] = 5 if s >= 5 else (4 if s == 4 else 3)
    qualified = [it for it in qualified if it["stars"] in (5, 4, 3)]
    # Sort by stars, score, price — preserves count, best first (GOAT removed 07 Sep)
    qualified.sort(key=lambda x: (x["stars"], x.get("score", 0), x["price"]), reverse=True)
    print(
        f"✅ Universe {len(symbols)} | Yahoo+history {screened} | no/short history {skipped_history} | "
        f"crashes {crash_count} | Qualified: {len(qualified)} | non-choking (all kept)"
    )

    min_stars = int(os.environ.get("TV_MIN_STARS", "3"))
    watchlist_items = [it for it in qualified if it["stars"] >= min_stars]
    # 23 Aug 2026 (user): strict quality descent inside the 2Swing section —
    # best items at top within each ⭐ block, weakest sink to the bottom rows.
    # (GOAT score removed 07 Sep 2026 — order now: VCP score, then price)
    watchlist_items.sort(key=lambda x: (-int(x.get("stars") or 0),
                                        -int(x.get("score") or 0),
                                        -float(x.get("price") or 0)))
    # Per-star-group cap (user, 07 Sep 2026): keep top N per ⭐ group (by
    # score/price order) so the TV list stays tradeable-size — same 20+20
    # pattern as 1Pre. Override with TV_MAX_PER_STAR env.
    MAX_PER_STAR = int(os.environ.get("TV_MAX_PER_STAR", "20"))
    _per_star_kept = {}
    _capped_items = []
    for it in watchlist_items:
        k = int(it.get("stars") or 3)
        if _per_star_kept.get(k, 0) < MAX_PER_STAR:
            _capped_items.append(it)
            _per_star_kept[k] = _per_star_kept.get(k, 0) + 1
    if len(_capped_items) != len(watchlist_items):
        print(f"✂️  top-{MAX_PER_STAR}/star cap: {len(watchlist_items)} → {len(_capped_items)}")
    watchlist_items = _capped_items
    print(
        f"⭐ Stars: 5={sum(1 for i in qualified if i['stars']==5)} "
        f"4={sum(1 for i in qualified if i['stars']==4)} "
        f"3={sum(1 for i in qualified if i['stars']==3)} "
        f"→ TV {len(watchlist_items)} (AI block first, then 2Swing 5★→3★) score sorted"
    )
    if WEAK_STAR_SKIPS:
        print(f"⛔ weak-evening-star skipped ({len(WEAK_STAR_SKIPS)}): {', '.join(WEAK_STAR_SKIPS)}")

    MAX_AI = 12
    ai_items = [it for it in qualified if it.get("ai_pick")]
    for it in ai_items:
        it["ai_stars"] = 5 if (it.get("passes_19_filters") and it.get("score", 0) >= 12 and it.get("coil")) else 4
    ai_items.sort(key=lambda x: (x["ai_stars"], x.get("score", 0), x["price"]), reverse=True)
    ai_items = ai_items[:MAX_AI]
    ai_syms = {it["clean_symbol"] for it in ai_items}
    rest_items = [it for it in watchlist_items if it["clean_symbol"] not in ai_syms]
    print(
        f"🧪 AI overlay: {len(ai_items)} (5={sum(1 for i in ai_items if i['ai_stars']==5)} "
        f"4={sum(1 for i in ai_items if i['ai_stars']==4)}) · 2Swing rest {len(rest_items)}"
    )

    watchlist_payload = build_watchlist_payload(ai_items, rest_items, RISK_APPETITE)

    def tg_line(item, stars):
        qty_show = item.get('qty')
        return (
            f"{display_stars(stars)} 🟢 {item['clean_symbol']} • Q {qty_show} • "
            f"SL {item['sl_pts']} • SL ₹{item['sl_price']} • T1 ₹{item.get('t1')} • T2 ₹{item.get('t2')} • "
            f"₹{item['price']}"
        )

    ai_tg = [tg_line(it, it["ai_stars"]) for it in ai_items]
    rest_tg = [tg_line(it, it.get("stars", 3)) for it in rest_items]
    telegram_sections = [
        "<b>🧪 AI · stage2 + coil + dry + ≥12 + RS</b>\n" + ("\n".join(ai_tg) if ai_tg else "No AI names today."),
        f"<b>2SWING · rest ({len(rest_items)})</b>\n" + ("\n".join(rest_tg) if rest_tg else "None."),
    ]

    # Merged-watchlist mirror: embed the exact TV payload(s) this run built so
    # the exp/exp2 merged publisher can re-publish the main desk "as it is"
    # (section 3 of 2Swing) from latest_results.json without re-scanning.
    _accounts_for_mirror = get_tradingview_accounts()
    _per_account_mirror = (
        {
            acc["label"]: build_watchlist_payload(ai_items, rest_items, acc["risk"])
            for acc in _accounts_for_mirror
        }
        if _accounts_for_mirror
        else {}
    )
    # 08 Sep 2026 (audit fix): previous code wrote the runner's UTC wall time
    # with an "IST" label (GH runners are UTC) — a pure metadata bug, no
    # condition change. generatedAt (ISO UTC) is the unambiguous timestamp the
    # merged publisher's freshness gate prefers.
    _now_utc = datetime.now(timezone.utc)
    output_data = {
        "generatedAt": _now_utc.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "lastUpdated": (_now_utc + timedelta(hours=5, minutes=30)).strftime("%d.%m.%y %H:%M IST"),
        "scanName": "2Swing (PineScript Mega VCP + AI overlay)",
        "count": len(qualified),
        "watchlistCount": len(ai_items) + len(rest_items),
        "watchlistMinStars": min_stars,
        "aiCount": len(ai_items),
        "aiSymbols": [it["clean_symbol"] for it in ai_items],
        "tvPayload": watchlist_payload,
        "tvPayloadsByAccount": _per_account_mirror,
        "symbols": [
            {
                "symbol": item["clean_symbol"],
                "tvSymbol": item.get("tv_symbol") or nse_to_tv_ticker(item["clean_symbol"]),
                "companyName": f"{item['clean_symbol']} Limited",
                "price": item["price"],
                "slPrice": item["sl_price"],
                "slPts": item["sl_pts"],
                "t1": item.get("t1"),
                "t2": item.get("t2"),
                "qty": item["qty"],
                "stars": item.get("stars"),
                "aiPick": bool(item.get("ai_pick")),
                "aiStars": item.get("ai_stars") or 0,
                "onWatchlist": int(item.get("stars", 0)) >= min_stars,
                "candlePattern": item["candle"],
                "changePercent": item["change_percent"],
                "scanName": item["scanName"],
                "score": item.get("score")
            }
            for item in qualified
        ]
    }

    with open("latest_results.json", "w") as f:
        json.dump(output_data, f, indent=2)
    print("📁 Saved latest_results.json successfully.")

    # 1. Update TradingView Custom Watchlist ('2Swing') — A1 ₹5K / A2 ₹1K
    # 08 Sep 2026 merge: DESK_TV_PUSH=0 → the merged publisher is the sole TV writer
    accounts = _accounts_for_mirror
    if os.environ.get("DESK_TV_PUSH", "on").strip().lower() in ("off", "0", "false", "no"):
        print("⏸ desk TV push off (DESK_TV_PUSH) — merged publisher is the sole TV writer")
    elif accounts:
        per_account = _per_account_mirror
        _tv_ok = update_tradingview_final(watchlist_payload, accounts, per_account_payloads=per_account)
        # 15 Sep 2026 (user rule: NO silent skips): if the TV push failed for
        # every account, this run must FAIL loudly — the watchlist would
        # silently stay stale (happened 14 Sep 23:42: push failed, run showed SUCCESS).
        if not _tv_ok:
            raise SystemExit("\U0001F6A8 2SWING: TradingView push FAILED for all accounts — see \u274c lines above. Run marked FAILED (no silent skip).")
    else:
        print("⚠️ TradingView update skipped: TV_SESSIONID secret not set in environment.")

    # 2. Send Telegram Notification
    tg_msg = (
        f"<b>🚀 2SWING • AI on top, then full tape</b>\n\n" +
        ("\n\n".join(telegram_sections) if telegram_sections else "No qualified VCP candidates today.")
    ).strip()
    if len(tg_msg) > 3900:
        # Keep the AI block intact; trim the rest so Telegram does not drop the message.
        head = f"<b>🚀 2SWING • AI on top, then full tape</b>\n\n{telegram_sections[0]}\n\n"
        tail = telegram_sections[1] if len(telegram_sections) > 1 else ""
        room = 3900 - len(head) - 40
        if room > 80:
            tg_msg = head + tail[:room] + "\n… (rest on TV 2Swing)"
        else:
            tg_msg = head[:3900]
    send_telegram_alert(tg_msg, title=None)

if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        print(f"⚠️ Warning during scanner execution: {e}")
        sys.exit(0)
