"""
chartink_to_tradingview.py
---------------------------------
Pull the stock list from a Chartink Atlas scan (VCP - JohnXWick) and push
it into one or more TradingView accounts' dedicated custom watchlist named
"2Swing".

This repo intentionally uses a custom watchlist, not colored flags, so it
won't disturb the user's existing red/blue/yellow flagged instruments.

TradingView labels use TVWLFORMAT:
    🟢 BUY Q: 219 || SL: 22 || SL ₹: 1852 || ₹ 1875

For Chartink swing candidates, entries are treated as BUY setups. The script
uses the latest daily close as price, that candle's low as SL price, and
quantity = RISK_APPETITE / SL points.

The GitHub Actions workflow is manual-only.
"""

from __future__ import annotations

import os
import re
import sys
import json
import math
import time
from datetime import date, datetime, timedelta, timezone

import requests
import yfinance as yf
from bs4 import BeautifulSoup

# ============================== CONFIG ================================== #

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
ACCOUNTS_FILE = os.environ.get("ACCOUNTS_FILE", os.path.join(SCRIPT_DIR, "accounts.json"))

# Default exchange prefix for symbols coming back from Chartink (NSE codes).
DEFAULT_EXCHANGE = os.environ.get("DEFAULT_EXCHANGE", "NSE")

# ---- Telegram notifications (optional) ----
# If both of these are set, a summary message is sent to your Telegram chat
# at the end of every run (success or failure). Leave blank to disable.
# Get these by creating a bot via @BotFather and finding your chat id via
# https://api.telegram.org/bot<TOKEN>/getUpdates (see README for full steps).
TELEGRAM_BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "")
TELEGRAM_CHAT_ID = os.environ.get("TELEGRAM_CHAT_ID", "")

# TVWLFORMAT used for TradingView section labels and Telegram lines.
# Long:  🟢 BUY Q: 219 || SL: 22 || SL ₹: 1852 || ₹ 1875
# Short: 🔴 SELL Q: 219 || SL: 22 || SL ₹: 1852 || ₹ 1875
TVWLFORMAT_NAME = "TVWLFORMAT"
TRADINGVIEW_WATCHLIST_NAME = os.environ.get("TV_WATCHLIST_NAME", "2Swing")
RISK_APPETITE = float(os.environ.get("RISK_APPETITE", "5000"))
# Risk per TradingView account: Account 1 = ₹5,000, Account 2 = ₹1,000.
RISK_ACCOUNT1 = float(os.environ.get("RISK_ACCOUNT1", "5000"))
RISK_ACCOUNT2 = float(os.environ.get("RISK_ACCOUNT2", "1000"))
TV_SEPARATOR_MARK = "🔶"
TV_SEPARATOR_LEN = 22


def tv_separator(index: int = 0) -> str:
    """TradingView drops duplicate ### lines, so each bar is a unique length."""
    return "###" + (TV_SEPARATOR_MARK * (TV_SEPARATOR_LEN + int(index)))

# ========================================================================= #


def _telegram_chunks(text: str, limit: int = 3500) -> list[str]:
    """Telegram hard-limit is 4096 chars; split safely at line boundaries."""
    chunks = []
    current = ""
    for line in text.splitlines():
        candidate = current + ("\n" if current else "") + line
        if len(candidate) > limit:
            if current:
                chunks.append(current)
            current = line
        else:
            current = candidate
    if current:
        chunks.append(current)
    return chunks or [text]


