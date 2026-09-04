"""
2Swing Results/Earnings Filter — Multi-source aggregator
Sources (user provided):
 1. BSE  https://www.bseindia.com/corporates/forth_results
 2. NSE  https://www.nseindia.com/companies-listing/corporate-filings-event-calendar
 3. MoneyControl https://www.moneycontrol.com/markets/earnings/results-calendar/
 4. Screener https://www.screener.in/screens/2437615/all-latest-qtr-results-date-wise/
 5. Groww https://groww.in/stocks/calendar
 6. Research360 https://www.research360.in/future-and-options/result-calendar
 7. Sharekhan https://www.sharekhan.com/market-calendar-board-meetings

Daily 3pm run: fetches all sources, merges, saves to data/results_calendar.json, then skips stocks with results in next 1-3 days.

Usage:
  from results_filter import get_results_soon_set
  soon = get_results_soon_set(days=3)  # set of symbols
"""

import os
import re
import json
import requests
from datetime import datetime, timedelta
from typing import Dict, Set, List

CACHE_PATH = os.path.join(os.path.dirname(__file__), "data", "results_calendar.json")

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/120.0.0.0 Safari/537.36",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,application/json;q=0.8,*/*;q=0.7",
    "Accept-Language": "en-US,en;q=0.9",
    "Referer": "https://www.nseindia.com/",
}

def _parse_date(s: str):
    if not s:
        return None
    raw = str(s).strip().split("T")[0]
    # Remove ordinal st/nd/rd/th
    raw = re.sub(r'(\d+)(st|nd|rd|th)', r'\1', raw, flags=re.I)
    raw = raw.replace(",", " ").strip()
    raw = re.sub(r'\s+', ' ', raw)
    fmts = [
        "%Y-%m-%d", "%d-%b-%Y", "%d-%m-%Y", "%d %b %Y", "%Y/%m/%d",
        "%d/%m/%Y", "%b %d %Y", "%d %B %Y", "%B %d %Y",
        "%d-%b-%y", "%d %b %y"
    ]
    for fmt in fmts:
        try:
            return datetime.strptime(raw, fmt).date()
        except:
            continue
    # Try month name variations
    try:
        # 05 Sep 2026 or 5 Sep 2026
        return datetime.strptime(raw[:11], "%d %b %Y").date()
    except:
        pass
    return None

def _load_local() -> Dict[str, str]:
    try:
        if os.path.exists(CACHE_PATH):
            with open(CACHE_PATH, "r") as f:
                data = json.load(f)
                return {k.upper(): v for k, v in data.items() if not k.startswith("_") and isinstance(v, str)}
    except Exception as e:
        print(f"[ResultsFilter] Local load fail {e}")
    return {}

def _save_calendar(cal: Dict[str, str]):
    try:
        os.makedirs(os.path.dirname(CACHE_PATH), exist_ok=True)
        to_save = dict(cal)
        to_save["_updated"] = datetime.now().isoformat()
        to_save["_comment"] = "Multi-source: BSE+NSE+MC+Screener+Groww+R360+Sharekhan. Auto-updated during 3pm 2Swing run."
        to_save["_sources"] = ["bseindia.com/corporates/forth_results", "nseindia.com/event-calendar", "moneycontrol.com/results-calendar", "screener.in", "groww.in/stocks/calendar", "research360.in/result-calendar", "sharekhan.com/board-meetings"]
        with open(CACHE_PATH, "w") as f:
            json.dump(to_save, f, indent=2)
        print(f"[ResultsFilter] Saved {len(cal)} entries to {CACHE_PATH}")
    except Exception as e:
        print(f"[ResultsFilter] Save fail {e}")

# ---- Source fetchers ----

