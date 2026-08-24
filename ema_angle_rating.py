#!/usr/bin/env python3
"""
ema_angle_rating.py
--------------------------------------------------------------------------------
EMA Angle Star Rating & 3x6 Angle Matrix Engine for n2muelm / APTrade Ecosystem.
Implements Piyush's PineScript EMA Angle formula and dynamic kinetic star rating:

  f_angle(e) = math.atan(((e - e[1]) / e[1]) * 100.0) * (180.0 / math.pi)

Color & Momentum Rules (from PineScript):
  • ang >= 15.0° : 🟢 GREEN_SOLID_10 (Strong Bullish Super-Momentum)
  • ang > 0.0°   : 🟢 GREEN_SOLID_50 (Positive / Sloping Up)
  • ang <= 0.0°  : 🔴 RED_SOLID_10   (Declining / Bearish Slope)

EMA Angle Star Rating (1⭐️ to 5⭐️):
  • 5⭐️ LEADER       : Close > EMA10 > EMA20 > EMA50 AND d_a10 >= 15.0° AND d_a20 > 0° AND d_a50 > 0°
  • 4⭐️ COMPOUNDER   : Close > EMA10 > EMA20 > EMA50 AND d_a20 > 0° AND d_a50 > 0°
  • 3⭐️ SUPPORT      : Close > EMA20 > EMA50 AND d_a50 > 0°
  • 2⭐️ / 1⭐️ AVOID  : Declining or Flat EMAs (d_a50 <= 0° or price below EMA50)
--------------------------------------------------------------------------------
"""

import math
from typing import Dict, Any, List, Tuple, Optional


def calc_ema_angle(ema_now: float, ema_prev: float) -> float:
    """
    Piyush's PineScript Formula:
      math.atan(((e - e[1]) / e[1]) * 100.0) * (180.0 / math.pi)
    """
    if not ema_prev or ema_prev <= 0.0 or not ema_now:
        return 0.0
    pct_change = ((ema_now - ema_prev) / ema_prev) * 100.0
    angle_deg = math.atan(pct_change) * (180.0 / math.pi)
    return round(angle_deg, 1)


def calc_exact_ema_angle(close: float, ema_now: float, period: int) -> float:
    """
    Calculates the exact EMA Angle from only Close and current EMA using
    the reverse EMA equation:
      k = 2 / (period + 1)
      EMA_prev = (EMA_now - close * k) / (1 - k)
    """
    if not ema_now or ema_now <= 0.0 or not close:
        return 0.0
    k = 2.0 / (period + 1.0)
    ema_prev = (ema_now - (close * k)) / (1.0 - k)
    if ema_prev <= 0.0:
        return 0.0
    pct_change = ((ema_now - ema_prev) / ema_prev) * 100.0
    angle_deg = math.atan(pct_change) * (180.0 / math.pi)
    return round(angle_deg, 1)


def get_angle_color_tag(ang: Optional[float]) -> str:
    """
    Piyush's PineScript Color Logic:
      ang >= 15.0 -> GreenSolid (Deep Green 10)
      ang > 0.0   -> GreenSolid (Light Green 50)
      ang <= 0.0  -> RedSolid (Red 10)
    """
    if ang is None:
        return "⚪ GRAY"
    if ang >= 15.0:
        return "🟢 STRONG (+15°+)"
    if ang > 0.0:
        return "🟢 POSITIVE (>0°)"
    return "🔴 DECLINING (<=0°)"


def get_ema_angle_stars(
    close: float,
    ema10: float,
    a10: float,
    ema20: float,
    a20: float,
    ema50: float,
    a50: float,
    ema200: float = 0.0,
    a200: float = 0.0
) -> int:
    """
    Kinetic EMA Angle Star Calculation (1⭐️ to 5⭐️):
    Combines static EMA alignment with kinetic EMA velocity angles.
    """
    is_stack_50 = (close > ema10 and ema10 > ema20 and ema20 > ema50)
    is_stack_20 = (close > ema20 and ema20 > ema50)
    
    if is_stack_50 and a10 >= 15.0 and a20 > 0.0 and a50 > 0.0:
        return 5
    elif is_stack_50 and a20 > 0.0 and a50 > 0.0:
        return 4
    elif is_stack_20 and a50 > 0.0:
        return 3
    elif close > ema50 and a50 > -5.0:
        return 2
    else:
        return 1