def send_telegram_message(text: str) -> None:
    """Send a plain-text message to TELEGRAM_CHAT_ID via TELEGRAM_BOT_TOKEN.
    Does nothing (but logs why) if either is not configured. Never raises -
    a failed notification should never break the actual sync."""
    if not TELEGRAM_BOT_TOKEN or not TELEGRAM_CHAT_ID:
        print("[telegram] Skipped - TELEGRAM_BOT_TOKEN and/or TELEGRAM_CHAT_ID "
              "is not set (notifications are optional/disabled).")
        return
    try:
        url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage"
        chunks = _telegram_chunks(text)
        for idx, chunk in enumerate(chunks, start=1):
            prefix = f"({idx}/{len(chunks)})\n" if len(chunks) > 1 else ""
            resp = requests.post(url, data={
                "chat_id": TELEGRAM_CHAT_ID,
                "text": prefix + chunk,
                "disable_web_page_preview": True,
            }, timeout=15)
            if resp.ok:
                print(f"[telegram] Message chunk {idx}/{len(chunks)} sent successfully.")
            else:
                print(f"[telegram] Failed chunk {idx}/{len(chunks)}: {resp.status_code} {resp.text}")
    except Exception as e:
        print(f"[telegram] Failed to send message: {e}")


def load_config() -> dict:
    """
    Load multi-account config from accounts.json if present, otherwise build
    an equivalent single-account config from environment variables (backward
    compatible with earlier single-account versions of this script).
    """
    if os.path.exists(ACCOUNTS_FILE):
        with open(ACCOUNTS_FILE) as f:
            cfg = json.load(f)
        # 15-Sep fix (plumbing only — no condition touched): accounts.json may be
        # the plain ARRAY form ([{label, session_id, sessionid_sign, ...}, ...])
        # — wrap into dict form + normalise keys (label->name,
        # sessionid_sign->session_id_sign) so push_to_account can use it.
        if isinstance(cfg, list):
            cfg = {"accounts": cfg}
        cfg.setdefault("chartink", {})
        for _a in cfg.setdefault("accounts", []):
            if not isinstance(_a, dict):
                continue
            _a.setdefault("name", _a.get("label", "TV account"))
            _a.setdefault("session_id_sign", _a.get("sessionid_sign", ""))
        cfg["chartink"].setdefault("dashboard_id", "447848")
        cfg["chartink"].setdefault("widget_name", "Swing - JohnXWick")
        cfg.setdefault("default_exchange", DEFAULT_EXCHANGE)
        return merge_env_tradingview_accounts(cfg)

    print(f"[config] No accounts.json found at {ACCOUNTS_FILE} - "
          f"falling back to single-account mode via environment variables.")
    cfg = {
        "chartink": {
            "dashboard_id": os.environ.get("CHARTINK_DASHBOARD_ID", "447848"),
            "widget_name": os.environ.get("CHARTINK_WIDGET_NAME", "Swing - JohnXWick"),
            "email": os.environ.get("CHARTINK_EMAIL", ""),
            "password": os.environ.get("CHARTINK_PASSWORD", ""),
        },
        "default_exchange": DEFAULT_EXCHANGE,
        "accounts": [],
    }
    return merge_env_tradingview_accounts(cfg)


def merge_env_tradingview_accounts(cfg: dict) -> dict:
    """Append extra TradingView accounts from GitHub secrets/env vars.

    This keeps the existing ACCOUNTS_JSON flow working while allowing us to
    add TV_SESSIONID_2 / TV_SESSIONID_SIGN_2 without rewriting the encrypted
    ACCOUNTS_JSON secret. Duplicate session IDs are ignored.
    """
    cfg.setdefault("accounts", [])
    seen_session_ids = {a.get("session_id") for a in cfg["accounts"] if a.get("session_id")}

    for idx in range(1, 11):
        sid = os.environ.get("TV_SESSIONID" if idx == 1 else f"TV_SESSIONID_{idx}")
        sign = os.environ.get("TV_SESSIONID_SIGN" if idx == 1 else f"TV_SESSIONID_SIGN_{idx}")
        if not sid or sid in seen_session_ids:
            continue
        cfg["accounts"].append({
            "name": f"TV account {idx}",
            "enabled": True,
            "tv_domain": "www.tradingview.com",
            "session_id": sid,
            "session_id_sign": sign or "",
            "target": "custom",
            "watchlist_name": TRADINGVIEW_WATCHLIST_NAME,
            "mode": "replace",
        })
        seen_session_ids.add(sid)

    return cfg