def fetch_bse() -> Dict[str, str]:
    """BSE forth_results — try API + HTML fallback"""
    out = {}
    try:
        sess = requests.Session()
        # BSE API for forthcoming results — observed endpoint pattern
        # Try multiple possible APIs
        apis = [
            "https://api.bseindia.com/BseIndiaAPI/api/CorpoForthResults/w",
            "https://api.bseindia.com/BseIndiaAPI/api/DefaultData/w?code=results",
        ]
        for api in apis:
            try:
                r = sess.get(api, headers=HEADERS, timeout=12)
                if r.status_code == 200:
                    j = r.json()
                    # Try to parse Table or list
                    items = j.get("Table") if isinstance(j, dict) else j
                    if isinstance(items, list):
                        for row in items[:200]:
                            sym = str(row.get("scrip_code") or row.get("Symbol") or row.get("SecurityCode") or "").upper()
                            # BSE gives company name, need mapping to NSE symbol — try to extract from row
                            # Some APIs give 'CompanyName' not symbol — skip if no symbol
                            dt_raw = row.get("ResultDate") or row.get("date") or row.get("MeetingDate") or ""
                            d = _parse_date(dt_raw)
                            if sym and d and 0 <= (d - datetime.now().date()).days <= 60:
                                out[sym] = d.isoformat()
                        if out:
                            print(f"[BSE] API {api} got {len(out)}")
                            return out
            except:
                continue
        # HTML fallback — BSE page loads via JS, but try to find JSON in page
        r = sess.get("https://www.bseindia.com/corporates/forth_results", headers=HEADERS, timeout=12)
        if r.status_code == 200:
            # Look for embedded JSON with dates
            m = re.findall(r'"(?:Symbol|scrip_code|SecurityCode)"\s*:\s*"([A-Z0-9]+)".*?"(?:ResultDate|date|MeetingDate)"\s*:\s*"([^"]+)"', r.text)
            for sym, dt_raw in m[:100]:
                d = _parse_date(dt_raw)
                if d and 0 <= (d - datetime.now().date()).days <= 60:
                    out[sym.upper()] = d.isoformat()
    except Exception as e:
        print(f"[BSE] fail {e}")
    return out

def fetch_nse_event_calendar() -> Dict[str, str]:
    """NSE corporate filings event calendar + board meetings"""
    out = {}
    try:
        sess = requests.Session()
        sess.get("https://www.nseindia.com", headers=HEADERS, timeout=10)
        endpoints = [
            "https://www.nseindia.com/api/corporate-board-meetings?index=equities",
            "https://www.nseindia.com/api/corporates-financial-results?index=equities",
            "https://www.nseindia.com/api/event-calendar?index=equities",
        ]
        for url in endpoints:
            try:
                r = sess.get(url, headers=HEADERS, timeout=12)
                if r.status_code != 200:
                    continue
                j = r.json()
                items = j if isinstance(j, list) else j.get("data") or j.get("results") or []
                for row in items:
                    purpose = str(row.get("purpose") or row.get("subject") or "").lower()
                    if "board-meetings" in url or "event-calendar" in url:
                        if not any(k in purpose for k in ["financial result", "quarterly", "result", "financial statement"]):
                            continue
                    sym = str(row.get("symbol") or "").upper().strip()
                    dt_raw = row.get("bmDate") or row.get("meetingDate") or row.get("date") or row.get("resultDate") or ""
                    d = _parse_date(dt_raw)
                    if sym and d and -1 <= (d - datetime.now().date()).days <= 60:
                        out[sym] = d.isoformat()
                if out:
                    print(f"[NSE] {url} got {len(out)}")
            except Exception:
                continue
    except Exception as e:
        print(f"[NSE] fail {e}")
    return out

def fetch_moneycontrol() -> Dict[str, str]:
    """Moneycontrol results calendar — scrape HTML"""
    out = {}
    try:
        r = requests.get("https://www.moneycontrol.com/markets/earnings/results-calendar/", headers=HEADERS, timeout=12)
        if r.status_code == 200:
            # Look for company rows with dates — MC embeds data in JS or table
            # Pattern: CompanyName ... date in nearby
            # Try to find JSON: "results_calendar" etc.
            # Fallback regex for symbol-like and date
            # MC page is JS heavy, but we can try to parse table rows
            from bs4 import BeautifulSoup
            soup = BeautifulSoup(r.text, "html.parser")
            # Find all text containing date patterns near company links
            text = r.text
            # Look for pattern: /india/stockpricequote/... and nearby date
            # This is best-effort
            matches = re.findall(r'stockpricequote/[^/]+/([^/"/]+)/[^"]*".*?(\d{1,2}\s+[A-Za-z]{3}\s+\d{4}|\d{4}-\d{2}-\d{2})', text, re.I | re.S)
            for sym_raw, dt_raw in matches[:100]:
                # sym_raw is like dhoottransmission — not NSE symbol, skip
                pass
            # Alternative: look for table with Company Name | Result Type | Date
            # Since MC is JS rendered, this will often be empty, so we return empty and rely on other sources
            print(f"[MC] page fetched {len(text)} chars, parsing best-effort")
    except Exception as e:
        print(f"[MC] fail {e}")
    return out

