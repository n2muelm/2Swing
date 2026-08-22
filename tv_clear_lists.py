#!/usr/bin/env python3
"""
tv_clear_lists.py — clear experimental TradingView watchlists on ACCOUNT 1.

Replaces the given watchlists with a single "cleared" note (no symbols).
Default targets: '2Swing-Exp' and '2Swing-Exp2'.
Account 2 is never touched (its list of 1Pre/2Swing stays as-is).

Runs via the tv-clear-exp-lists.yml workflow (manual dispatch on main).
"""

import os
import sys

import requests

TV_LIST_API = "https://www.tradingview.com/api/v1/symbols_list/"
DEFAULT_TARGETS = ["2Swing-Exp", "2Swing-Exp2"]  # retired standalone exp lists → pointer into merged '2Swing'


def session_account1():
    sid = os.environ.get("TV_SESSIONID", "").strip()
    if not sid:
        print("❌ TV_SESSIONID not set — aborting.")
        return None
    session = requests.Session()
    session.cookies.set("sessionid", sid, domain=".tradingview.com")
    sign = os.environ.get("TV_SESSIONID_SIGN", "").strip()
    if sign:
        session.cookies.set("sessionid_sign", sign, domain=".tradingview.com")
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


def main() -> int:
    targets = [
        t.strip() for t in os.environ.get("TV_CLEAR_TARGETS", ",".join(DEFAULT_TARGETS)).split(",") if t.strip()
    ]
    session = session_account1()
    if not session:
        return 1

    lresp = session.get(TV_LIST_API + "custom/", timeout=20)
    if lresp.status_code != 200:
        print(f"❌ custom list fetch HTTP {lresp.status_code}: {lresp.text[:200]}")
        return 1
    lists = lresp.json()

    note = "###↪ Moved — 2Swing-exp2 & 2Swing-Exp are now desks INSIDE watchlist '2Swing' (merged 22 Aug 2026)"
    failed = 0
    for target in targets:
        wl = next((x for x in lists if x.get("name") == target), None)
        if not wl:
            print(f"⚠️ '{target}' not found on Account 1 — nothing to clear.")
            continue
        resp = session.post(
            f"{TV_LIST_API}custom/{wl['id']}/replace/?unsafe=true",
            json=[note],
            timeout=30,
        )
        if resp.status_code in (200, 201, 204):
            print(f"🧹 CLEARED '{target}' (ID {wl['id']})")
        else:
            failed += 1
            print(f"❌ CLEAR '{target}' failed HTTP {resp.status_code}: {resp.text[:200]}")
    print(f"✅ done — failures: {failed}")
    return 0 if not failed else 2


if __name__ == "__main__":
    sys.exit(main())
