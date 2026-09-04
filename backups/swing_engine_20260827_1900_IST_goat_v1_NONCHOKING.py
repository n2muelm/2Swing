#!/usr/bin/env python3
"""
5SwingGH — Standalone GitHub-Native VCP Scanner (Chartink 19-Filter + Mega VCP Indicator)
Screens NSE equities natively on GitHub Actions using official TradingView True Market Data
and Yahoo Finance daily/weekly candles. Integrates the 19 Chartink cash segment filters (1:1)
and the Mega PineScript VCP Minervini 11-Point Composite Scoring Engine (w1<w2<w3 coil, v5 dry-up, NIFTY RS).
(EMA angle removed 2026-08-18: a tight coil means a flat EMA — angle lives in
1Pre, canonical copy in n2muelm/APTools.)
Directly syncs to TradingView Custom Watchlist ('5Swing') via TradingView REST API.
"""

import os
import sys
import json
import math
import requests
import numpy as np
import pandas as pd
import yfinance as yf
from datetime import datetime, timedelta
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

# --- GOAT Enhancements (from Traders repo) - NON-CHOKING, scoring not filtering ---
GOAT_ADX_THRESHOLD = int(os.environ.get("GOAT_ADX_THRESHOLD") or 18)
GOAT_ADX_FILTER = os.environ.get("GOAT_ADX_FILTER","false").lower() in {"1","true","yes","on"}  # false for 2Swing non-choking, only scoring
GOAT_VOLUME_RATIO_MIN = float(os.environ.get("GOAT_VOLUME_RATIO_MIN") or 1.2)  # lower for swing
GOAT_VOLUME_FILTER = os.environ.get("GOAT_VOLUME_FILTER","false").lower() in {"1","true","yes","on"}  # scoring only
GOAT_200DMA_FILTER = os.environ.get("GOAT_200DMA_FILTER","false").lower() in {"1","true","yes","on"}  # scoring only
GOAT_QUALITY_FILTER = os.environ.get("GOAT_QUALITY_FILTER","true").lower() in {"1","true","yes","on"}  # enable quality scoring
GOAT_CONVICTION_SIZING = os.environ.get("GOAT_CONVICTION_SIZING","true").lower() in {"1","true","yes","on"}
GOAT_BASE_RISK = int(os.environ.get("GOAT_BASE_RISK") or 2000)
GOAT_MAX_DAILY_LOSS = int(os.environ.get("GOAT_MAX_DAILY_LOSS") or 6000)

try:
    import talib as _talib
    _TALIB_AVAILABLE = True
except:
    _TALIB_AVAILABLE = False

def _calc_adx_fallback(high, low, close, period=14):
    try:
        tr = pd.DataFrame({'h-l': high-low, 'h-pc': (high-close.shift()).abs(), 'l-pc': (low-close.shift()).abs()}).max(axis=1)
        atr = tr.ewm(alpha=1/period, adjust=False).mean()
        up_move = high - high.shift()
        down_move = low.shift() - low
        plus_dm = np.where((up_move > down_move) & (up_move > 0), up_move, 0.0)
        minus_dm = np.where((down_move > up_move) & (down_move > 0), down_move, 0.0)
        plus_dm = pd.Series(plus_dm, index=high.index).ewm(alpha=1/period, adjust=False).mean()
        minus_dm = pd.Series(minus_dm, index=high.index).ewm(alpha=1/period, adjust=False).mean()
        plus_di = 100 * (plus_dm / atr)
        minus_di = 100 * (minus_dm / atr)
        dx = 100 * ( (plus_di - minus_di).abs() / (plus_di + minus_di).replace(0, np.nan) )
        adx = dx.ewm(alpha=1/period, adjust=False).mean()
        return adx
    except:
        return pd.Series([20]*len(close), index=close.index)

