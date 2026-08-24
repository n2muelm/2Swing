#!/usr/bin/env python3
"""
5SwingGH — Standalone GitHub-Native VCP Scanner (Chartink 19-Filter + Mega VCP Indicator)
Screens NSE equities natively on GitHub Actions using official TradingView True Market Data
and Yahoo Finance daily/weekly candles. Integrates the 19 Chartink cash segment filters (1:1)
and the Mega PineScript VCP Minervini 11-Point Composite Scoring Engine (w1<w2<w3 coil, v5 dry-up, NIFTY RS).
(EMA angle removed 2026-08-18: a tight coil means a flat EMA — angle lives in
1Pre, canonical copy in n2muelm/APTools.)
EXP BRANCH (2Swing-Exp): EMA angle FAN ranking re-added as a ranking/badge
layer only (score & thresholds untouched) — steep fan picks
(EMA10≥40° & EMA20≥30° & EMA50>0° & EMA200>0°, JohnXWick style) are pushed
to a dedicated TradingView watchlist '2Swing-Exp', preferred-first.
Directly syncs to TradingView Custom Watchlist ('2Swing-Exp') via TradingView REST API.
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
    from ema_angle_rating import calc_ema_angle
except Exception:
    calc_ema_angle = None
try:
    from stock_database import get_nse_scan_symbols, get_indian_industry_map
except Exception:
    get_nse_scan_symbols = None
    get_indian_industry_map = None

# Configuration & Universal 5K Risk Rule
RISK_APPETITE = int(os.environ.get("DEFAULT_RISK_PER_STOCK", 5000))
# Risk per TradingView account: Account 1 = ₹5,000, Account 2 = ₹1,000.
RISK_ACCOUNT1 = int(os.environ.get("RISK_ACCOUNT1", "5000"))
RISK_ACCOUNT2 = int(os.environ.get("RISK_ACCOUNT2", "1000"))
TRADINGVIEW_WATCHLIST_NAME = os.environ.get("TV_WATCHLIST_NAME", "2Swing-Exp")
TV_SEPARATOR_MARK = "🔶"
TV_SEPARATOR_LEN = 22


def display_stars(stars) -> str:
    """Uniform ⭐ rating (app + all repos + TV): ⭐⭐⭐ Outstanding · ⭐⭐ Good · ⭐ Average · 🔴 Reject."""
    st = int(stars or 0)
    if st >= 5:
        return "⭐⭐⭐"
    if st == 4:
        return "⭐⭐"
    if st == 3:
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
TV_ACCOUNTS_ONLY = [int(x) for x in os.environ.get("TV_ACCOUNTS_ONLY", "").split(",") if x.strip().isdigit()]


def get_tradingview_accounts():
    accounts = []
    for idx in range(1, 11):
        if TV_ACCOUNTS_ONLY and idx not in TV_ACCOUNTS_ONLY:
            continue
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
        # TradingView's replace API rejects BOTH duplicated tickers AND
        # duplicated NOTE lines (HTTP 422 duplicated_symbols — verified via
        # probe). Keep first occurrence of every symbol; make repeated notes
        # unique with a trailing counter.
        seen_syms = set()
        seen_notes = {}
        deduped = []
        for line in payload:
            line = str(line)
            if line.startswith("###"):
                base = line
                n = seen_notes.get(base, 0)
                if n:
                    line = f"{base} #{n}"
                seen_notes[base] = n + 1
                deduped.append(line)
                continue
            if line in seen_syms:
                continue
            seen_syms.add(line)
            deduped.append(line)
        payload = deduped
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


# ---------------------------------------------------------------------------
# EXP STRATEGY v2: RS + EMA + EMA ANGLE (user-specified combination).
#  1. EMA        — bullish stack: Close > EMA10 > EMA20 > EMA50 > EMA200
#  2. EMA ANGLE  — user's Pine f_angle() rule: D10 >= 15° AND D20 > 0° AND D50 > 0°
#  3. RS         — relative strength: 50-session return > NIFTY 50-session return
#                  (rs_wins = 1M/3M/6M/12M windows beaten, used for ranking)
#  ALL THREE must pass for a name to reach the 2Swing-Exp watchlist.
# ---------------------------------------------------------------------------
TRIO_A10_MIN = 15.0   # Pine strong-green threshold (angle >= 15°)
TRIO_A10_MAX = 30.0   # v3: angle cap — steep but NOT vertical (climactic names)
TRIO_A20_MIN = 0.0    # Pine: > 0° = sloping up
TRIO_A50_MIN = 0.0    # Pine: > 0° = sloping up
MAX_EMA10_EXT_PCT = 5.0   # v3 timing gate: close <= EMA10 * 1.05 (never >5% above)
RS_RATING_MIN = 70        # v3: percentile RS rating floor (0-99, IBD-style)
RS_TIER_EXCELLENT = 80    # v3: rating >= 80 → ⭐⭐⭐ else ⭐⭐
RS_WINDOWS = (("1m", 21), ("3m", 63), ("6m", 126), ("12m", 252))


def is_angle_ok(fan: dict) -> bool:
    """EMA-angle leg of the trio (Pine color rule)."""
    return bool(
        TRIO_A10_MIN <= fan.get("a10", 0.0) <= TRIO_A10_MAX
        and fan.get("a20", 0.0) > TRIO_A20_MIN
        and fan.get("a50", 0.0) > TRIO_A50_MIN
    )


def rs_score(close: pd.Series, nifty_windows: dict):
    """IBD-style weighted relative strength vs NIFTY (%, windows from
    window_returns). None when 12M unavailable."""
    if close is None or len(close) < 253:
        return None
    s, wsum = 0.0, 0.0
    for key, days, w in (("1m", 21, 0.4), ("3m", 63, 0.2), ("6m", 126, 0.2), ("12m", 252, 0.2)):
        n = nifty_windows.get(key)
        if n is None:
            continue
        r = (float(close.iloc[-1]) / float(close.iloc[-days]) - 1.0) * 100.0
        s += w * (r - n)
        wsum += w
    return round(s / wsum, 2) if wsum else None


def percentile_rank(sorted_values: list, value: float) -> int:
    """0-99 percentile of value inside the sorted universe."""
    if not sorted_values:
        return 0
    import bisect
    return round(bisect.bisect_left(sorted_values, value) / len(sorted_values) * 100.0)


def rs_stars_display(rating) -> str:
    if rating is None:
        return "⭐"
    return "⭐⭐⭐" if rating >= RS_TIER_EXCELLENT else ("⭐⭐" if rating >= RS_RATING_MIN else "⭐")


def ema_stack(close: pd.Series) -> tuple:
    """EMA leg of the trio. Returns (ok, e10, e20, e50, e200)."""
    if close is None or len(close) < 201:
        return False, 0.0, 0.0, 0.0, 0.0
    e10 = float(close.ewm(span=10, adjust=False).mean().iloc[-1])
    e20 = float(close.ewm(span=20, adjust=False).mean().iloc[-1])
    e50 = float(close.ewm(span=50, adjust=False).mean().iloc[-1])
    e200 = float(close.ewm(span=200, adjust=False).mean().iloc[-1])
    c = float(close.iloc[-1])
    return bool(c > e10 > e20 > e50 > e200), e10, e20, e50, e200


def rs_wins(close: pd.Series, nifty_windows: dict) -> int:
    """RS leg: count of 1M/3M/6M/12M windows where the stock beats NIFTY.
    nifty_windows values are % returns (window_returns output)."""
    if close is None or len(close) < 253:
        return 0
    wins = 0
    for key, days in RS_WINDOWS:
        n = nifty_windows.get(key)
        if n is None:
            continue
        r = (float(close.iloc[-1]) / float(close.iloc[-days]) - 1.0) * 100.0
        if r > n:
            wins += 1
    return wins


def ema_fan(close: pd.Series) -> dict:
    """EMA angle fan {a10, a20, a50, a200} using the user's PineScript
    formula: atan(((e - e[1]) / e[1]) * 100) * 180/π."""
    out = {"a10": 0.0, "a20": 0.0, "a50": 0.0, "a200": 0.0}
    if calc_ema_angle is None or close is None or len(close) < 10:
        return out
    try:
        for span, key in ((10, "a10"), (20, "a20"), (50, "a50"), (200, "a200")):
            if len(close) < span + 1:
                continue
            ema = close.ewm(span=span, adjust=False).mean()
            out[key] = round(calc_ema_angle(float(ema.iloc[-1]), float(ema.iloc[-2])), 1)
    except Exception:
        pass
    return out


def fan_label(fan: dict) -> str:
    return f"{fan.get('a10', 0):.0f}°/{fan.get('a20', 0):.0f}°/{fan.get('a50', 0):.0f}°/{fan.get('a200', 0):.0f}°"


# ---------------------------------------------------------------------------
# EXP: INDUSTRY (SECTOR) STRENGTH — symbol → industry map from n2muelm/Stocks.
# Each industry is scored by its liquid constituents' 1M/3M/6M/12M returns
# vs NIFTY (mean of the relative windows). Strong = composite > 0.
# Pure ranking/badge layer for 2Swing-Exp only — main is untouched.
# ---------------------------------------------------------------------------
MIN_INDUSTRY_COUNT = 3
RS_WINDOWS = (("1m", 21), ("3m", 63), ("6m", 126), ("12m", 252))


def window_returns(close: pd.Series) -> dict:
    """1M/3M/6M/12M % returns (21/63/126/252 sessions)."""
    out = {}
    if close is None:
        return {key: None for key, _ in RS_WINDOWS}
    for key, days in RS_WINDOWS:
        if len(close) < days + 1:
            out[key] = None
        else:
            out[key] = round((float(close.iloc[-1]) / float(close.iloc[-days]) - 1.0) * 100.0, 2)
    return out


def industry_strength(returns_by_sym: dict, nifty_rets: dict, industry_map: dict,
                      min_count: int = MIN_INDUSTRY_COUNT) -> dict:
    """{industry: {"score": composite RS % vs NIFTY, "count": n}}.
    Composite = mean of available (1M/3M/6M/12M) relative returns; industries
    need >= min_count mapped constituents and >= 3 valid windows."""
    agg = {}
    for sym, rets in returns_by_sym.items():
        ind = (industry_map or {}).get(sym)
        if not ind:
            continue
        rels = []
        for key, _ in RS_WINDOWS:
            r = rets.get(key)
            n = nifty_rets.get(key)
            if r is not None and n is not None:
                rels.append(r - n)
        if len(rels) < 3:
            continue
        a = agg.setdefault(ind, {"score": 0.0, "count": 0})
        a["score"] += sum(rels) / len(rels)
        a["count"] += 1
    for a in agg.values():
        # MEAN across constituents (not sum) — a sector score is per-stock avg
        a["score"] = round(a["score"] / a["count"], 2)
    return {ind: a for ind, a in agg.items() if a["count"] >= min_count}


def industry_leaderboard_line(ind_strength: dict, top: int = 6) -> str:
    """'Steel ▲ +5.2% · Chemicals: Specialty ▲ +4.1% · …' (strong industries only)."""
    strong = [(i, a["score"]) for i, a in ind_strength.items() if a["score"] > 0]
    strong.sort(key=lambda kv: -kv[1])
    if not strong:
        return "none"
    return " · ".join(f"{i.title()} ▲ {s:+.1f}%" for i, s in strong[:top])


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
    sl_raw = get_ema_support_sl(curr_close, ema10, ema20, ema50)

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
    stars = 5 if ((score >= 9 and coil) or (candle == "SQUAT REVERSAL RECOVERY") or (score >= 8 and is_tennis_ball)) else (4 if score >= 8 else 3)
    t1, t2 = compute_targets(entry, sl_pts)

    # EXP v2 TRIO — RS + EMA + EMA ANGLE (all three must pass)
    fan = ema_fan(close)
    fan_w = ema_fan(weekly_df["Close"]) if weekly_df is not None and len(weekly_df) >= 10 else {"a10": 0.0, "a20": 0.0, "a50": 0.0, "a200": 0.0}
    stack_ok, _e10, _e20, _e50, _e200 = ema_stack(close)
    angle_ok = is_angle_ok(fan)
    rs_wins_n = rs_wins(close, nifty_meta.get("windows", {}))
    rs_ok = bool(beats_nifty)
    trio = bool(stack_ok and angle_ok and rs_ok)
    ema10_ext_pct = round(((curr_close - ema10) / ema10) * 100.0, 1) if ema10 and ema10 > 0 else 0.0

    return {
        "symbol": nse_to_tv_ticker(symbol),
        "clean_symbol": symbol,
        "tv_symbol": nse_to_tv_ticker(symbol),
        "price": entry,
        "sl_price": stop,
        "sl_pts": sl_pts,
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
        "scanName": scan_label,
        "fan": fan,
        "fan_w": fan_w,
        "ema_stack_ok": stack_ok,
        "angle_ok": angle_ok,
        "rs_ok": rs_ok,
        "rs_wins": rs_wins_n,
        "trio": trio,
        "ema10_ext_pct": ema10_ext_pct,
        "fan_label": fan_label(fan),
        "fan_w_label": fan_label(fan_w)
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
    """TradingView Watchlist header — TRIO v3 (sector RS + RS rating + EMA +
    angle band + ≤5% extension):
    ⭐⭐⭐ 🟢 BUY Q 100 • SL 50 … • D 27°/22°/16°/8° • RS 87 • EXT +3.2% [VCP COIL]"""
    tag = item.get("context_tag", "[VCP COIL]")
    buildup_tag = f"⭐ {item['buildup']} • " if item.get("buildup") else ""
    stars_val = stars if stars is not None else item.get("stars_display") or item.get("stars", 3)
    stars_disp = stars_val if isinstance(stars_val, str) else display_stars(stars_val)
    d = item.get("fan_label") or ""
    fan_txt = f" • D {d}" if d else ""
    rs_txt = f" • RS {item.get('rs_rating')}" if item.get("rs_rating") is not None else ""
    ext = item.get("ema10_ext_pct")
    ext_txt = f" • EXT {ext:+.1f}%" if ext is not None else ""
    sec_txt = ""
    if item.get("industry"):
        sec_txt = f" • {item['industry'].title()}"
    t1 = item.get("t1")
    t2 = item.get("t2")
    tgt = f" • T1 ₹ {t1} • T2 ₹ {t2}" if t1 and t2 else ""
    return (
        f"{stars_disp} 🟢 BUY Q {item['qty']} • SL {item['sl_pts']} • SL ₹ {item['sl_price']}"
        f"{tgt} • ₹ {item['price']}{fan_txt}{rs_txt}{ext_txt}{sec_txt} • {buildup_tag}{item['candle']} {tag}"
    )

def _download_yahoo_batched(tickers, period="5y", batch_size=80):
    """Download Yahoo daily bars in chunks so a 1,000+ NSE universe fits in Actions."""
    frames = {}
    total = len(tickers)
    for i in range(0, total, batch_size):
        chunk = tickers[i:i + batch_size]
        print(f"📥 Yahoo batch {i // batch_size + 1}/{(total + batch_size - 1) // batch_size} ({len(chunk)} tickers)...")
        try:
            data = yf.download(
                chunk, period=period, interval="1d", group_by="ticker",
                progress=False, threads=True, auto_adjust=False,
            )
        except Exception as exc:
            print(f"⚠️ Yahoo batch failed: {exc}")
            continue
        for tkr in chunk:
            try:
                if len(chunk) == 1:
                    df = data
                else:
                    df = data[tkr]
                df = df.dropna(subset=["Close"])
                if len(df) >= 50:
                    frames[tkr] = df
            except Exception:
                continue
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


def build_watchlist_payload(pref_items, risk=RISK_APPETITE, leaderboard_line=""):
    """TradingView payload with per-account risk sizing (A1 ₹5K / A2 ₹1K).
    EXP v2: TRIO strategy — RS + EMA + EMA angle (all three must pass)."""
    ist_now = datetime.now() + timedelta(hours=5, minutes=30)
    payload = [
        f"###Last updated: {ist_now.strftime('%d.%m.%y %I:%M %p IST')}",
        f"###₹{risk} risk per stock",
        "###2Swing-Exp v3 · Sector RS + RS rating + EMA + angle + timing",
        "###Sector RS>0 · Rating≥70 · C>E10>E20>E50>E200 · 15°≤D10≤30° · EXT≤+5%",
    ]
    sep_i = 0
    last_stars = None
    for item in pref_items:
        stars_val = item.get("stars_display") or display_stars(item.get("stars", 3))
        if stars_val != last_stars:
            payload.append(tv_separator(sep_i))
            sep_i += 1
            payload.append(f"###TRIO v3 · {stars_val}")
            last_stars = stars_val
        row = dict(item)
        sl_pts = row.get("sl_pts") or 0
        if sl_pts > 0:
            row["qty"] = max(10, int(math.floor((risk / sl_pts) / 10.0)) * 10)
        payload.append(f"###{format_watchlist_header(row, stars=stars_val)}")
        payload.append(row.get("tv_symbol") or nse_to_tv_ticker(row["clean_symbol"]))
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
    nifty_rets = {}
    n_df = None
    try:
        n_df = frames.get("^NSEI")
        if n_df is not None:
            n_df = n_df.dropna(subset=["Close"])
        if n_df is not None and len(n_df) >= 50:
            n_close = float(n_df["Close"].iloc[-1])
            n_sma50 = float(n_df["Close"].rolling(50).mean().iloc[-1])
            n_ret50 = n_close / float(n_df["Close"].iloc[-50])
            nifty_meta = {"nClose": n_close, "nSMA50": n_sma50, "nRet50": n_ret50, "windows": {}}
            nifty_rets = window_returns(n_df["Close"])
            nifty_meta["windows"] = {k: v for k, v in nifty_rets.items() if v is not None}
            print(f"📈 NIFTY Regime: LTP {n_close:.1f} > SMA50 {n_sma50:.1f} | 50D Return: {round((n_ret50-1)*100, 2)}% | windows {nifty_meta['windows']}")
    except Exception as e:
        print(f"⚠️ Could not compute NIFTY regime metrics, using default: {e}")

    # EXP: industry (sector) strength — symbol→industry map + 4-window RS vs NIFTY
    industry_map = {}
    if get_indian_industry_map:
        try:
            industry_map = get_indian_industry_map()
        except Exception as e:
            print(f"⚠️ Industry map failed: {e}")
    returns_by_sym = {}
    for s in symbols:
        df = frames.get(f"{s}.NS")
        if df is None:
            continue
        c = df["Close"].dropna()
        if len(c) < 253:
            continue
        returns_by_sym[s] = window_returns(c)
    ind_strength = industry_strength(returns_by_sym, nifty_rets, industry_map)
    strong_industries = {i for i, a in ind_strength.items() if a["score"] > 0}
    lb_line = industry_leaderboard_line(ind_strength)
    print(f"🏭 Industries scored: {len(ind_strength)} | strong: {len(strong_industries)}")
    print(f"   Strong: {lb_line[:180]}")

    # v3: IBD-style RS rating (0-99) — weighted rel. return vs NIFTY, ranked
    # across every fetched universe symbol.
    rs_scores = {}
    for s in symbols:
        df = frames.get(f"{s}.NS")
        if df is None:
            continue
        c = df["Close"].dropna()
        sc = rs_score(c, nifty_rets)
        if sc is not None:
            rs_scores[s] = sc
    rs_sorted = sorted(rs_scores.values())
    print(f"💪 RS universe scored: {len(rs_scores)}")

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

    # Clamp to 3/4/5 only, then 5★ first.
    for item in qualified:
        s = int(item.get("stars") or 3)
        item["stars"] = 5 if s >= 5 else (4 if s == 4 else 3)
        # v3: RS rating + display tier
        sc = rs_scores.get(item["clean_symbol"])
        item["rs_rating"] = percentile_rank(rs_sorted, sc) if sc is not None else None
        item["stars_display"] = rs_stars_display(item["rs_rating"])
        # EXP: attach industry strength
        ind = industry_map.get(item["clean_symbol"], "")
        a = ind_strength.get(ind) if ind else None
        if a:
            item["industry"] = ind
            item["industry_rs"] = a["score"]
            item["industry_strong"] = a["score"] > 0
        else:
            item["industry"] = ""
            item["industry_rs"] = None
            item["industry_strong"] = False
    qualified = [it for it in qualified if it["stars"] in (5, 4, 3)]
    # EXP: 🏆 preferred (EMA fan) first, then stars/score
    qualified.sort(key=lambda x: (bool(x.get("preferred")), x["stars"], x.get("score", 0), x["price"]), reverse=True)
    print(
        f"✅ Universe {len(symbols)} | Yahoo+history {screened} | no/short history {skipped_history} | "
        f"crashes {crash_count} | Qualified: {len(qualified)}"
    )

    min_stars = int(os.environ.get("TV_MIN_STARS", "3"))
    # EXP v3: TRIO + sector RS + RS rating + timing (extension <= +5%)
    trio_all = [it for it in qualified if it.get("trio")]
    pref_items = [
        it for it in qualified
        if it.get("trio")
        and it["stars"] >= min_stars
        and it.get("industry_strong")
        and (it.get("rs_rating") or 0) >= RS_RATING_MIN
        and float(it.get("ema10_ext_pct", 99.0)) <= MAX_EMA10_EXT_PCT
    ]
    pref_items.sort(
        key=lambda x: (
            (x.get("industry_rs") if x.get("industry_rs") is not None else -999.0),
            (x.get("rs_rating") or 0),
            x["stars"],
            x.get("fan", {}).get("a10", 0),
        ),
        reverse=True,
    )
    print(
        f"⭐ Stars: 5={sum(1 for i in qualified if i['stars']==5)} "
        f"4={sum(1 for i in qualified if i['stars']==4)} "
        f"3={sum(1 for i in qualified if i['stars']==3)} "
        f"→ TRIO {len(trio_all)} → v3 watchlist {len(pref_items)} "
        f"(sector RS>0 · rating≥{RS_RATING_MIN} · angle 15-30° · EXT≤+{MAX_EMA10_EXT_PCT}%)"
    )

    watchlist_payload = build_watchlist_payload(pref_items, RISK_APPETITE)

    def tg_line(item):
        d = item.get("fan_label") or ""
        ext = item.get("ema10_ext_pct")
        ext_txt = f" • EXT {ext:+.1f}%" if ext is not None else ""
        return (
            f"{item.get('stars_display', '⭐')} 🟢 {item['clean_symbol']} • Q {item['qty']} • "
            f"SL {item['sl_pts']} • SL ₹{item['sl_price']} • T1 ₹{item.get('t1')} • T2 ₹{item.get('t2')} • "
            f"₹{item['price']} • D {d} • RS {item.get('rs_rating')}{ext_txt}"
        )

    pref_tg = [tg_line(it) for it in pref_items]
    telegram_sections = [
        f"<b>2SWING-EXP · RS + EMA + ANGLE ({len(pref_tg)})</b>\n" + ("\n".join(pref_tg) if pref_tg else "No trio names today."),
    ]

    output_data = {
        "lastUpdated": datetime.now().strftime("%d.%m.%y %I:%M %p IST"),
        "scanName": "2Swing-Exp v3 (sector RS + RS rating + EMA + angle band 15-30° + EXT≤5%)",
        "count": len(qualified),
        "watchlistCount": len(pref_items),
        "watchlistMinStars": min_stars,
        "preferredCount": len(pref_items),
        "preferredSymbols": [it["clean_symbol"] for it in pref_items],
        "industryLeaderboard": [
            {"industry": i, "rs": a["score"], "strong": a["score"] > 0, "count": a["count"]}
            for i, a in sorted(ind_strength.items(), key=lambda kv: -kv[1]["score"])[:12]
        ],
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
                "onWatchlist": bool(
                item.get("trio")
                and int(item.get("stars", 0)) >= min_stars
                and item.get("industry_strong")
                and (item.get("rs_rating") or 0) >= RS_RATING_MIN
                and float(item.get("ema10_ext_pct", 99.0)) <= MAX_EMA10_EXT_PCT
            ),
                "candlePattern": item["candle"],
                "changePercent": item["change_percent"],
                "trio": bool(item.get("trio")),
                "emaStackOk": bool(item.get("ema_stack_ok")),
                "angleOk": bool(item.get("angle_ok")),
                "rsOk": bool(item.get("rs_ok")),
                "rsWins": item.get("rs_wins", 0),
                "rsRating": item.get("rs_rating"),
                "starsDisplay": item.get("stars_display"),
                "ema10ExtPct": item.get("ema10_ext_pct"),
                "fan": item.get("fan_label") or "",
                "fanW": item.get("fan_w_label") or "",
                "industry": item.get("industry") or "",
                "industryRs": item.get("industry_rs"),
                "industryStrong": bool(item.get("industry_strong")),
                "scanName": item["scanName"]
            }
            for item in qualified
        ]
    }

    with open("latest_results.json", "w") as f:
        json.dump(output_data, f, indent=2)
    print("📁 Saved latest_results.json successfully.")

    # 1. Update TradingView Custom Watchlist ('2Swing-Exp') — A1 ₹5K / A2 ₹1K
    accounts = get_tradingview_accounts()
    if accounts:
        per_account = {
            acc["label"]: build_watchlist_payload(pref_items, acc["risk"])
            for acc in accounts
        }
        update_tradingview_final(watchlist_payload, accounts, per_account_payloads=per_account)
    else:
        print("⚠️ TradingView update skipped: TV_SESSIONID secret not set in environment.")

    # 2. Send Telegram Notification
    tg_msg = (
        "<b>🚀 2SWING-EXP • EMA-fan only</b>\n\n" +
        ("\n\n".join(telegram_sections) if telegram_sections else "No EMA-fan candidates today.")
    ).strip()
    if len(tg_msg) > 3900:
        room = 3900 - 60
        tg_msg = (telegram_sections[0] if telegram_sections else "")[:room] + "\n… (rest on TV 2Swing-Exp)"
    send_telegram_alert(tg_msg, title=None)

if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        print(f"⚠️ Warning during scanner execution: {e}")
        sys.exit(0)
