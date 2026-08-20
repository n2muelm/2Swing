#!/usr/bin/env python3
# ==============================================================================
# 🔒 LOCKED FILE — DO NOT MODIFY 🔒
# Verified strategy math, 1-5⭐️ EMA star rating, Multiple of 10 Qty, and narration
# formatting locked on 2026-08-08 to protect against accidental modification.
# ==============================================================================
"""
star_rating.py — Standardized Star Rating, SL, Qty Rounding & Pick Line Formatter
Enforces:
  • Per-stock narration: 01. 🟢 SYMBOL • Q {qty} • SL {sl_pts} • SL ₹{sl_price} • ₹{price} • {display_stars(stars)}
  • EMA-based star calculation (1⭐️ to 5⭐️):
      - Close > EMA10 > EMA20 > EMA50 (> EMA200): 5⭐️
      - Close > EMA10 > EMA20 > EMA50: 4⭐️
      - Close > EMA20 > EMA50: 3⭐️
      - Close > EMA50: 2⭐️
      - Otherwise: 1⭐️
  • EMA support SL calculation:
      - If close > ema10: SL = ema20
      - If close > ema20: SL = ema50
      - Otherwise: SL = ema50 or close * 0.95
  • Quantity rounding: multiples of 10 for all Indian watchlists (1Pre, 2Swing, 5Tech, 6FnO, 7MultiB)
"""

import math
from typing import Tuple

# --- Master System Configuration (from 10 MCQ Decisions) ---
AUTO_SQUARE_OFF_TIME = "15:15"           # 1A: Strict 03:15 PM IST auto-square-off alert for intraday
OI_BUILDUP_MIN_PCT = 5.0                 # 2A: +5% Open Interest surge threshold for F&O Long/Short Buildup
CANDLE_CONFIRM_REQUIRED = False          # 3A: Alert immediately on pattern bar close (Day 0, small SL)
EW_BASE_EXIT_100_PCT = True              # 4A: Exit 100% Qty at 3.5R target (no scattered open positions)
EARNINGS_BLACKOUT_DAYS = 3               # 5A: Suppress US buy alerts within 3 days of earnings; flag Indian Q-Results
DUAL_VCP_BADGE = "DUAL-VCP CHAMPION"     # 6A: Exclusive badge pinned to #01 on Watchlist 2Swing
NIFTY_SPREAD_VIX_THRESHOLD = 12.0        # 7B: Switch to Current Month (CM) when VIX < 12, Next Week (NW) otherwise
ORDER_DEFAULT_TYPE = "MARKET"            # 8B: Default 1-Click order type is MARKET for guaranteed fill
WEEKEND_CACHE_WARNING = False            # 9A: Display Friday cached results normally without warnings
TELEGRAM_INSTANT_ALERTS = True           # 10B: Send individual instant Telegram alerts as stocks are discovered

def display_stars(stars) -> str:
    """Uniform ⭐ rating: ⭐⭐⭐ Outstanding · ⭐⭐ Good · ⭐ Average · 🔴 Reject."""
    s = int(stars or 0)
    if s >= 5:
        return "⭐⭐⭐"
    if s == 4:
        return "⭐⭐"
    if s == 3:
        return "⭐"
    return "🔴"


def get_ema_stars(close: float, ema10: float, ema20: float, ema50: float, ema200: float = 0.0) -> int:
    """
    Returns integer 1 to 5 representing technical EMA-based star score.
    """
    if close > ema10 and ema10 > ema20 and ema20 > ema50:
        if ema200 > 0 and ema50 > ema200 and close > ema200:
            return 5
        return 4
    elif close > ema20 and ema20 > ema50:
        return 3
    elif close > ema50:
        return 2
    else:
        return 1

def get_ema_support_sl(close: float, ema10: float, ema20: float, ema50: float, buffer: float = 0.995) -> float:
    """
    Standardized Non-Intraday SL rule for 2Swing, 4US, 5Tech, 6FnO, 7MultiB:
      If close > ema10 -> SL is ema20 * buffer
      If close > ema20 but <= ema10 -> SL is ema50 * buffer
      Otherwise -> SL is ema50 * buffer or close * 0.95
    """
    if close > ema10:
        return round(ema20 * buffer, 2)
    elif close > ema20:
        return round(ema50 * buffer, 2)
    else:
        return round(min(ema50 * buffer, close * 0.95), 2)

def calc_qty_multiple_10(price: float, sl_price: float, risk_appetite: float = 5000.0) -> Tuple[int, int, int, int]:
    """
    Calculates 5K Risk Rule position size where Qty is rounded DOWN to nearest multiple of 10.
    Returns (price_int, sl_price_int, sl_pts_int, qty_int).
    """
    sl_pts = int(math.ceil(abs(float(price) - float(sl_price))))
    if sl_pts <= 0:
        sl_pts = 1
    qty = int((risk_appetite / sl_pts) // 10 * 10)
    if qty < 10:
        qty = 10
    return int(round(price)), int(round(sl_price)), sl_pts, qty

def format_narration_line(idx: int, symbol: str, qty: int, sl_pts: int, sl_price: float, price: float, stars: int, is_usd: bool = False, action: str = "BUY") -> str:
    """
    Formats pick line as:
      01. 🟢 SYMBOL • Q {qty} • SL {sl_pts} • SL ₹{sl_price} • ₹{price} • {display_stars(stars)}
    """
    dot = "🟢" if action.upper() == "BUY" else "🔴"
    curr = "$" if is_usd else "₹"
    return f"{idx:02d}. {dot} {symbol} • Q {qty} • SL {sl_pts} • SL {curr}{int(round(sl_price))} • {curr}{int(round(price))} • {display_stars(stars)}"

def sort_by_stars_descending(items: list, star_key=lambda x: x['stars'], price_key=lambda x: x['price']) -> list:
    """
    Sorts list of picks by stars descending (⭐⭐⭐ down to 🔴), then by price descending.
    'Put more star stocks up, less stars below.'
    """
    return sorted(items, key=lambda x: (star_key(x), price_key(x)), reverse=True)