# ------------------------------ Chartink ---------------------------------- #

def chartink_login(session: requests.Session, email: str, password: str) -> None:
    """Optional: authenticate to Chartink so the scan runs under your account."""
    login_page = session.get("https://chartink.com/login")
    soup = BeautifulSoup(login_page.text, "html.parser")
    csrf = soup.select_one('[name="csrf-token"]')["content"]
    session.headers["x-csrf-token"] = csrf

    payload = {"email": email, "password": password}
    resp = session.post("https://chartink.com/login", data=payload, headers={
        "Referer": "https://chartink.com/login",
    })
    resp.raise_for_status()
    print("[chartink] Logged in as", email)


def get_chartink_symbols(dashboard_id: str, widget_name: str, email: str = "", password: str = "") -> list[str]:
    """
    Load the Atlas dashboard page, find the widget whose name matches
    `widget_name`, extract its ready-to-run "query" string, then POST that
    query to /widget/process to get the current list of matching symbols.

    NOTE: We deliberately pull from the Atlas DASHBOARD WIDGET rather than
    any standalone screener page. Chartink can have two separately-saved
    scans that happen to share an identical display name but different
    filter logic - only the dashboard widget's results are guaranteed to
    match what you visually see on your Atlas dashboard / CSV exports.
    """
    dashboard_url = f"https://chartink.com/dashboard/{dashboard_id}"

    session = requests.Session()
    session.headers.update({
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                      "(KHTML, like Gecko) Chrome/124.0 Safari/537.36",
    })

    if email and password:
        chartink_login(session, email, password)

    page = session.get(dashboard_url)
    page.raise_for_status()
    html_text = page.text

    # csrf token (needed as a header on the POST)
    csrf_match = re.search(r'name="csrf-token"\s+content="([^"]+)"', html_text)
    if not csrf_match:
        raise RuntimeError("Could not find csrf-token on the Chartink dashboard page. "
                            "The page structure may have changed.")
    csrf_token = csrf_match.group(1)

    # The dashboard's Vue component embeds all its widgets as a single JSON
    # array in a `:widgets="[...]"` attribute (HTML-escaped). Extract and
    # parse it properly rather than regex-scraping individual fields - this
    # is far more robust to Chartink changing unrelated parts of the page.
    widgets_match = re.search(r':widgets="(\[.*?\])"\s', html_text, re.S)
    if not widgets_match:
        raise RuntimeError(
            "Could not find the dashboard's widgets data on the page. "
            "The page structure may have changed, or this dashboard_id is wrong/private."
        )
    widgets_json = _html_unescape(widgets_match.group(1))
    widgets = json.loads(widgets_json)

    matching_widgets = [w for w in widgets if (w.get("name") or "").strip().lower() == widget_name.strip().lower()]
    if not matching_widgets:
        matching_widgets = [w for w in widgets if any(k in (w.get("name") or "").lower() for k in ("swing - johnxwick", "vcp - johnxwick", "swing"))]
        if matching_widgets:
            print(f"[chartink] Notice: '{widget_name}' not found exact, auto-selected widget '{matching_widgets[0].get('name')}' on dashboard {dashboard_id}.")
        else:
            available = sorted({w.get("name") for w in widgets if w.get("name")})
            raise RuntimeError(
                f"No widget named '{widget_name}' found on dashboard {dashboard_id}. "
                f"Widgets available on this dashboard: {available}"
            )
    if len(matching_widgets) > 1:
        print(f"[chartink] WARNING: {len(matching_widgets)} widgets are named '{widget_name}' "
              f"on this dashboard - using the first one (id={matching_widgets[0].get('id')}).")
    widget = matching_widgets[0]

    query = widget.get("query")
    if not query:
        raise RuntimeError(
            f"Widget '{widget_name}' (id={widget.get('id')}) has no 'query' field to run. "
            f"It may be a chart/summary widget rather than a table/stock-list widget."
        )

    headers = {
        "x-csrf-token": csrf_token,
        "x-requested-with": "XMLHttpRequest",
        "Referer": dashboard_url,
    }

    resp = session.post("https://chartink.com/widget/process", headers=headers, data={"query": query})
    resp.raise_for_status()
    result = resp.json()

    if isinstance(result, dict) and result.get("error"):
        raise RuntimeError(f"Chartink widget error: {result['error']}")

    symbols = list(result.get("groups", []))
    print(f"[chartink] Widget '{widget_name}' (dashboard {dashboard_id}) "
          f"returned {len(symbols)} symbols: {symbols}")
    return symbols


