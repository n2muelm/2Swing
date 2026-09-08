#!/usr/bin/env python3
"""
push_exp_watchlist.py — final combined TV push for 2Swing-Exp (exp branch only).

Reads latest_results.json (fan picks + shakeout + roc + flag blocks) and pushes
ONE payload to the '2Swing-Exp' watchlist with the sections in order:

  🏆 EMA FAN → 🎯 SHAKEOUT (Prakhar) → 🚀 HIGH ROC (Prakhar) → 🚩 STRONG FLAGS (Prakhar)

Per-account risk sizing (A1 ₹5K / A2 ₹1K). Single Telegram digest.
The 2Swing main repo and its '2Swing' watchlist are never touched.
"""

import json
import math
import sys
from datetime import datetime, timedelta

from swing_engine import (
    RISK_APPETITE,
    get_tradingview_accounts,
    update_tradingview_final,
    send_telegram_alert,
    tv_separator,
)


def fmt_fan_row(x, risk):
    sl_pts = int(x.get("slPts") or 0)
    qty = max(10, int(math.floor((risk / sl_pts) / 10.0)) * 10) if sl_pts > 0 else 10
    stars = int(x.get("stars") or 3)
    parts = [f"{stars}⭐️ 🏆 🟢 BUY Q {qty} • SL {sl_pts} • SL ₹ {x.get('slPrice')} • ₹ {x.get('price')}"]
    if x.get("fan"):
        parts.append(f"D {x['fan']}")
    if x.get("fanW"):
        parts.append(f"W {x['fanW']}")
    if x.get("ema10ExtPct") is not None:
        parts.append(f"EXT {x['ema10ExtPct']:+.1f}%")
    if x.get("industry") and x.get("industryRs") is not None:
        arrow = "▲" if x.get("industryStrong") else "▼"
        parts.append(f"🏭 {x['industry'].title()} {arrow} {x['industryRs']:+.1f}%")
    return " • ".join(parts)


def fmt_scan_row(h, risk, badge):
    sl_pts = max(1, math.ceil(abs(float(h["price"]) - float(h["sl_price"]))))
    qty = max(10, int(math.floor((risk / sl_pts) / 10.0)) * 10)
    parts = [f"{badge} 🟢 BUY Q {qty} • SL {sl_pts} • SL ₹ {h['sl_price']} • ₹ {h['price']}"]
    if h.get("demand_tail_pct") is not None:
        parts.append(f"DT {h['demand_tail_pct']:.0f}%")
    ext = h.get("ext50_pct")
    if ext is None:
        ext = h.get("ext20_pct")
    if ext is not None:
        parts.append(f"EXT {ext:+.1f}%")
    if h.get("big_days") is not None:
        parts.append(f"{h['big_days']} big days")
    if h.get("range3") is not None:
        parts.append(f"3D {h['range3']}x")
    return " • ".join(parts)


def build_payload(fan_rows, shakeout, roc, flag, risk=RISK_APPETITE):
    ist_now = datetime.now() + timedelta(hours=5, minutes=30)
    payload = [
        f"###Last updated: {ist_now.strftime('%d.%m.%y %I:%M %p IST')}",
        f"###₹{risk} risk per stock",
        "###2Swing-Exp · fan + shakeout + ROC + flags",
    ]
    sep_i = 0

    def section(title, rows, renderer):
        nonlocal sep_i
        if not rows:
            return
        payload.append(tv_separator(sep_i))
        sep_i += 1
        payload.append(f"###{title} · {len(rows)}")
        for r in rows:
            payload.append(f"###{renderer(r)}")
            payload.append(r.get("tvSymbol") or f"NSE:{r.get('symbol') or r['clean_symbol']}")

    section("🏆 EMA FAN", fan_rows, lambda r: fmt_fan_row(r, risk))
    section("🎯 SHAKEOUT · Minervini TTC + demand tail", shakeout, lambda r: fmt_scan_row(r, risk, "🎯"))
    section("🚀 HIGH ROC · momentum", roc, lambda r: fmt_scan_row(r, risk, "🚀"))
    section("🚩 STRONG FLAGS · pullback to EMA", flag, lambda r: fmt_scan_row(r, risk, "🚩"))
    total_stocks = sum(1 for l in payload if l and not l.startswith("###"))
    payload[0] = f"###Last updated: {ist_now.strftime('%d.%m.%y %I:%M %p IST')} · Total Stocks {total_stocks}"
    return payload


def main() -> int:
    with open("latest_results.json", encoding="utf-8") as f:
        data = json.load(f)

    fan_rows = [x for x in (data.get("symbols") or []) if x.get("onWatchlist")]
    shakeout = data.get("shakeout") or []
    roc = data.get("roc") or []
    flag = data.get("flag") or []
    print(
        f"🧩 Combined push: 🏆 fan {len(fan_rows)} | 🎯 shakeout {len(shakeout)} | "
        f"🚀 ROC {len(roc)} | 🚩 flag {len(flag)}"
    )

    payload = build_payload(fan_rows, shakeout, roc, flag, RISK_APPETITE)
    accounts = get_tradingview_accounts()
    if accounts:
        per_account = {
            acc["label"]: build_payload(fan_rows, shakeout, roc, flag, acc["risk"])
            for acc in accounts
        }
        update_tradingview_final(payload, accounts, per_account_payloads=per_account)
    else:
        print("⚠️ TradingView update skipped: no TV_SESSIONID secrets")

    tg = [
        "<b>🚀 2SWING-EXP · combined</b>",
        f"🏆 EMA FAN: {len(fan_rows)}",
        f"🎯 SHAKEOUT: {len(shakeout)}",
        f"🚀 HIGH ROC: {len(roc)}",
        f"🚩 STRONG FLAGS: {len(flag)}",
        "",
    ]
    if shakeout:
        tg.append("🎯 Shakeout: " + ", ".join(h["clean_symbol"] for h in shakeout[:10]))
    if roc:
        tg.append("🚀 ROC: " + ", ".join(h["clean_symbol"] for h in roc[:10]))
    if flag:
        tg.append("🚩 Flags: " + ", ".join(h["clean_symbol"] for h in flag[:10]))
    send_telegram_alert("\n".join(tg)[:3900], title=None)
    print("✅ Combined 2Swing-Exp push done.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