def calc_ema_extension_guard(
    close: float,
    ema10: float,
    ema20: float,
    ema50: float,
    a10: float = 0.0,
    a20: float = 0.0
) -> Dict[str, Any]:
    """
    Institutional Extension & EMA Fanning Guard (Mean-Reversion Reversal Shield).
    Solves Piyush's over-extension reversal hazard when EMA angles are super-bullish.
    
    Calculates:
      1. ext_10_pct: Price extension % above EMA10
      2. ext_20_pct: Price extension % above EMA20
      3. ema_fan_pct: EMA10 to EMA20 fanning expansion %
    
    Classifies into 3 Entry Zones:
      • 🟢 COMPACT LAUNCHPAD (ext_20_pct <= 5.0% and fan_pct <= 4.0%): Ideal entry
      • 🟡 EXTENDED (DIP BUY) (5.0% < ext_20_pct <= 12.0%): Pullback buy or 50% Qty
      • 🔴 OVER-EXTENDED CLIMAX (ext_20_pct > 12.0% or fan_pct > 6.0%): Reversal hazard
    """
    ext10 = round(((close - ema10) / ema10) * 100.0, 1) if ema10 > 0 else 0.0
    ext20 = round(((close - ema20) / ema20) * 100.0, 1) if ema20 > 0 else 0.0
    fan_pct = round(((ema10 - ema20) / ema20) * 100.0, 1) if ema20 > 0 else 0.0
    
    if ext20 > 12.0 or (ext10 > 8.0 and fan_pct > 5.0):
        zone_badge = "🔴 OVER-EXTENDED CLIMAX"
        action_rule = "AVOID ENTRY • REVERSAL HAZARD"
        is_over_extended = True
        status_color = "red"
    elif ext20 > 5.0 or fan_pct > 3.5:
        zone_badge = "🟡 EXTENDED (DIP BUY)"
        action_rule = "WAIT FOR PULLBACK TO EMA10 (OR 50% HALF-QTY)"
        is_over_extended = False
        status_color = "amber"
    else:
        zone_badge = "🟢 COMPACT LAUNCHPAD"
        action_rule = "BUY FULL QTY (STANDARD 5K RULE)"
        is_over_extended = False
        status_color = "emerald"
        
    return {
        "ext_10_pct": ext10,
        "ext_20_pct": ext20,
        "ema_fan_pct": fan_pct,
        "zone_badge": zone_badge,
        "action_rule": action_rule,
        "is_over_extended": is_over_extended,
        "status_color": status_color
    }


def compute_ema_angle_matrix(
    symbol: str,
    d_angles: Tuple[float, float, float, float],
    w_angles: Tuple[float, float, float, float]
) -> Dict[str, Any]:
    """
    Builds Piyush's 3x6 EMA Angle Table structure:
      Row 0: EMA |  D  |  W
      Row 1:  10 | dv  | wv
      Row 2:  20 | dv  | wv
      Row 3:  50 | dv  | wv
      Row 4: 200 | dv  | wv
    """
    d_a10, d_a20, d_a50, d_a200 = d_angles
    w_a10, w_a20, w_a50, w_a200 = w_angles
    
    rows = [
        {"ema": "10", "d": f"{d_a10}°", "d_col": get_angle_color_tag(d_a10), "w": f"{w_a10}°", "w_col": get_angle_color_tag(w_a10)},
        {"ema": "20", "d": f"{d_a20}°", "d_col": get_angle_color_tag(d_a20), "w": f"{w_a20}°", "w_col": get_angle_color_tag(w_a20)},
        {"ema": "50", "d": f"{d_a50}°", "d_col": get_angle_color_tag(d_a50), "w": f"{w_a50}°", "w_col": get_angle_color_tag(w_a50)},
        {"ema": "200", "d": f"{d_a200}°", "d_col": get_angle_color_tag(d_a200), "w": f"{w_a200}°", "w_col": get_angle_color_tag(w_a200)},
    ]
    
    return {
        "symbol": symbol,
        "daily_angles": {"a10": d_a10, "a20": d_a20, "a50": d_a50, "a200": d_a200},
        "weekly_angles": {"a10": w_a10, "a20": w_a20, "a50": w_a50, "a200": w_a200},
        "table_rows": rows
    }


def format_ema_angle_telegram_table(symbol: str, d_angles: Tuple[float, float, float, float], w_angles: Tuple[float, float, float, float], stars: int) -> str:
    """
    Formats the 3x6 EMA Angle Matrix as a Markdown block for Telegram reports.
    """
    d_a10, d_a20, d_a50, d_a200 = d_angles
    w_a10, w_a20, w_a50, w_a200 = w_angles
    
    star_str = "⭐️" * stars
    lines = [
        f"📐 **EMA ANGLE MATRIX (3x6 TABLE) • {symbol}** ({star_str})",
        "```",
        " EMA |   D   |   W   | Trend Status",
        "-----+-------+-------+---------------------",
        f"  10 | {d_a10:>4.0f}° | {w_a10:>4.0f}° | {'STRONG >=15°' if d_a10>=15 else 'POSITIVE' if d_a10>0 else 'DECLINING'}",
        f"  20 | {d_a20:>4.0f}° | {w_a20:>4.0f}° | {'STRONG >=15°' if d_a20>=15 else 'POSITIVE' if d_a20>0 else 'DECLINING'}",
        f"  50 | {d_a50:>4.0f}° | {w_a50:>4.0f}° | {'POSITIVE >0°' if d_a50>0 else 'DECLINING'}",
        f" 200 | {d_a200:>4.0f}° | {w_a200:>4.0f}° | {'POSITIVE >0°' if d_a200>0 else 'DECLINING'}",
        "```",
        "⚡ *Formula: atan(((e - e[1]) / e[1]) * 100) * 180/pi*"
    ]
    return "\n".join(lines)


if __name__ == "__main__":
    print("🧪 Testing EMA Angle Star Rating & Matrix Engine...")
    test_d = (24.2, 16.5, 8.1, 3.2)
    test_w = (31.0, 19.4, 12.0, 5.1)
    matrix = compute_ema_angle_matrix("IDFCFIRSTB", test_d, test_w)
    stars = get_ema_angle_stars(84.62, 83.1, test_d[0], 81.2, test_d[1], 78.5, test_d[2], 72.0, test_d[3])
    print(format_ema_angle_telegram_table("IDFCFIRSTB", test_d, test_w, stars))