def _html_unescape(text: str) -> str:
    """Small local wrapper so we don't need a second import just for this."""
    import html as _html
    return _html.unescape(text)


def to_tv_symbols(nse_codes: list[str], exchange: str) -> list[str]:
    """Prefix raw NSE codes with an exchange, e.g. RELIANCE -> NSE:RELIANCE."""
    return [f"{exchange}:{code}" for code in nse_codes]


def action_dot(action: str) -> str:
    return "🟢" if action.upper() == "BUY" else "🔴"


def round_up_to_10(value: float) -> int:
    """Conservative long entry display: round price up to nearest integer unit rupee."""
    import math
    return int(math.ceil(float(value)))


def round_down_to_10(value: float) -> int:
    """Conservative long SL: round down to nearest integer unit rupee."""
    import math
    return int(math.floor(float(value)))


def floor_qty_to_10(value: float) -> int:
    """Conservative quantity: round down to nearest 10 shares."""
    return int(float(value) // 10 * 10)


def get_ema_support_sl(price: float, ema10: float, ema20: float, ema50: float, buffer: float = 0.995) -> float:
    """
    Standardized Non-Intraday Protective Stop Loss Rule:
    - If close > EMA 10 -> SL is EMA 20 * buffer
    - If close > EMA 20 (and <= EMA 10) -> SL is EMA 50 * buffer
    - Otherwise -> fallback to EMA 50 * buffer or close * 0.95
    """
    if price > ema10 and ema20 > 0:
        sl = ema20 * buffer
    elif price > ema20 and ema50 > 0:
        sl = ema50 * buffer
    elif ema50 > 0:
        sl = ema50 * buffer
    else:
        sl = price * 0.95

    if (price - sl) / price < 0.015:
        sl = price * 0.985
    return sl


def conservative_long_rounding(price: float, sl_price: float, risk: float) -> tuple[float, float, float, int]:
    sl_points = math.ceil(abs(float(price) - float(sl_price)))
    qty = floor_qty_to_10(risk / sl_points) if sl_points > 0 else 0
    return price, sl_price, sl_points, qty


def format_tvwl_line(action: str, qty: int, sl_points: float, sl_price: float, price: float, candle: str, buildup: str = None) -> str:
    """TVWLFORMAT: compact label used in TradingView watchlists.

    `candle` is a real last-bar classification (DOJI / BULL / BEAR) computed in
    get_swing_trade_rows - not a fake value derived from SL-point parity.
    """
    tag = f"⭐ {buildup} • {candle} [VCP COIL]" if buildup else f"{candle} [VCP COIL]"
    return f"⭐⭐ {action_dot(action)} {action.upper()} Q {int(qty)} • SL {int(sl_points)} • SL ₹ {int(sl_price)} • ₹ {int(price)} • {tag}"


def tradingview_sync_time_section() -> str:
    ist_now = datetime.now(timezone.utc) + timedelta(hours=5, minutes=30)
    return f"###Last updated: {ist_now.strftime('%d.%m.%y %I:%M %p IST')}"


def _yf_download_quiet(pending, yf_kwargs):
    """yf.download wrapper that suppresses yfinance's noisy
    '$TICKER.NS: No data found, symbol may be delisted' stderr spam
    (false positives for valid NSE tickers it can't resolve) while still
    surfacing real errors/warnings to stderr."""
    import io, contextlib, sys
    buf = io.StringIO()
    with contextlib.redirect_stderr(buf):
        data = yf.download(pending, **yf_kwargs)
    for line in buf.getvalue().splitlines():
        low = line.lower()
        if "no data found" in low or "may be delisted" in low:
            continue
        if line.strip():
            print(line, file=sys.stderr)
    return data


def get_swing_trade_rows(tv_symbols: list[str]) -> dict[str, dict]:
    """Build BUY trade details for Chartink swing symbols.

    For swing candidates, the script uses the latest daily close as price and
    that candle's low as SL price. Quantity is based on fixed risk.
    """
    if not tv_symbols:
        return {}

    yahoo_symbols = []
    tv_to_yahoo = {}
    for tv_symbol in tv_symbols:
        clean = tv_symbol.split(":", 1)[-1]
        yahoo = f"{clean}.NS"
        yahoo_symbols.append(yahoo)
        tv_to_yahoo[tv_symbol] = yahoo

    data = _yf_download_quiet(yahoo_symbols, dict(period="15d", interval="1d", group_by="ticker", progress=False, threads=True))
    rows = {}
    for tv_symbol, yahoo in tv_to_yahoo.items():
        try:
            if len(yahoo_symbols) == 1:
                df = data.dropna(subset=["Close", "Low"])
            else:
                df = data[yahoo].dropna(subset=["Close", "Low"])
            if df.empty:
                print(f"[market-data] No Yahoo data for {tv_symbol}; using symbol without TVWLFORMAT label.")
                continue

            c_s = df["Close"]
            ema10 = float(c_s.ewm(span=10, adjust=False).mean().iloc[-1])
            ema20 = float(c_s.ewm(span=20, adjust=False).mean().iloc[-1])
            ema50 = float(c_s.ewm(span=50, adjust=False).mean().iloc[-1])
            last = df.iloc[-1]
            raw_price = float(last["Close"])
            raw_sl_price = get_ema_support_sl(raw_price, ema10, ema20, ema50)
            price, sl_price, sl_points, qty = conservative_long_rounding(raw_price, raw_sl_price, RISK_APPETITE)
            if qty <= 0:
                print(f"[market-data] Skipping {tv_symbol}: rounded qty=0 after conservative rounding")
                continue

            c0 = float(df['Close'].iloc[-1])
            o0 = float(df['Open'].iloc[-1]) if 'Open' in df.columns else c0
            v0 = float(df['Volume'].iloc[-1]) if 'Volume' in df.columns else 0
            c1 = float(df['Close'].iloc[-2]) if len(df) >= 2 else c0
            v1 = max(1.0, float(df['Volume'].iloc[-2])) if 'Volume' in df.columns and len(df) >= 2 else 1.0

            vol_expansion = (v0 >= v1 * 1.10)
            buildup_val = None
            if c0 > o0 and c0 > c1 and vol_expansion and c0 > ema10 and ema10 > ema20:
                buildup_val = "Long Buildup"
            elif c0 < o0 and c0 < c1 and vol_expansion and c0 < ema10 and ema10 < ema20:
                buildup_val = "Short Buildup"

            h0 = float(df['High'].iloc[-1]) if 'High' in df.columns else c0
            l0 = float(df['Low'].iloc[-1]) if 'Low' in df.columns else c0
            rng = h0 - l0
            if rng <= 0:
                candle_val = "DOJI"
            else:
                body = abs(c0 - o0)
                br = body / rng
                candle_val = "DOJI" if br <= 0.2 else ("BULL" if c0 > o0 else "BEAR")

            rows[tv_symbol] = {
                "symbol": tv_symbol,
                "clean_symbol": tv_symbol.split(":", 1)[-1],
                "action": "BUY",
                "price": price,
                "raw_price": raw_price,
                "sl_price": sl_price,
                "raw_sl_price": raw_sl_price,
                "sl": sl_points,
                "qty": qty,
                "buildup": buildup_val,
                "candle": candle_val,
                "tvwl_line": format_tvwl_line("BUY", qty, sl_points, sl_price, price, candle_val, buildup_val),
            }
        except Exception as e:
            print(f"[market-data] Failed for {tv_symbol}: {e}")
    return rows


def build_2swing_watchlist_symbols(
    tv_symbols: list[str], trade_rows: dict[str, dict], risk: float = RISK_APPETITE
) -> list[str]:
    """Create the 2Swing custom watchlist payload using TVWLFORMAT labels,
    with quantity re-sized for the given per-account risk."""
    final_list = [tradingview_sync_time_section(), f"###₹{int(risk)} RISK PER STOCK", "###SWING PICKS"]
    for tv_symbol in tv_symbols:
        row = trade_rows.get(tv_symbol)
        if row:
            sl_points = float(row.get("sl") or 0)
            if sl_points > 0:
                row = dict(row)
                row["qty"] = floor_qty_to_10(risk / sl_points)
                row["tvwl_line"] = format_tvwl_line(
                    row.get("action", "BUY"), row["qty"], row["sl"],
                    row["sl_price"], row["price"], row.get("candle"), row.get("buildup"),
                )
            final_list.append(f"###{row['tvwl_line']}")
        final_list.append(tv_symbol)
    total_stocks = sum(1 for l in final_list if not l.startswith("###"))
    final_list[0] = f"{final_list[0]} · Total Stocks {total_stocks}"
    return final_list


# --------------------------- TradingView API calls ------------------------ #

def tv_headers(domain: str, session_id: str, session_id_sign: str = "") -> dict:
    cookie = f"sessionid={session_id}"
    if session_id_sign:
        cookie += f"; sessionid_sign={session_id_sign}"
    return {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                      "(KHTML, like Gecko) Chrome/124.0 Safari/537.36",
        "Cookie": cookie,
        "Origin": f"https://{domain}",
        "Referer": f"https://{domain}/",
        "x-requested-with": "XMLHttpRequest",
    }


def tv_get_or_create_custom_watchlist_id(
    domain: str,
    session_id: str,
    session_id_sign: str,
    watchlist_name: str,
    existing_watchlist_id: str = "",
) -> str:
    """Find or create a custom TradingView watchlist by name."""
    headers = tv_headers(domain, session_id, session_id_sign)

    if existing_watchlist_id:
        return existing_watchlist_id

    list_resp = requests.get(f"https://{domain}/api/v1/symbols_list/custom/", headers=headers, timeout=20)
    list_resp.raise_for_status()
    for watchlist in list_resp.json():
        if watchlist.get("name") == watchlist_name:
            return str(watchlist.get("id"))

    create_resp = requests.post(
        f"https://{domain}/api/v1/symbols_list/custom/",
        headers=headers,
        json={"name": watchlist_name, "symbols": []},
        timeout=20,
    )
    create_resp.raise_for_status()
    created = create_resp.json()
    print(f"[tradingview] Created custom watchlist '{watchlist_name}' with ID {created.get('id')}")
    return str(created.get("id"))


def tv_get_list_url(domain: str, target: str, watchlist_id: str = "") -> str:
    if target == "red":
        return f"https://{domain}/api/v1/symbols_list/colored/red/"
    elif target == "custom":
        if not watchlist_id:
            raise ValueError("watchlist_id must be set when target='custom'")
        return f"https://{domain}/api/v1/symbols_list/custom/{watchlist_id}/"
    else:
        raise ValueError("target must be 'red' or 'custom'")


def tv_get_current_symbols(domain: str, session_id: str, session_id_sign: str, target: str, watchlist_id: str = "") -> list[str]:
    url = tv_get_list_url(domain, target, watchlist_id)
    resp = requests.get(url, headers=tv_headers(domain, session_id, session_id_sign))
    resp.raise_for_status()
    data = resp.json()
    return data.get("symbols", [])


def tv_replace_symbols(domain: str, session_id: str, session_id_sign: str, target: str, symbols: list[str], watchlist_id: str = "") -> dict:
    url = tv_get_list_url(domain, target, watchlist_id) + "replace/?unsafe=true"
    resp = requests.post(url, headers=tv_headers(domain, session_id, session_id_sign), json=symbols)
    resp.raise_for_status()
    return resp.json() if resp.text else {}


def tv_append_symbols(domain: str, session_id: str, session_id_sign: str, target: str, symbols: list[str], watchlist_id: str = "") -> dict:
    url = tv_get_list_url(domain, target, watchlist_id) + "append/"
    resp = requests.post(url, headers=tv_headers(domain, session_id, session_id_sign), json=symbols)
    resp.raise_for_status()
    return resp.json() if resp.text else {}


def push_to_account(account: dict, symbols: list[str]) -> dict:
    """Pushes `symbols` into one TradingView account's list. Returns a small
    summary dict describing what happened, used to build the Telegram
    notification at the end of the run."""
    name = account.get("name", "unnamed account")
    session_id = account.get("session_id", "")
    session_id_sign = account.get("session_id_sign", "")
    domain = account.get("tv_domain", "www.tradingview.com")
    watchlist_name = account.get("watchlist_name") or TRADINGVIEW_WATCHLIST_NAME
    watchlist_id = account.get("watchlist_id", "")

    # This repo always writes to the dedicated 2Swing custom watchlist.
    target = "custom"
    mode = os.environ.get("TV_MODE", "replace")

    if not session_id or session_id.startswith("PASTE_"):
        msg = "SKIPPED - session_id is not set. Fill it in accounts.json for this account."
        print(f"[tradingview:{name}] {msg}")
        return {"name": name, "status": "skipped", "message": msg}

    watchlist_id = tv_get_or_create_custom_watchlist_id(domain, session_id, session_id_sign, watchlist_name, watchlist_id)
    print(f"[tradingview:{name}] Fetching current '{watchlist_name}' watchlist (ID: {watchlist_id}) ...")
    current = tv_get_current_symbols(domain, session_id, session_id_sign, target, watchlist_id)
    print(f"[tradingview:{name}] Current list has {len(current)} symbols.")

    # "append" mode: only push symbols not already present (avoids duplicates),
    # keep everything else untouched.
    if mode == "append":
        new_symbols = [s for s in symbols if s not in current]
        if not new_symbols:
            msg = "Nothing new to add - all scan symbols are already in the list."
            print(f"[tradingview:{name}] {msg}")
            return {"name": name, "status": "ok", "message": msg}

        result = tv_append_symbols(domain, session_id, session_id_sign, target, new_symbols, watchlist_id)
        print(f"[tradingview:{name}] Appended {len(new_symbols)} new symbols: {new_symbols}")
        print(f"[tradingview:{name}] Response: {result}")
        return {"name": name, "status": "ok", "message": f"Appended {len(new_symbols)} new symbols"}

    # Default: replace the whole 2Swing watchlist. This is the normal 2Swing
    # behaviour and also the safe fallback for any unrecognised TV_MODE value,
    # so 2Swing is never disturbed.
    result = tv_replace_symbols(domain, session_id, session_id_sign, target, symbols, watchlist_id)
    plain_count = len([s for s in symbols if not (isinstance(s, str) and s.startswith("###"))])
    print(f"[tradingview:{name}] Replaced '{watchlist_name}' with {plain_count} symbols using {TVWLFORMAT_NAME}. Response: {result}")
    return {"name": name, "status": "ok", "message": f"{watchlist_name}: {plain_count} symbols set"}


def main():
    run_started = datetime.now()
    print(f"=== Chartink -> TradingView sync started at {run_started} ===")
    cfg = load_config()

    chartink_cfg = cfg.get("chartink", {})
    widget_name = chartink_cfg.get("widget_name", "Swing - JohnXWick")

    try:
        nse_codes = get_chartink_symbols(
            chartink_cfg.get("dashboard_id", "447848"),
            widget_name,
            chartink_cfg.get("email", ""),
            chartink_cfg.get("password", ""),
        )
    except Exception as e:
        print(f"[chartink] ERROR: {e}")
        send_telegram_message(
            f"❌ Chartink -> TradingView sync FAILED\n"
            f"{run_started.strftime('%d %b %Y, %I:%M %p')}\n\n"
            f"Could not fetch Chartink scan '{widget_name}':\n{e}"
        )
        return

    if not nse_codes:
        print("[chartink] No symbols matched the scan right now. Exiting.")
        send_telegram_message(
            f"ℹ️ Chartink -> TradingView sync\n"
            f"{run_started.strftime('%d %b %Y, %I:%M %p')}\n\n"
            f"'{widget_name}' returned 0 symbols today - nothing was pushed."
        )
        return

    exchange = cfg.get("default_exchange", DEFAULT_EXCHANGE)
    tv_symbols = to_tv_symbols(nse_codes, exchange)
    trade_rows = get_swing_trade_rows(tv_symbols)
    # Default payload (Account-1 risk) used for any push without explicit risk
    tv_watchlist_symbols = build_2swing_watchlist_symbols(tv_symbols, trade_rows, RISK_ACCOUNT1)

    accounts = cfg.get("accounts", [])
    enabled_accounts = [a for a in accounts if a.get("enabled", True)]
    if not enabled_accounts:
        print("[tradingview] No enabled accounts configured in accounts.json. Nothing to push.")
        send_telegram_message(
            f"⚠️ Chartink -> TradingView sync\n"
            f"{run_started.strftime('%d %b %Y, %I:%M %p')}\n\n"
            f"'{widget_name}' found {len(nse_codes)} symbols, but no enabled TradingView "
            f"accounts are configured, so nothing was pushed."
        )
        return

    print(f"[tradingview] Pushing to {len(enabled_accounts)} enabled account(s): "
          f"{[a.get('name', '?') for a in enabled_accounts]}")

    account_results = []
    for idx, account in enumerate(enabled_accounts):
        # Account 1 = ₹5,000, Account 2+ = ₹1,000 (per-account risk sizing)
        risk = RISK_ACCOUNT2 if idx > 0 else RISK_ACCOUNT1
        symbols = (
            tv_watchlist_symbols if idx == 0
            else build_2swing_watchlist_symbols(tv_symbols, trade_rows, risk)
        )
        try:
            account_results.append(push_to_account(account, symbols))
        except Exception as e:
            print(f"[tradingview:{account.get('name', '?')}] ERROR: {e}")
            account_results.append({"name": account.get("name", "?"), "status": "error", "message": str(e)})

    print("=== Done ===")

    # Build and send a single Telegram summary for this run.
    status_icons = {"ok": "✅", "skipped": "⏭️", "error": "❌"}
    lines = [
        f"2SWING • CHARTINK VCP BREAKOUT",
        "",
    ]
    for idx, tv_symbol in enumerate(tv_symbols, start=1):
        row = trade_rows.get(tv_symbol)
        clean = tv_symbol.split(":", 1)[-1]
        if row:
            lines.append(f"{idx:02d}. 🟢 {clean} • Q {int(row['qty'])} • SL {int(row['sl'])} • SL ₹{int(row['sl_price'])} • ₹{int(row['price'])}")
        else:
            lines.append(f"{idx:02d}. 🟢 {clean}")
    lines.append("")
    for r in account_results:
        icon = status_icons.get(r["status"], "•")
        lines.append(f"{icon} {r['name']}: {r['message']}")

    send_telegram_message("\n".join(lines))


if __name__ == "__main__":
    main()