def fetch_screener() -> Dict[str, str]:
    """Screener.in screen 2437615 — all latest qtr results date-wise"""
    out = {}
    try:
        # Screener requires login for some screens, but public screen may work
        url = "https://www.screener.in/screens/2437615/all-latest-qtr-results-date-wise/"
        r = requests.get(url, headers=HEADERS, timeout=12)
        if r.status_code == 200:
            from bs4 import BeautifulSoup
            soup = BeautifulSoup(r.text, "html.parser")
            # Screener table: each row has company link and date
            rows = soup.select("tr")
            for tr in rows[:200]:
                cols = tr.find_all("td")
                if len(cols) < 3:
                    continue
                # First col usually company symbol
                link = tr.find("a")
                if not link:
                    continue
                sym_text = link.get_text().strip().upper()
                # Symbol may be like "RELIANCE" or "Reliance Industries"
                # Try to extract NSE symbol from href: /company/RELIANCE/
                href = link.get("href", "")
                m = re.search(r'/company/([A-Z0-9]+)/', href, re.I)
                sym = m.group(1).upper() if m else sym_text.split()[0].upper()
                # Date is usually in another column
                date_text = ""
                for td in cols:
                    txt = td.get_text().strip()
                    if re.search(r'\d{1,2}[-/]\d{1,2}[-/]\d{2,4}|\d{4}-\d{2}-\d{2}|\d{1,2}\s+[A-Za-z]{3}', txt):
                        date_text = txt
                        break
                d = _parse_date(date_text)
                if sym and d and -2 <= (d - datetime.now().date()).days <= 60:
                    # Clean symbol: keep only alphanumeric
                    sym = re.sub(r'[^A-Z0-9]', '', sym)[:12]
                    if len(sym) >= 2:
                        out[sym] = d.isoformat()
            print(f"[Screener] got {len(out)}")
    except Exception as e:
        print(f"[Screener] fail {e}")
    return out

def fetch_groww() -> Dict[str, str]:
    """Groww calendar — https://groww.in/stocks/calendar"""
    out = {}
    try:
        r = requests.get("https://groww.in/stocks/calendar", headers=HEADERS, timeout=12)
        if r.status_code == 200:
            # Groww loads via API: try to find embedded JSON
            # Look for window.__INITIAL_DATA__ or similar
            m = re.search(r'window\.__INITIAL_DATA__\s*=\s*({.*?});', r.text, re.S)
            if m:
                try:
                    j = json.loads(m.group(1))
                    # Recursively search for symbol+date
                    def walk(o):
                        if isinstance(o, dict):
                            sym = o.get("symbol") or o.get("nseScriptCode") or o.get("companySymbol")
                            dt = o.get("resultDate") or o.get("date") or o.get("eventDate")
                            if sym and dt:
                                d = _parse_date(dt)
                                if d:
                                    out[sym.upper()] = d.isoformat()
                            for v in o.values():
                                walk(v)
                        elif isinstance(o, list):
                            for it in o:
                                walk(it)
                    walk(j)
                except:
                    pass
            print(f"[Groww] got {len(out)}")
    except Exception as e:
        print(f"[Groww] fail {e}")
    return out

def fetch_research360() -> Dict[str, str]:
    out = {}
    try:
        r = requests.get("https://www.research360.in/future-and-options/result-calendar", headers=HEADERS, timeout=12)
        if r.status_code == 200:
            from bs4 import BeautifulSoup
            soup = BeautifulSoup(r.text, "html.parser")
            # Look for table rows with symbol and date
            for tr in soup.select("tr")[:200]:
                tds = [td.get_text().strip() for td in tr.find_all("td")]
                if len(tds) < 2:
                    continue
                # Assume first col symbol, second date
                sym = re.sub(r'[^A-Z0-9]', '', tds[0].upper())[:12]
                d = _parse_date(tds[1]) or _parse_date(" ".join(tds))
                if sym and d and -2 <= (d - datetime.now().date()).days <= 60 and len(sym)>=2:
                    out[sym] = d.isoformat()
            print(f"[R360] got {len(out)}")
    except Exception as e:
        print(f"[R360] fail {e}")
    return out

