#!/usr/bin/env python3
"""
stock_database.py — Unified Master Ticker Database for US Equities, NSE F&O Lot Sizes, and Swing Stocks
Provides clean access to:
  1. US NASDAQ & NYSE Equities (`data/us_tickers.txt`, 172 symbols)
  2. NSE F&O Symbols and Lot Sizes (`data/Dhan - Nse Fno Lot Size.csv`, 215 symbols)
  3. Indian Swing Stocks (`data/Swings Stocks.csv`, 962 mid/small/large cap symbols)
"""

import os
import csv
import io
import re
import json
import base64
from typing import List, Dict, Optional, Tuple

import requests

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(BASE_DIR, "data")

STOCKS_REPO = os.environ.get("STOCKS_REPO", "n2muelm/Stocks")
STOCKS_JSON_PATH = os.environ.get("STOCKS_JSON_PATH", "india/Indian_Stocks.json")
STOCKS_TXT_PATH = os.environ.get("STOCKS_TXT_PATH", "india/Indian_Symbols.txt")
INDEX_SYMBOLS = {"NIFTY", "BANKNIFTY", "FINNIFTY", "MIDCPNIFTY", "NIFTYNXT50", "SENSEX"}

def _get_data_path(filename: str) -> str:
    path = os.path.join(DATA_DIR, filename)
    if os.path.exists(path):
        return path
    # Fallback to current working directory or workspace root /home/user/data
    alt_path = os.path.join("/home/user/data", filename)
    if os.path.exists(alt_path):
        return alt_path
    return filename

# ---------------------------------------------------------------------------
# 1. US EQUITIES DATABASE (data/us_tickers.txt)
# ---------------------------------------------------------------------------
def get_us_stocks_db() -> List[str]:
    """Returns the curated list of US NASDAQ & NYSE symbols from data/us_tickers.txt."""
    path = _get_data_path("us_tickers.txt")
    symbols = []
    if os.path.exists(path):
        with open(path, "r", encoding="utf-8") as f:
            for line in f:
                s = line.strip()
                if s and not s.startswith("#"):
                    symbols.append(s.upper())
    return sorted(list(set(symbols)))

# ---------------------------------------------------------------------------
# 2. NSE F&O LOT SIZES & SYMBOLS (data/Dhan - Nse Fno Lot Size.csv)
# ---------------------------------------------------------------------------
def get_nse_fno_lot_sizes() -> Dict[str, int]:
    """
    Parses data/Dhan - Nse Fno Lot Size.csv and returns a dictionary mapping
    symbol (e.g. 'RELIANCE', 'TCS', 'BANKNIFTY') to its current lot size.
    """
    path = _get_data_path("Dhan - Nse Fno Lot Size.csv")
    lot_sizes = {}
    if not os.path.exists(path):
        return lot_sizes

    with open(path, "r", encoding="utf-8-sig", errors="ignore") as f:
        reader = csv.reader(f)
        for i, row in enumerate(reader):
            if i == 0 or len(row) < 4:
                continue
            symbol = row[2].strip().upper()
            try:
                lot = int(row[3].strip())
                lot_sizes[symbol] = lot
            except ValueError:
                continue
    return lot_sizes

def get_fno_symbols(include_indices: bool = False) -> List[str]:
    """Returns a sorted list of all NSE F&O stock symbols."""
    lot_sizes = get_nse_fno_lot_sizes()
    indices = {"NIFTY", "BANKNIFTY", "FINNIFTY", "MIDCPNIFTY", "NIFTYNXT50"}
    symbols = []
    for s in lot_sizes.keys():
        if not include_indices and s in indices:
            continue
        symbols.append(s)
    return sorted(symbols)

# ---------------------------------------------------------------------------
# 3. INDIAN SWING STOCKS DATABASE (data/Swings Stocks.csv)
# ---------------------------------------------------------------------------
def get_swings_stocks_db() -> List[Dict[str, str]]:
    """
    Parses data/Swings Stocks.csv and returns a list of dictionaries with keys:
    Name, Price, Day Price Change, Change %, Volume, P/E Ratio, Market Cap
    """
    path = _get_data_path("Swings Stocks.csv")
    records = []
    if not os.path.exists(path):
        return records

    with open(path, "r", encoding="utf-8-sig", errors="ignore") as f:
        reader = csv.DictReader(f)
        for row in reader:
            if row.get("Name"):
                records.append(dict(row))
    return records

def get_swings_symbols() -> List[str]:
    """Returns all 962 company names/symbols from Swings Stocks.csv."""
    records = get_swings_stocks_db()
    return sorted([r["Name"].strip() for r in records if r.get("Name")])