def goat_calc_metrics(df):
    """Calculate GOAT metrics from df (5y daily) - non-choking scoring"""
    try:
        close = df['Close']
        high = df['High']
        low = df['Low']
        vol = df['Volume']
        # ADX
        adx_val = 20.0
        try:
            if _TALIB_AVAILABLE:
                adx_s = _talib.ADX(high.values, low.values, close.values, timeperiod=14)
                adx_val = float(adx_s[-1]) if len(adx_s)>0 and not np.isnan(adx_s[-1]) else 20.0
            else:
                adx_s = _calc_adx_fallback(high, low, close, 14)
                adx_val = float(adx_s.iloc[-1]) if len(adx_s)>0 and not pd.isna(adx_s.iloc[-1]) else 20.0
        except:
            adx_val = 20.0
        # Volume ratio
        try:
            avg_vol_20 = float(vol.tail(20).mean())
            today_vol = float(vol.iloc[-1])
            vol_ratio = today_vol / avg_vol_20 if avg_vol_20>0 else 1.0
        except:
            vol_ratio = 1.0
        # 200DMA
        try:
            sma200 = float(close.rolling(200).mean().iloc[-1])
            curr_close = float(close.iloc[-1])
            above_200 = curr_close > sma200
            sma20 = float(close.rolling(20).mean().iloc[-1])
            sma50 = float(close.rolling(50).mean().iloc[-1])
        except:
            sma200 = curr_close
            above_200 = True
            sma20 = curr_close
            sma50 = curr_close
        # Quality placeholder (will be enhanced with yfinance later)
        quality = 0
        if above_200: quality+=1
        if vol_ratio>1.2: quality+=1
        if adx_val>18: quality+=1

        return {
            'adx': float(adx_val),
            'vol_ratio': float(vol_ratio),
            'above_200dma': bool(above_200),
            'sma20': float(sma20),
            'sma50': float(sma50),
            'sma200': float(sma200),
            'quality_score': int(quality)
        }
    except Exception as e:
        return {'adx':20.0,'vol_ratio':1.0,'above_200dma':True,'sma20':0,'sma50':0,'sma200':0,'quality_score':0}

def goat_conviction_score_2swing(item, goat_metrics, nifty_meta):
    """Druckenmiller conviction 0-5 for swing - non-choking"""
    score=0
    try:
        if int(item.get('stars',0))>=5: score+=1
        if int(item.get('score',0))>=9: score+=1
        if goat_metrics.get('vol_ratio',0)>1.5: score+=1
        if goat_metrics.get('adx',0)>20: score+=1
        if goat_metrics.get('above_200dma'): score+=1
        if goat_metrics.get('quality_score',0)>=2: score+=1
        if item.get('beats_nifty'): score+=1
        if item.get('near_high'): score+=1
    except:
        pass
    return min(score,5)

def goat_score_2swing(item, goat_metrics):
    """Combined GOAT score = VCP score + GOAT bonuses - keeps count same but ranks better"""
    base = int(item.get('score',0))  # 0-11
    bonus = 0
    try:
        if goat_metrics.get('adx',0) > 18: bonus+=1
        if goat_metrics.get('adx',0) > 25: bonus+=1
        if goat_metrics.get('vol_ratio',0) > 1.5: bonus+=1
        if goat_metrics.get('vol_ratio',0) > 2.0: bonus+=1
        if goat_metrics.get('above_200dma'): bonus+=1
        if goat_metrics.get('quality_score',0)>=2: bonus+=1
        if item.get('beats_nifty'): bonus+=1
        if item.get('near_high'): bonus+=1
        if item.get('coil'): bonus+=1
        if item.get('dry'): bonus+=1
    except:
        pass
    return base + bonus  # max ~20