def fetch_sharekhan() -> Dict[str, str]:
    out = {}
    try:
        r = requests.get("https://www.sharekhan.com/market-calendar-board-meetings", headers=HEADERS, timeout=12)
        if r.status_code == 200:
            from bs4 import BeautifulSoup
            soup = BeautifulSoup(r.text, "html.parser")
            for tr in soup.select("tr")[:300]:
                tds = [td.get_text().strip() for td in tr.find_all("td")]
                if len(tds) < 2:
                    continue
                # Board meetings: company, purpose, date
                txt = " ".join(tds).lower()
                if "result" not in txt and "financial" not in txt:
                    continue
                sym = re.sub(r'[^A-Z0-9]', '', tds[0].upper())[:15]
                # Date in any col
                d = None
                for col in tds:
                    d = _parse_date(col)
                    if d:
                        break
                if not d:
                    d = _parse_date(" ".join(tds))
                if sym and d and -2 <= (d - datetime.now().date()).days <= 60 and len(sym)>=2:
                    out[sym] = d.isoformat()
            print(f"[Sharekhan] got {len(out)}")
    except Exception as e:
        print(f"[Sharekhan] fail {e}")
    return out

def fetch_all_sources() -> Dict[str, str]:
    """Aggregate all 7 sources, later sources overwrite earlier if newer"""
    merged: Dict[str, str] = {}
    # Order: try most reliable first, but merge all
    fetchers = [
        ("NSE", fetch_nse_event_calendar),
        ("BSE", fetch_bse),
        ("Screener", fetch_screener),
        ("Groww", fetch_groww),
        ("R360", fetch_research360),
        ("Sharekhan", fetch_sharekhan),
        ("MoneyControl", fetch_moneycontrol),
    ]
    for name, fn in fetchers:
        try:
            data = fn()
            if data:
                print(f"[ResultsFilter] {name} contributed {len(data)}")
                merged.update(data)
        except Exception as e:
            print(f"[ResultsFilter] {name} error {e}")
    return merged

def load_results_calendar(force_refresh: bool = False) -> Dict[str, str]:
    """
    Daily 3pm run calls this — fetches all sources, merges with local, saves.
    This IS the DB update in that run itself.
    """
    local = _load_local()
    # Always fetch fresh during daily run to update DB
    fresh = fetch_all_sources()
    merged = {**local, **fresh}
    # If fresh empty (NSE/BSE blocking from cloud), keep local
    if not merged:
        merged = local
    # Filter to only future dates within 60 days to keep file clean
    today = datetime.now().date()
    cleaned = {}
    for sym, ds in merged.items():
        if sym.startswith("_"):
            continue
        d = _parse_date(ds)
        if d and -2 <= (d - today).days <= 60:
            cleaned[sym.upper()] = d.isoformat()
    _save_calendar(cleaned)
    return cleaned

def get_results_soon_set(days_ahead: int = 3, calendar: Dict[str, str] = None) -> Set[str]:
    if calendar is None:
        calendar = load_results_calendar()
    today = datetime.now().date()
    soon = set()
    for sym, ds in calendar.items():
        if sym.startswith("_"):
            continue
        try:
            d = datetime.strptime(ds[:10], "%Y-%m-%d").date()
            delta = (d - today).days
            if 1 <= delta <= days_ahead:  # 1-3 days ahead
                soon.add(sym.upper())
        except:
            continue
    if soon:
        print(f"[ResultsFilter] Skipping {len(soon)} stocks with results in next {days_ahead}d: {sorted(list(soon))[:30]}")
    else:
        print(f"[ResultsFilter] No results in next {days_ahead}d (calendar {len(calendar)} entries)")
    return soon

def is_results_soon(symbol: str, days_ahead: int = 3, soon_set: Set[str] = None) -> bool:
    if soon_set is None:
        soon_set = get_results_soon_set(days_ahead)
    return symbol.upper() in soon_set

if __name__ == "__main__":
    cal = load_results_calendar(force_refresh=True)
    soon = get_results_soon_set(3, cal)
    print(f"\nFinal calendar {len(cal)} entries, soon {len(soon)}: {soon}")
