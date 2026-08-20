#!/usr/bin/env python3
"""
tv_account2_cleanup.py — remove every watchlist from TradingView ACCOUNT 2
except '1Pre' and '2Swing'.

User rule: Account 1 = full-fledged, Account 2 = stable only — 1Pre & 2Swing
(₹1,000 risk, already set). This one-off script deletes the leftovers
(2Swing-Exp, 5Tech, 8POS, 6MultiB, 99AllResults, …) using the proven
TradingView delete endpoint: DELETE /api/v1/symbols_list/{id}/

Run via the tv-account2-cleanup.yml workflow (2Swing repo secrets).
"""

import os
import sys

import requests

TV_LIST_API = "https://www.tradingview.com/api/v1/symbols_list/"
KEEP = {"1pre", "2swing"}


def session_for_account2():
    sid = os.environ.get("TV_SESSIONID_2", "").strip()
    if not sid:
        print("❌ TV_SESSIONID_2 not set — aborting.")
        return None
    session = requests.Session()
    session.cookies.set("sessionid", sid, domain=".tradingview.com")
    sign = os.environ.get("TV_SESSIONID_SIGN_2", "").strip()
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
    session = session_for_account2()
    if not session:
        return 1

    custom = session.get(TV_LIST_API + "custom/", timeout=20)
    if custom.status_code != 200:
        print(f"❌ custom list fetch HTTP {custom.status_code}: {custom.text[:200]}")
        return 1
    lists = custom.json()
    print(f"📋 TradingView Account 2 — {len(lists)} custom watchlists")

    deleted, kept, failed = [], [], []
    for wl in lists:
        name = str(wl.get("name") or "")
        lid = wl.get("id")
        if name.casefold() in KEEP:
            kept.append(name)
            print(f"  ✔ KEEP   {name} (ID {lid})")
            continue
        resp = session.delete(f"{TV_LIST_API}{lid}/", timeout=20)
        if resp.status_code in (200, 201, 204):
            deleted.append(name)
            print(f"  🗑 DELETED {name} (ID {lid}) HTTP {resp.status_code}")
        else:
            failed.append((name, resp.status_code))
            print(f"  ❌ FAILED  {name} (ID {lid}) HTTP {resp.status_code}: {resp.text[:150]}")

    # report non-custom lists (flagged/colored) — cannot be deleted via this API
    allresp = session.get(TV_LIST_API + "all/", timeout=20)
    others = []
    if allresp.status_code == 200:
        others = [x for x in allresp.json() if str(x.get("type") or "") != "custom"]
    if others:
        print("⚠️ Non-custom lists present on Account 2 (manual removal only):")
        for x in others:
            print(f"   - {x.get('name')} (type {x.get('type')}, id {x.get('id')})")

    print(f"\n✅ KEPT: {kept} | DELETED: {len(deleted)} | FAILED: {len(failed)}")
    return 0 if not failed else 2


if __name__ == "__main__":
    sys.exit(main())