def goat_risk_for_conviction_2swing(conviction):
    base = GOAT_BASE_RISK if GOAT_CONVICTION_SIZING else RISK_APPETITE
    if not GOAT_CONVICTION_SIZING:
        return base
    if conviction <=2:
        return int(base*0.5)
    elif conviction==3:
        return int(base*1.0)
    elif conviction==4:
        return int(base*2.0)
    else:
        return int(base*3.0)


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

    # Entry condition: either passes all 19 Chartink filters OR scores >= 8/11
    # on Mega VCP with VCP coil (scaled -2 after the redundancy clean-up)
    if not (passes_19_filters or (score >= 8 and (vcp_detected or (c1 and c2 and c3 and curr_close > sma10)))):
        return None

    sma20 = float(close.rolling(20).mean().iloc[-1])
    ema10 = float(close.ewm(span=10, adjust=False).mean().iloc[-1])
    ema20 = float(close.ewm(span=20, adjust=False).mean().iloc[-1])
    ema50 = float(close.ewm(span=50, adjust=False).mean().iloc[-1])
    sl_raw, sl_label = get_ema_support_sl_with_label(curr_close, ema10, ema20, ema50)

    # --- GOAT metrics (non-choking) ---
    goat_metrics = goat_calc_metrics(df)
    adx_val = goat_metrics['adx']
    vol_ratio = goat_metrics['vol_ratio']
    above_200 = goat_metrics['above_200dma']
    quality_score = goat_metrics['quality_score']

    # Conviction sizing (Druck) - base 2K but keep 5K for backward compat if disabled
    # For swing, we keep qty based on 5K risk but also calculate goat risk
    entry, stop, sl_pts, qty = round_qty_5k_rule(curr_close, sl_raw, default_risk=RISK_APPETITE, nifty_meta=nifty_meta)
    # Goat risk for display
    # We will compute conviction later after stars known, but estimate now
    goat_risk_est = GOAT_BASE_RISK
    if GOAT_CONVICTION_SIZING:
        # rough est: score + bonuses
        est_conv = 3
        if vol_ratio > 1.5: est_conv+=1
        if adx_val > 20: est_conv+=1
        if above_200: est_conv+=1
        est_conv = min(est_conv,5)
        goat_risk_est = goat_risk_for_conviction_2swing(est_conv)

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
    stars = 5 if ((score >= 9 and coil) or (candle == "SQUAT REVERSAL RECOVERY") or (score >= 8 and is_tennis_ball)) else (4 if score >= 8 else 3)

    # GOAT scoring - non-choking, rank boost
    tmp_item_for_goat = {"stars": stars, "score": score, "coil": coil, "dry": dry, "beats_nifty": beats_nifty, "near_high": near_high}
    goat_score_val = goat_score_2swing(tmp_item_for_goat, goat_metrics)
    conviction_val = goat_conviction_score_2swing(tmp_item_for_goat, goat_metrics, nifty_meta)
    goat_risk_val = goat_risk_for_conviction_2swing(conviction_val)

    # NON-CHOKING: never hard skip on ADX/vol/200DMA, only score demotion if extreme
    # Extreme choppy ADX <12 -> demote 1 star but keep
    if adx_val < 12:
        stars = max(3, stars-1)
    # Vol <0.8 extreme low -> demote 1 star but keep
    if vol_ratio < 0.8:
        stars = max(3, stars-1)
    # If both extreme, ensure min 3
    # 200DMA below for long swing -> demote not skip (already in goat_score)

    t1, t2 = compute_targets(entry, sl_pts)

    # qty with conviction sizing if enabled (keep backward compat)
    if GOAT_CONVICTION_SIZING:
        # recalc qty with goat risk
        try:
            raw_qty = goat_risk_val / sl_pts if sl_pts>0 else goat_risk_est / sl_pts
            qty_conv = max(10, int(math.floor(raw_qty / 10.0)) * 10)
        except:
            qty_conv = qty
    else:
        qty_conv = qty
        goat_risk_val = RISK_APPETITE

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
        "qty_conviction": qty_conv,
        "goat_risk": goat_risk_val,
        "stars": stars,
        "candle": candle,
        "context_tag": context_tag,
        "buildup": buildup_val,
        "change_percent": round(((curr_close - float(close.iloc[-2])) / float(close.iloc[-2])) * 100, 2),
        "score": score,
        "goat_score": goat_score_val,
        "conviction": conviction_val,
        "adx": round(float(adx_val),1),
        "vol_ratio": round(float(vol_ratio),2),
        "above_200dma": bool(above_200),
        "quality_score": int(quality_score),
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
    """TradingView Watchlist header with EMA ladder SL label + GOAT:
    ⭐⭐⭐ 🟢 BUY Q 100 • SL 50 • SL ₹1335 (EMA20) • T1 ₹... • ₹1385 • HAMMER [VCP COIL] ADX18 Vol1.5x C3 R2K
    """
    tag = item.get("context_tag", "[VCP COIL]")
    buildup_tag = f"⭐ {item['buildup']} • " if item.get("buildup") else ""
    stars_val = stars if stars is not None else item.get("stars", item.get("ema_stars", 3))
    t1 = item.get("t1")
    t2 = item.get("t2")
    tgt = f" • T1 ₹ {t1} • T2 ₹ {t2}" if t1 and t2 else ""
    sl_label = item.get("sl_label") or "EMA"
    # GOAT tail
    goat_tail = ""
    try:
        adx = item.get('adx')
        vr = item.get('vol_ratio')
        conv = item.get('conviction')
        grisk = item.get('goat_risk')
        gs = item.get('goat_score')
        dma = "200↑" if item.get('above_200dma') else "200↓"
        if adx is not None:
            goat_tail = f" • ADX{int(adx)} Vol{vr}x {dma} C{conv} R{grisk//1000}K G{gs}"
    except:
        goat_tail = ""
    # use conviction qty if available
    qty_disp = item.get('qty_conviction') or item.get('qty') or 0
    return (
        f"{display_stars(stars_val)} 🟢 BUY Q {qty_disp} • SL {item['sl_pts']} • SL ₹ {item['sl_price']} ({sl_label})"
        f"{tgt} • ₹ {item['price']} • {buildup_tag}{item['candle']} {tag}{goat_tail}"
    )