INDUSTRY_MAP_PATH = "india/indian_industry_map.csv"
NIFTY_SECTORS_PATH = "india/nifty_sectors.json"

# Official NSE basket → industry taxonomy (supplement for unmapped majors).
BASKET_TO_INDUSTRY = {
    "NIFTY PHARMA": "pharmaceuticals: major",
    "NIFTY HEALTHCARE": "healthcare services",
    "NIFTY METAL": "metals & mining",
    "NIFTY IT": "information technology services",
    "NIFTY BANK": "banks: private",
    "NIFTY PSU BANK": "banks: public",
    "NIFTY AUTO": "automobiles: oem",
    "NIFTY FMCG": "consumer staples: fmcg",
    "NIFTY REALTY": "real estate",
    "NIFTY INFRA": "infrastructure",
    "NIFTY ENERGY": "energy: oil & gas",
    "NIFTY OIL AND GAS": "energy: oil & gas",
    "NIFTY MEDIA": "media & entertainment",
    "NIFTY FINANCIAL SERVICES": "financial services",
    "NIFTY FIN SERVICE": "financial services",
    "NIFTY CONSUMER DURABLES": "consumer durables",
}

# Manual supplement for liquid NSE majors the CSV map misses (2Swing-Exp only).
# Uses the same industry taxonomy as indian_industry_map.csv.
KNOWN_INDUSTRY_SUPPLEMENT = {
    "APARINDS": "electrical products",
    "BLISSGVS": "pharmaceuticals: major",
    "WELCORP": "steel",
    "SHILPAMED": "pharmaceuticals: major",
    "E2E": "information technology services",
    "QUESS": "miscellaneous commercial services",
}


def get_indian_industry_map() -> Dict[str, str]:
    """Symbol → industry from n2muelm/Stocks (india/indian_industry_map.csv,
    1,170+ NSE symbols), supplemented by the official NIFTY sector baskets
    (india/nifty_sectors.json) for names the CSV misses. Returns {} on any
    failure — the sector layer then simply stays off (2Swing-Exp only;
    main does not use this)."""
    try:
        out: Dict[str, str] = {}
        url = f"https://api.github.com/repos/{STOCKS_REPO}/contents/{INDUSTRY_MAP_PATH}"
        headers = dict(_gh_headers())
        headers["Accept"] = "application/vnd.github.raw"
        resp = requests.get(url, headers=headers, timeout=30)
        resp.raise_for_status()
        reader = csv.DictReader(resp.text.splitlines())
        for row in reader:
            sym = (row.get("Symbol") or row.get("NSE") or "").strip().upper()
            ind = (row.get("Industry") or "").strip().lower()
            if sym and ind:
                out[sym] = ind
        print(f"[industry] {STOCKS_REPO}/{INDUSTRY_MAP_PATH}: {len(out)} symbol→industry rows")

        # Supplement: official NSE sector baskets cover majors the CSV missed
        try:
            burl = f"https://api.github.com/repos/{STOCKS_REPO}/contents/{NIFTY_SECTORS_PATH}"
            bheaders = dict(_gh_headers())
            bheaders["Accept"] = "application/vnd.github.raw"
            bresp = requests.get(burl, headers=bheaders, timeout=30)
            bresp.raise_for_status()
            baskets = json.loads(bresp.text).get("baskets") or {}
            added = 0
            for bname, info in baskets.items():
                ind = BASKET_TO_INDUSTRY.get(bname)
                if not ind:
                    continue
                for sym in (info or {}).get("stocks") or []:
                    s = str(sym).strip().upper()
                    if s and s not in out:
                        out[s] = ind
                        added += 1
            print(f"[industry] basket supplement: +{added} names")
        except Exception as exc:
            print(f"[industry] basket supplement failed: {exc}")

        # Manual supplement for known gaps (liquid majors missing from both)
        manual = 0
        for sym, ind in KNOWN_INDUSTRY_SUPPLEMENT.items():
            if sym not in out:
                out[sym] = ind
                manual += 1
        if manual:
            print(f"[industry] manual supplement: +{manual} names")
        return out
    except Exception as exc:
        print(f"[industry] map fetch failed (sector layer off): {exc}")
        return {}


