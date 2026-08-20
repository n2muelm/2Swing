#!/usr/bin/env python3
"""Probe TradingView replace API shapes (Account 1, throwaway list)."""
import os
import sys
import requests

TV = "https://www.tradingview.com/api/v1/symbols_list/"
PROBE = "Probe-Test"

def session():
    s = requests.Session()
    s.cookies.set("sessionid", os.environ["TV_SESSIONID"], domain=".tradingview.com")
    sign = os.environ.get("TV_SESSIONID_SIGN", "")
    if sign:
        s.cookies.set("sessionid_sign", sign, domain=".tradingview.com")
    s.headers.update({
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)",
        "Origin": "https://www.tradingview.com",
        "Referer": "https://www.tradingview.com/",
        "X-Requested-With": "XMLHttpRequest",
    })
    s.get("https://www.tradingview.com/", timeout=20)
    csrf = s.cookies.get("csrftoken")
    s.headers["X-Csrftoken"] = csrf or ""
    s.headers["Content-Type"] = "application/json"
    return s

def main():
    s = session()
    lists = s.get(TV + "custom/", timeout=20).json()
    wl = next((x for x in lists if x.get("name") == PROBE), None)
    if not wl:
        wl = s.post(TV + "custom/", json={"name": PROBE, "symbols": []}, timeout=20).json()
    wid = wl["id"]
    print(f"probe list id {wid}")

    sym = ["NSE:MMFL", "NSE:GANDHAR", "NSE:SPORTKING"]
    notes_unique = ["###TRIO · ⭐⭐⭐", "###cap1", "###cap2", "###cap3"]
    notes_dup = ["###TRIO · ⭐⭐⭐", "###cap1", "###cap2", "###cap3", "###TRIO · ⭐⭐⭐", "###cap4"]
    variants = {
        "A bare-list + unique notes": notes_unique + sym,
        "B symbols only (no notes)": sym,
        "C duplicate notes (like v3 sections)": notes_dup + sym,
        "D dict symbols": {"symbols": notes_unique + sym},
        "E bare list, note has emoji ≤": ["###15°≤D10≤30°", "###cap"] + sym,
    }
    for name, payload in variants.items():
        try:
            r = s.post(f"{TV}custom/{wid}/replace/?unsafe=true", json=payload, timeout=25)
            print(f"  {name:38s} → HTTP {r.status_code} {r.text[:120]}")
        except Exception as e:
            print(f"  {name:38s} → EXC {e}")
    # cleanup
    s.delete(f"{TV}custom/{wid}/", timeout=20)
    print("probe list deleted")
    return 0

if __name__ == "__main__":
    sys.exit(main())