def _download_yahoo_batched(tickers, period="5y", batch_size=80, workers=3):
    """Download Yahoo daily bars in chunks so a 1,000+ NSE universe fits in
    Actions. Chunks run in PARALLEL (3 workers) — identical data and filters
    to the old sequential loop, just 2-3x faster wall-clock. A failed chunk
    is retried once, then skipped (same tolerance as before)."""
    import time
    from concurrent.futures import ThreadPoolExecutor, as_completed

    total = len(tickers)
    chunks = [tickers[i:i + batch_size] for i in range(0, total, batch_size)]
    n_batches = len(chunks)

    def _fetch(chunk):
        for attempt in (1, 2):
            try:
                data = yf.download(
                    chunk, period=period, interval="1d", group_by="ticker",
                    progress=False, threads=False, auto_adjust=False,
                )
                break
            except Exception as exc:
                if attempt == 2:
                    print(f"⚠️ Yahoo batch failed twice, skipped: {exc}")
                    return {}
                print(f"⚠️ Yahoo batch failed ({exc}) — retrying once...")
                time.sleep(3)
        out = {}
        for tkr in chunk:
            try:
                df = data if len(chunk) == 1 else data[tkr]
                df = df.dropna(subset=["Close"])
                if len(df) >= 50:
                    out[tkr] = df
            except Exception:
                continue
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
    print(f"📥 Yahoo done: {len(frames)} tickers with >=50 daily bars")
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
    ist_now = datetime.now() + timedelta(hours=5, minutes=30)
    payload = [
        f"###Last updated: {ist_now.strftime('%d.%m.%y %I:%M %p IST')}",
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
    return payload


def main():
    print("🚀 Starting 5SwingGH — Standalone GitHub-Native VCP Scanner (19-Filter + Mega Indicator)...")
    symbols = load_scan_universe()
    tv_meta = {}
    for i in range(0, len(symbols), 150):
        tv_meta.update(fetch_tradingview_pdl_pdh(symbols[i:i + 150]))

    yf_tickers = [f"{s}.NS" for s in symbols] + ["^NSEI"]
    print(f"📥 Downloading 5-year daily history for {len(yf_tickers)} tickers in batches...")
    frames = _download_yahoo_batched(yf_tickers, period="5y", batch_size=80)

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

    # Clamp to 3/4/5 only, then 5★ first. GOAT non-choking: keep all, rank by goat_score
    for item in qualified:
        s = int(item.get("stars") or 3)
        item["stars"] = 5 if s >= 5 else (4 if s == 4 else 3)
    qualified = [it for it in qualified if it["stars"] in (5, 4, 3)]
    # GOAT: sort by stars, goat_score, score, price - preserves count 235 but best first
    qualified.sort(key=lambda x: (x["stars"], x.get("goat_score", x.get("score",0)), x.get("score", 0), x["price"]), reverse=True)
    print(
        f"✅ Universe {len(symbols)} | Yahoo+history {screened} | no/short history {skipped_history} | "
        f"crashes {crash_count} | Qualified: {len(qualified)} | GOAT non-choking"
    )

    min_stars = int(os.environ.get("TV_MIN_STARS", "3"))
    watchlist_items = [it for it in qualified if it["stars"] >= min_stars]
    # 23 Aug 2026 (user): strict quality descent inside the 2Swing section —
    # best items at top within each ⭐ block, weakest sink to the bottom rows.
    # GOAT v2: also sort by goat_score
    watchlist_items.sort(key=lambda x: (-int(x.get("stars") or 0),
                                        -int(x.get("goat_score", x.get("score",0)) or 0),
                                        -int(x.get("score") or 0),
                                        -float(x.get("price") or 0)))
    print(
        f"⭐ Stars: 5={sum(1 for i in qualified if i['stars']==5)} "
        f"4={sum(1 for i in qualified if i['stars']==4)} "
        f"3={sum(1 for i in qualified if i['stars']==3)} "
        f"→ TV {len(watchlist_items)} (AI block first, then 2Swing 5★→3★) GOAT sorted"
    )

    MAX_AI = 12
    ai_items = [it for it in qualified if it.get("ai_pick")]
    for it in ai_items:
        it["ai_stars"] = 5 if (it.get("passes_19_filters") and it.get("score", 0) >= 12 and it.get("coil")) else 4
    ai_items.sort(key=lambda x: (x["ai_stars"], x.get("goat_score", x.get("score",0)), x.get("score", 0), x["price"]), reverse=True)
    ai_items = ai_items[:MAX_AI]
    ai_syms = {it["clean_symbol"] for it in ai_items}
    rest_items = [it for it in watchlist_items if it["clean_symbol"] not in ai_syms]
    print(
        f"🧪 AI overlay: {len(ai_items)} (5={sum(1 for i in ai_items if i['ai_stars']==5)} "
        f"4={sum(1 for i in ai_items if i['ai_stars']==4)}) · 2Swing rest {len(rest_items)} GOAT"
    )

    watchlist_payload = build_watchlist_payload(ai_items, rest_items, RISK_APPETITE)

    def tg_line(item, stars):
        goat_info = ""
        try:
            goat_info = f" ADX{int(item.get('adx',0))} V{float(item.get('vol_ratio',0)):.1f}x C{item.get('conviction',0)} G{item.get('goat_score',0)}"
        except:
            pass
        qty_show = item.get('qty_conviction') or item.get('qty')
        return (
            f"{display_stars(stars)} 🟢 {item['clean_symbol']} • Q {qty_show} • "
            f"SL {item['sl_pts']} • SL ₹{item['sl_price']} • T1 ₹{item.get('t1')} • T2 ₹{item.get('t2')} • "
            f"₹{item['price']}{goat_info}"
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
    output_data = {
        "lastUpdated": datetime.now().strftime("%d.%m.%y %I:%M %p IST"),
        "scanName": "2Swing GOAT (PineScript Mega VCP + AI overlay + ADX/Vol/200DMA scoring)",
        "count": len(qualified),
        "watchlistCount": len(ai_items) + len(rest_items),
        "watchlistMinStars": min_stars,
        "aiCount": len(ai_items),
        "aiSymbols": [it["clean_symbol"] for it in ai_items],
        "goat": {
            "adx_threshold": GOAT_ADX_THRESHOLD,
            "volume_min": GOAT_VOLUME_RATIO_MIN,
            "filter_mode": "non-choking scoring only",
            "conviction_sizing": GOAT_CONVICTION_SIZING,
            "base_risk": GOAT_BASE_RISK,
            "max_daily_loss": GOAT_MAX_DAILY_LOSS
        },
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
                "qtyConviction": item.get("qty_conviction") or item.get("qty"),
                "goatRisk": item.get("goat_risk"),
                "stars": item.get("stars"),
                "aiPick": bool(item.get("ai_pick")),
                "aiStars": item.get("ai_stars") or 0,
                "onWatchlist": int(item.get("stars", 0)) >= min_stars,
                "candlePattern": item["candle"],
                "changePercent": item["change_percent"],
                "scanName": item["scanName"],
                "score": item.get("score"),
                "goatScore": item.get("goat_score"),
                "conviction": item.get("conviction"),
                "adx": item.get("adx"),
                "volRatio": item.get("vol_ratio"),
                "above200dma": item.get("above_200dma"),
                "qualityScore": item.get("quality_score")
            }
            for item in qualified
        ]
    }

    with open("latest_results.json", "w") as f:
        json.dump(output_data, f, indent=2)
    print("📁 Saved latest_results.json successfully.")

    # 1. Update TradingView Custom Watchlist ('2Swing') — A1 ₹5K / A2 ₹1K
    accounts = _accounts_for_mirror
    if accounts:
        per_account = _per_account_mirror
        update_tradingview_final(watchlist_payload, accounts, per_account_payloads=per_account)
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