def _gh_headers() -> dict:
    token = (
        os.environ.get("GH_TOKEN")
        or os.environ.get("GH_PAT_FOR_SECRETS")
        or os.environ.get("GITHUB_TOKEN")
        or ""
    ).strip()
    headers = {"User-Agent": "2Swing-universe", "Accept": "application/vnd.github+json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    return headers


def _norm_name(text: str) -> str:
    text = (text or "").upper()
    text = re.sub(r"\b(LIMITED|LTD|PVT|PRIVATE|THE|AND|&|OF|INDIA|INDIAN)\b", " ", text)
    return re.sub(r"[^A-Z0-9]", "", text)


def fetch_stocks_repo_rows() -> List[dict]:
    """Load india/Indian_Stocks.json from n2muelm/Stocks (private, via GitHub API)."""
    url = f"https://api.github.com/repos/{STOCKS_REPO}/contents/{STOCKS_JSON_PATH}"
    resp = requests.get(url, headers=_gh_headers(), timeout=30)
    resp.raise_for_status()
    payload = resp.json()
    if payload.get("encoding") == "base64" and payload.get("content"):
        raw = base64.b64decode(payload["content"]).decode("utf-8")
    else:
        raw_headers = dict(_gh_headers())
        raw_headers["Accept"] = "application/vnd.github.raw"
        raw_resp = requests.get(url, headers=raw_headers, timeout=30)
        raw_resp.raise_for_status()
        raw = raw_resp.text
    data = json.loads(raw)
    rows = data.get("stocks", data if isinstance(data, list) else [])
    print(f"[universe] {STOCKS_REPO}/{STOCKS_JSON_PATH}: {len(rows)} rows")
    return rows


def fetch_nse_equity_map() -> Tuple[Dict[str, str], Dict[str, str]]:
    """Official NSE SYMBOL → company name. Fallback: TradingView India scanner."""
    by_sym: Dict[str, str] = {}
    by_name: Dict[str, str] = {}
    nse_urls = (
        "https://nsearchives.nseindia.com/content/equities/EQUITY_L.csv",
        "https://archives.nseindia.com/content/equities/EQUITY_L.csv",
    )
    headers = {"User-Agent": "Mozilla/5.0", "Referer": "https://www.nseindia.com/"}
    text = ""
    for url in nse_urls:
        try:
            resp = requests.get(url, headers=headers, timeout=25)
            if resp.ok and "SYMBOL" in resp.text[:200]:
                text = resp.text
                break
        except Exception as exc:
            print(f"[universe] NSE list miss {url}: {exc}")
    if text:
        reader = csv.DictReader(io.StringIO(text))
        for row in reader:
            sym = (row.get("SYMBOL") or "").strip().upper()
            name = (row.get("NAME OF COMPANY") or "").strip()
            if not sym:
                continue
            by_sym[sym] = name
            by_name[_norm_name(name)] = sym
            by_name[_norm_name(sym)] = sym
        print(f"[universe] NSE equity list: {len(by_sym)} official tickers")
        return by_sym, by_name

    print("[universe] NSE CSV blocked — falling back to TradingView India scanner")
    try:
        payload = {
            "filter": [
                {"left": "exchange", "operation": "equal", "right": "NSE"},
                {"left": "type", "operation": "equal", "right": "stock"},
            ],
            "columns": ["name", "description"],
            "range": [0, 4000],
            "markets": ["india"],
        }
        resp = requests.post(
            "https://scanner.tradingview.com/india/scan",
            json=payload,
            timeout=30,
            headers={"User-Agent": "Mozilla/5.0", "Content-Type": "application/json"},
        )
        resp.raise_for_status()
        for row in resp.json().get("data", []):
            vals = row.get("d") or []
            if len(vals) < 2 or not vals[0]:
                continue
            sym = str(vals[0]).replace("NSE:", "").strip().upper()
            name = str(vals[1] or "")
            by_sym[sym] = name
            by_name[_norm_name(name)] = sym
            by_name[_norm_name(sym)] = sym
        print(f"[universe] TradingView NSE map: {len(by_sym)} tickers")
    except Exception as exc:
        print(f"[universe] TV scanner fallback failed: {exc}")
    return by_sym, by_name


def resolve_stocks_to_nse(rows: List[dict], by_sym: Dict[str, str], by_name: Dict[str, str]) -> List[str]:
    """Map Stocks Symbol/Company (often mashed names) onto official NSE tickers."""
    resolved = []
    exact = name_hit = missed = 0
    for row in rows:
        if row.get("IsIndex") is True:
            continue
        raw = (row.get("Symbol") or "").strip().upper()
        if raw in INDEX_SYMBOLS:
            continue
        company = row.get("Company") or row.get("Swings_Name") or ""
        if raw in by_sym:
            resolved.append(raw)
            exact += 1
            continue
        hit = by_name.get(_norm_name(company)) or by_name.get(_norm_name(raw))
        if hit:
            resolved.append(hit)
            name_hit += 1
            continue
        missed += 1
    unique = sorted(set(resolved))
    print(
        f"[universe] mapped exact={exact} name={name_hit} miss={missed} "
        f"unique_nse={len(unique)}"
    )
    return unique



POOLS_UNION_PATH = os.environ.get("POOLS_UNION_PATH", "india/pools_union.json")


def fetch_pools_union() -> dict:
    """india/pools_union.json — 2026-08-23 deduped master watchlist
    (standard + liquidity + midsmall + overlay144, with groups/sectors)."""
    url = f"https://api.github.com/repos/{STOCKS_REPO}/contents/{POOLS_UNION_PATH}"
    resp = requests.get(url, headers=_gh_headers(), timeout=30)
    resp.raise_for_status()
    payload = resp.json()
    if payload.get("encoding") == "base64" and payload.get("content"):
        raw = base64.b64decode(payload["content"]).decode("utf-8")
    else:
        raw_headers = dict(_gh_headers())
        raw_headers["Accept"] = "application/vnd.github.raw"
        raw_resp = requests.get(url, headers=raw_headers, timeout=30)
        raw_resp.raise_for_status()
        raw = raw_resp.text
    return json.loads(raw)


def get_union_pool_symbols() -> List[str]:
    """Shared DB across all swing repos (user, 23 Aug 2026). Empty list on failure."""
    try:
        u = fetch_pools_union()
        syms = sorted((u.get("symbol") or {}).keys())
        if syms:
            print(f"[universe] pools_union: {len(syms)} NSE symbols (rev {u.get('rev', 1)})")
            return syms
    except Exception as exc:
        print(f"[universe] pools_union fetch failed: {exc}")
    return []

def get_nse_scan_symbols() -> List[str]:
    """
    Primary 2Swing universe: pools_union master watchlist (user, 23 Aug 2026 —
    shared across all swing repos). Falls back: Stocks Indian master → local F&O.
    Filter criteria frozen — this only refreshes WHICH stocks reach the filters.
    """
    union = get_union_pool_symbols()
    if union:
        return union
    try:
        rows = fetch_stocks_repo_rows()
        by_sym, by_name = fetch_nse_equity_map()
        if rows and by_sym:
            symbols = resolve_stocks_to_nse(rows, by_sym, by_name)
            if symbols:
                return symbols
    except Exception as exc:
        print(f"[universe] Stocks repo fetch failed: {exc}")

    local = []
    try:
        local.extend(get_fno_symbols(include_indices=False))
    except Exception:
        pass
    print(f"[universe] fallback local F&O symbols: {len(local)}")
    return sorted(set(local))


def get_cash_volume_symbols() -> List[str]:
    """1Pre-Exp universe: n2muelm/Stocks india/cash_volume_symbols.txt — all
    cash stocks with daily volume > 100k (Chartink export, user-provided
    22 Aug 2026). Loaded via the GitHub contents API (repo is private; works
    in Actions where GH_TOKEN is set). Empty list on any failure."""
    path = os.environ.get("CASH_VOLUME_PATH", "india/cash_volume_symbols.txt")
    url = f"https://api.github.com/repos/{STOCKS_REPO}/contents/{path}"
    try:
        resp = requests.get(url, headers=_gh_headers(), timeout=30)
        resp.raise_for_status()
        payload = resp.json()
        raw = ""
        if payload.get("encoding") == "base64" and payload.get("content"):
            raw = base64.b64decode(payload["content"]).decode("utf-8")
        else:
            raw_headers = dict(_gh_headers())
            raw_headers["Accept"] = "application/vnd.github.raw"
            raw_resp = requests.get(url, headers=raw_headers, timeout=30)
            raw_resp.raise_for_status()
            raw = raw_resp.text
        syms = [
            line.strip().upper()
            for line in raw.splitlines()
            if line.strip() and all(ch.isalnum() or ch in "&-" for ch in line.strip())
        ]
        syms = sorted(set(syms))
        print(f"[universe] {STOCKS_REPO}/{path}: {len(syms)} cash volume symbols")
        return syms
    except Exception as exc:
        print(f"[universe] cash-volume list fetch failed: {exc}")
        return []


if __name__ == "__main__":
    us_syms = get_us_stocks_db()
    fno_lots = get_nse_fno_lot_sizes()
    swing_recs = get_swings_stocks_db()
    print(f"✅ US Stocks DB: {len(us_syms)} symbols loaded.")
    print(f"✅ NSE F&O DB: {len(fno_lots)} F&O symbols loaded.")
    print(f"✅ Indian Swings DB: {len(swing_recs)} swing stocks loaded.")
    live = get_nse_scan_symbols()
    print(f"✅ Live n2muelm/Stocks NSE universe: {len(live)} symbols. sample={live[:8]}")
