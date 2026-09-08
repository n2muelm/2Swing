#!/usr/bin/env python3
"""publish_merged_2swing.py — ONE TradingView watchlist `2Swing`, 7 labelled sections.

User (22 Aug 2026): merge every working 2Swing technique into the single TV
watchlist `2Swing`, sections in this EXACT order (user, 07 Sep 2026):

  1️⃣ ###2Swing ⭐⭐⭐      — main engine 3★ picks   (branch main)
  2️⃣ ###2Swing ⭐⭐       — main engine 2★ picks   (branch main)
  3️⃣ ###2Swing-AI ⭐⭐⭐  — 🧪 AI overlay 3★ picks (stage2+coil+dry+≥12+RS) (branch main)
  4️⃣ ###2Swing-AI ⭐⭐   — 🧪 AI overlay 2★ picks (branch main)
  5️⃣ ###2Swing ⭐         — main engine 1★ picks   (branch main)
  6️⃣ ###2Swing-exp2      — 🔥 DOJI-RETEST × VCP 11/12 (branch exp2, LOCKED setup)
  7️⃣ ###2Swing-Exp       — RS-VCP SWING (user design, EMA-ladder SL) (branch exp)

(previous contract, 22 Aug 2026: "first dodgy (doji), second RS, third AI,
fourth swing, which will be having most of the stocks" — superseded 07 Sep 2026)

This script NEVER re-scans. It composes the committed result JSONs:
  - branch exp2 @ swing_exp_results.json  → desk 1 rows (identical caption
    format as the locked exp2 scanner: EMA10-DOJI/RETEST, SL = retest low)
  - branch exp  @ swing_exp_results.json  → desk 2 rows (identical format as
    the exp scanner: RS-VCP, SL = EMA ladder)
  - branch main @ latest_results.json     → desk 3 is the BRANCH-OF-RECORD
    payload the main engine itself built (tvPayload / tvPayloadsByAccount,
    embedded at run end) — pushed verbatim → "2Swing as it is".

Desk identity rule: captions are rebuilt 1:1 from each scanner's committed
rows using the SAME vendored helpers (round_qty_5k_rule / compute_targets),
so a caption can never drift from what that desk's own scanner said.

Retirement: after a successful merged push, the legacy standalone lists
(`2Swing-Exp`, `2Swing-Exp2`, `2Swing-exp2` — whatever exists on Account 1)
are replaced with a pointer note → "see desk inside watchlist 2Swing".

Env:
  SELF_SECTION        'exp2' | 'exp' — which branch is running (local JSON
                      preferred for own desk rows; others fetched from GitHub)
  GH_TOKEN / GH_PAT_FOR_SECRETS  — to read the sibling branches' committed JSONs
  TV_SESSIONID(_N) / TV_SESSIONID_SIGN(_N) — same account discovery as the
                      main engine (all configured accounts get the merged list)
  TV_WATCHLIST_NAME   — default '2Swing' (MIRROR RULE: never push anywhere else)
  RISK_APPETITE       — desk narration, default 5000
  TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT_ID — digest (optional)

Identical vendored copy lives on BOTH exp and exp2 (formula-isolation rule:
each branch owns its full publish path). Branch main stays untouched except
for embedding its own payload mirror inside latest_results.json.
"""

from __future__ import annotations

import json
import os
from datetime import datetime, timedelta, timezone

import requests

try:
    import swing_engine_original as eng   # vendored archive engine (exp/exp2)
except ImportError:                        # main has no archive — seam to live engine
    import swing_engine as eng

# ───────────────────────────── constants ─────────────────────────────
REPO = "n2muelm/2Swing"
WATCHLIST = os.environ.get("TV_WATCHLIST_NAME", "2Swing")  # mirror rule
SELF = (os.environ.get("SELF_SECTION") or "exp").strip().lower()
RISK = int(os.environ.get("RISK_APPETITE", "5000"))

DESK_EXP2_NAME = "2Swing-exp2"
DESK_EXP2_DESC = "🔥 DOJI-RETEST × VCP 11/12 · branch exp2 (LOCKED)"
DESK_EXP_NAME = "2Swing-Exp"
DESK_EXP_DESC = "RS-VCP SWING · user design · EMA-ladder SL · branch exp"
DESK_AI_NAME = "2Swing-AI"
DESK_AI_DESC = "🧪 AI overlay · stage2 + coil + dry + ≥12 + RS · branch main"
DESK_MAIN_NAME = "2Swing"
DESK_MAIN_DESC = "main engine tape — full 5★→4★→3★ (most stocks) · branch main"

EXP_RESULTS_FILE = os.environ.get("EXP_RESULTS_FILE", "swing_exp_results.json")
RSVCP_RESULTS_FILE = os.environ.get("RSVCP_RESULTS_FILE", "rsvcp_results.json")
MAIN_RESULTS_PATH = "latest_results.json"

# legacy standalone lists that are now desks inside `2Swing`
LEGACY_LISTS = ["2Swing-Exp", "2Swing-Exp2", "2Swing-exp2"]

GH_TOKEN = (os.environ.get("GH_TOKEN") or os.environ.get("GH_PAT_FOR_SECRETS") or "").strip()


def ist_now() -> datetime:
    return datetime.now(timezone.utc) + timedelta(hours=5, minutes=30)


# ─────────────────── fetch sibling-branch committed JSONs ───────────────────
def fetch_branch_json(ref: str, path: str) -> dict | None:
    """Read a JSON file committed on another branch. Tries the GitHub
    contents/raw API with the token first (private repo), then plain raw."""
    headers = {
        "Accept": "application/vnd.github.raw",
        "User-Agent": "2Swing-merged-publisher",
    }
    if GH_TOKEN:
        headers["Authorization"] = f"Bearer {GH_TOKEN}"
    urls = [
        f"https://api.github.com/repos/{REPO}/contents/{path}?ref={ref}",
        f"https://raw.githubusercontent.com/{REPO}/{ref}/{path}",
    ]
    for url in urls:
        try:
            resp = requests.get(url, headers=headers, timeout=30)
            if resp.status_code == 200:
                return resp.json()
            print(f"   ⚠️ {ref}/{path}: HTTP {resp.status_code} from {url.split('/')[2]}")
        except Exception as exc:
            print(f"   ⚠️ {ref}/{path} fetch failed: {exc}")
    return None


def load_own_results() -> dict | None:
    """The desk that just ran on THIS branch — prefer the freshly written
    local file over the (older) committed copy."""
    try:
        with open(EXP_RESULTS_FILE, encoding="utf-8") as fh:
            return json.load(fh)
    except Exception as exc:
        print(f"   ⚠️ local {EXP_RESULTS_FILE} not readable ({exc}) — falling back to GitHub")
        return None


# ───────────────────── desk row builders (1:1 caption formats) ──────────────
def _nearest_ema_label(stop: float, ret: dict) -> str:
    """Label the SL stop with the EMA it sits on (EMA10/20/50) — user, 08 Sep 2026."""
    best, best_d = "EMA10", None
    for name in ("ema10", "ema20", "ema50"):
        try:
            v = float(ret.get(name))
        except (TypeError, ValueError):
            continue
        if v <= 0:
            continue
        d = abs(float(stop) - v)
        if best_d is None or d < best_d:
            best, best_d = name.upper(), d
    return best


def build_exp2_rows(data: dict | None) -> list[tuple[str, str]]:
    """Desk 1 — 2Swing-exp2. EXACT caption of the locked exp2 scanner:
    ⭐⭐⭐ 🔥 EMA10-DOJI x12 🟢 BUY Q … • SL … • SL ₹ … • T1 … • T2 … • ₹ … • EMA10 ₹… • SYM"""
    hits = (data or {}).get("hits") or []
    # 23 Aug 2026 (user): best setups first — DOJI outranks RETEST, then
    # persistence (repeat-in-20-sessions) then VCP score. Weakest sink last.
    hits = sorted(hits, key=lambda h: (0 if (h.get("retest") or {}).get("doji") else 1,
                                       -int(h.get("repeatInWindow") or 0),
                                       -int(h.get("score") or 0), h.get("symbol") or ""))
    rows: list[tuple[str, str]] = []
    for h in hits:
        sym = h.get("symbol")
        ret = h.get("retest") or {}
        if not sym or not ret:
            continue
        entry, stop, sl_pts, qty = eng.round_qty_5k_rule(ret["close"], ret["low"])
        t1, t2 = eng.compute_targets(entry, sl_pts)
        # 08 Sep 2026 (user): uncluttered narration — plain ⭐⭐⭐ (max 3 stars),
        # SL labelled by the EMA it sits on, no DOJI/score clutter.
        caption = (
            f"⭐⭐⭐ 🟢 BUY Q {qty} • SL {sl_pts} • SL ₹ {stop} ({_nearest_ema_label(stop, ret)}) • "
            f"T1 ₹ {t1} • T2 ₹ {t2} • ₹ {entry} • {sym}"
        )
        rows.append((eng.nse_to_tv_ticker(sym), caption))
    return rows


def build_exp_rows(data: dict | None) -> list[tuple[str, str]]:
    """Desk 2 — 2Swing-Exp. EXACT caption of the exp scanner:
    ⭐⭐⭐ RS-VCP 🟢 BUY Q … • SL … • SL ₹ … • T1 … (½) • T2 … • ₹ … • x12 • RS +4.5% • SYM"""
    signals = (data or {}).get("signals") or []
    # 23 Aug 2026 (user): persistent leaders first — repeat > score > RS.
    signals = sorted(signals, key=lambda h: (-int(h.get("repeatInWindow") or 0),
                                             -int(h.get("score") or 0),
                                             -float(h.get("rs") or 0),
                                             h.get("symbol") or ""))
    rows: list[tuple[str, str]] = []
    for h in signals:
        sym = h.get("symbol")
        if not sym:
            continue
        entry, stop, sl_pts, qty = eng.round_qty_5k_rule(h["price"], h["sl"])
        t1, t2 = eng.compute_targets(entry, sl_pts)
        stars = "⭐⭐⭐" if int(h.get("score") or 0) >= 12 else "⭐⭐"
        _rep = int(h.get("repeatInWindow") or 0)
        _bd = f" • 🔁×{_rep}" if _rep >= 2 else ""
        caption = (
            f"{stars} RS-VCP 🟢 BUY Q {qty} • SL {sl_pts} • SL ₹ {stop} • "
            f"T1 ₹ {t1} (½) • T2 ₹ {t2} • ₹ {entry} • x{h.get('score')} • "
            f"RS {h.get('rs'):+g}%{_bd} • {sym}"
        )
        rows.append((eng.nse_to_tv_ticker(sym), caption))
    return rows


def main_desk_lines(data: dict | None) -> list[str]:
    """Desk 3 — 2Swing as it is. The main engine embeds its own built payload
    in latest_results.json (tvPayload). We keep it verbatim, minus its top
    three header lines (timestamp / risk / order) which the merged list
    already carries once at the top."""
    if not data:
        return ["###(main desk: no mirror yet — fills after the next 2Swing run)"]
    payload = data.get("tvPayload")
    if not isinstance(payload, list) or not payload:
        return ["###(main desk: payload mirror pending — mirrors after the next 2Swing run)"]
    lines = [str(x) for x in payload]
    head = 0
    for line in lines[:3]:
        if line.startswith("###Last updated") or line.startswith("###₹") or line.startswith("###Order"):
            head += 1
    return lines[head:] if head else lines


def account_main_lines(data: dict | None, account_label: str) -> list[str]:
    """Desk 3 for a specific TV account — the main engine stores one payload
    per account (A1 ₹5K / A2 ₹1K sizing)."""
    if not data:
        return main_desk_lines(data)
    by_account = data.get("tvPayloadsByAccount") or {}
    payload = by_account.get(account_label)
    if not isinstance(payload, list) or not payload:
        return main_desk_lines(data)
    lines = [str(x) for x in payload]
    head = 0
    for line in lines[:3]:
        if line.startswith("###Last updated") or line.startswith("###₹") or line.startswith("###Order"):
            head += 1
    return lines[head:] if head else lines


def split_main_desk(lines: list[str]) -> tuple[list[str], list[str]]:
    """Split the main engine's own payload lines into (🧪 AI region, 2Swing tape).

    Region markers are exact: '###2Swing' is the section header; star
    sub-headers are '###2Swing · ⭐⭐⭐' — never exact-matched.
    """
    if not lines:
        return [], []
    ai_idx = next((i for i, l in enumerate(lines) if l.startswith("###🧪 AI")), -1)
    swing_idx = next((i for i, l in enumerate(lines) if l.strip() == "###2Swing"), -1)
    if swing_idx < 0:
        return [], lines
    ai_region = lines[ai_idx:swing_idx] if 0 <= ai_idx < swing_idx else []
    while ai_region and ai_region[-1].startswith("###🔶"):
        ai_region.pop()
    return ai_region, lines[swing_idx:]


def _count_tickers(lines: list[str]) -> int:
    return sum(1 for l in lines if l and not l.startswith("###"))


# ─────────────────────────── composition ───────────────────────────
# Star-group headers exactly as emitted by the main engine
# (swing_engine.build_watchlist_payload / append_star_block):
#   tape: '###2Swing · ⭐⭐⭐' / '###2Swing · ⭐⭐' / '###2Swing · ⭐'
#   AI  : '###🧪 AI · ⭐⭐⭐' / '###🧪 AI · ⭐⭐'
TAPE_HDR_3 = "###2Swing · ⭐⭐⭐"
TAPE_HDR_2 = "###2Swing · ⭐⭐"
TAPE_HDR_1 = "###2Swing · ⭐"
AI_HDR_3 = "###🧪 AI · ⭐⭐⭐"
AI_HDR_2 = "###🧪 AI · ⭐⭐"

SECTION_ORDER_NOTE = ("###2Swing — order: 2Swing-exp2 doji-retest FIRST → 2Swing ⭐⭐⭐ → 2Swing ⭐⭐ → "
                      "2Swing-AI ⭐⭐⭐ → 2Swing-AI ⭐⭐ → 2Swing ⭐ → 2Swing-Exp (user, 08 Sep 2026)")


def _trim_trailing_separators(block: list[str]) -> list[str]:
    while block and block[-1].startswith("###🔶"):
        block.pop()
    return block


def _split_by_headers(lines: list[str], headers: list[str]) -> dict:
    """Split `lines` into blocks keyed by EXACT header line.

    A block runs from its header (inclusive) to the next known header
    (exclusive); trailing ###🔶 separator lines are trimmed. A header that
    is absent maps to None so callers can fall back to verbatim output.
    """
    idx = {h: next((i for i, l in enumerate(lines) if l.strip() == h), -1) for h in headers}
    found = sorted(i for i in idx.values() if i >= 0)
    blocks = {}
    for h in headers:
        i = idx[h]
        if i < 0:
            blocks[h] = None
            continue
        end = next((j for j in found if j > i), len(lines))
        blocks[h] = _trim_trailing_separators(list(lines[i:end]))
    return blocks


def _count_tickers(lines: list[str]) -> int:
    return sum(1 for l in lines if l and not l.startswith("###"))


# ─────────────────────────── composition ───────────────────────────
def _dedupe_ticker_lines(lines: list[str], seen_tickers: set) -> list[str]:
    """Deduplicate a sequence of ###caption + ticker lines, first-desk-wins.
    Skips caption+ticker pair if ticker already seen. Also dedupes exact ### duplicates.
    """
    out = []
    seen_exact = set()
    pending_caps = []  # ### lines since last ticker
    for line in lines:
        if line.startswith("###"):
            if line in seen_exact:
                continue
            pending_caps.append(line)
        else:
            ticker = line.strip()
            if ticker in seen_tickers:
                pending_caps = []
                continue
            for cap in pending_caps:
                if cap not in seen_exact:
                    out.append(cap)
                    seen_exact.add(cap)
            pending_caps = []
            out.append(ticker)
            seen_tickers.add(ticker)
            seen_exact.add(ticker)
    for cap in pending_caps:
        if cap not in seen_exact:
            out.append(cap)
    return out


STALE_AFTER_HOURS = 3.0  # a desk that ran in THIS run wrote its JSON seconds ago


def _desk_file_ts(data: dict | None):
    """Timestamp of a desk results file (UTC-aware). generatedAt (ISO UTC) or
    lastUpdated ('08.09.26 12:49 PM IST'). None if absent/unparseable."""
    if not data:
        return None
    ga = data.get("generatedAt")
    if isinstance(ga, str):
        try:
            return datetime.fromisoformat(ga.replace("Z", "+00:00"))
        except ValueError:
            pass
    lu = data.get("lastUpdated")
    if isinstance(lu, str):
        # generatedAt (above) is preferred. lastUpdated is legacy: pre-08-Sep
        # files may carry the UTC wall time under an IST label, so if the IST
        # reading lands in the FUTURE, re-read it as UTC.
        for tz in (timezone(timedelta(hours=5, minutes=30)), timezone.utc):
            try:
                ts = datetime.strptime(lu.strip(), "%d.%m.%y %I:%M %p IST").replace(tzinfo=tz)
            except ValueError:
                continue
            if (ts - datetime.now(timezone.utc)).total_seconds() < 3600:
                return ts
    return None


def load_local_desk_data(directory: str) -> tuple[dict | None, dict | None, dict | None, list]:
    """08 Sep 2026 merge: unified run reads all three desks from LOCAL json files
    (same run, no GitHub cross-branch reads). A missing/corrupt file means that
    desk crashed; a file OLDER than STALE_AFTER_HOURS means the desk was SKIPPED
    this run (an earlier step failed — GH Actions skips the remaining steps).
    Both land in the returned `failed` list so the TV list and the log show the
    failure instead of pushing a stale list under a fresh 'Last updated'."""
    def _read(fname: str) -> dict | None:
        path = os.path.join(directory, fname)
        try:
            with open(path, encoding="utf-8") as fh:
                return json.load(fh)
        except (FileNotFoundError, json.JSONDecodeError):
            return None

    def _fresh(label: str, data: dict | None) -> dict | None:
        ts = _desk_file_ts(data)
        if ts is None:
            print(f"   ⚠️ {label}: results file has no parseable timestamp — "
                  f"treated as SKIPPED (a stale list will NOT be pushed)")
            return None
        age_h = (datetime.now(timezone.utc) - ts).total_seconds() / 3600.0
        if age_h > STALE_AFTER_HOURS:
            print(f"   ⚠️ {label}: results file is {age_h:.1f}h old — desk SKIPPED this run "
                  f"(an earlier step failed). Marked FAILED: the TV list will show the "
                  f"⚠️ line, not a stale list under a fresh timestamp.")
            return None
        return data

    exp2_data = _fresh(DESK_EXP2_NAME, _read(EXP_RESULTS_FILE))   # doji_desk.py (desk 1)
    exp_data = _fresh(DESK_EXP_NAME, _read(RSVCP_RESULTS_FILE))   # rsvcp_desk.py (desk 2)
    main_data = _fresh("2Swing main", _read(MAIN_RESULTS_PATH))   # swing_engine main desk
    failed = [name for name, d in ((DESK_EXP2_NAME, exp2_data),
                                   (DESK_EXP_NAME, exp_data),
                                   ("2Swing", main_data)) if d is None]
    return exp2_data, exp_data, main_data, failed


def compose(exp2_rows, exp_rows, ai_lines, swing_lines, risk: int = RISK, failed: list | None = None) -> list[str]:
    """The merged `2Swing` watchlist — order is contractual (user, 08 Sep 2026):
      1️⃣ 2Swing-exp2 (doji-retest)   2️⃣ 2Swing ⭐⭐⭐   3️⃣ 2Swing ⭐⭐
      4️⃣ 2Swing-AI ⭐⭐⭐   5️⃣ 2Swing-AI ⭐⭐   6️⃣ 2Swing ⭐   7️⃣ 2Swing-Exp (RS-VCP)
    (Supersedes the 07 Sep 2026 order, which superseded the 22 Aug 2026 one.)
    Fixed 25 Aug: dedupes tickers first-section-wins (in the 07 Sep order)
    and exact ### rows to avoid 422 duplicated_symbols.
    """
    failed = failed or []
    failed_main = "2Swing" in failed
    now = ist_now()
    payload = [
        f"###Last updated: {now.strftime('%d.%m.%y %I:%M %p IST')}",
        f"###₹{risk} risk per stock (2Swing desk: A1 ₹5K · A2 ₹1K)",
        SECTION_ORDER_NOTE,
    ]
    seen_tickers: set = set()
    seen_exact: set = set(payload)
    sep = 0

    tape = _split_by_headers(swing_lines or [], [TAPE_HDR_3, TAPE_HDR_2, TAPE_HDR_1])
    ai = _split_by_headers(ai_lines or [], [AI_HDR_3, AI_HDR_2])
    tape_fallback = not any(tape[h] is not None for h in tape)
    ai_fallback = not any(ai[h] is not None for h in ai)

    def star_section(number: str, title: str, body, empty_note: str) -> None:
        nonlocal sep
        sep_line = eng.tv_separator(sep); sep += 1
        if sep_line not in seen_exact:
            payload.append(sep_line); seen_exact.add(sep_line)
        hdr = f"###{number} {title}"
        payload.append(hdr); seen_exact.add(hdr)
        if body:
            deduped = _dedupe_ticker_lines(list(body), seen_tickers)
            payload.extend(deduped)
            for l in deduped:
                seen_exact.add(l)
        elif empty_note not in seen_exact:
            payload.append(empty_note); seen_exact.add(empty_note)

    def desk_section(header: str, rows, empty_note: str) -> None:
        nonlocal sep
        sep_line = eng.tv_separator(sep); sep += 1
        if sep_line not in seen_exact:
            payload.append(sep_line); seen_exact.add(sep_line)
        payload.append(header); seen_exact.add(header)
        if rows:
            for ticker, caption in rows:
                if ticker in seen_tickers:
                    continue
                cap_line = f"###{caption}"
                if cap_line not in seen_exact:
                    payload.append(cap_line); seen_exact.add(cap_line)
                payload.append(ticker)
                seen_tickers.add(ticker)
                seen_exact.add(ticker)
        elif empty_note not in seen_exact:
            payload.append(empty_note); seen_exact.add(empty_note)

    # 1️⃣ 2Swing-exp2 — doji-retest × VCP 11/12 (LOCKED) FIRST (user, 08 Sep 2026)
    desk_section(f"###1️⃣ {DESK_EXP2_NAME} · {DESK_EXP2_DESC} · {len(exp2_rows)}",
                 exp2_rows,
                 "###⚠️ 2Swing-exp2 desk FAILED this run — see Actions log (other desks are fresh)"
                 if "2Swing-exp2" in failed else "###0 doji-retest × VCP 11/12 setups right now")
    # 2️⃣ 2Swing ⭐⭐⭐ — main engine 3★ picks
    star_section("2️⃣", f"{DESK_MAIN_NAME} · ⭐⭐⭐ · main engine · branch main",
                 None if failed_main else (list(swing_lines or []) if tape_fallback else tape[TAPE_HDR_3]),
                 "###⚠️ 2Swing main desk FAILED this run — see Actions log" if failed_main
                 else "###0 2Swing ⭐⭐⭐ picks right now")
    # 3️⃣ 2Swing ⭐⭐ — main engine 2★ picks
    star_section("3️⃣", f"{DESK_MAIN_NAME} · ⭐⭐ · main engine · branch main",
                 None if (tape_fallback or failed_main) else tape[TAPE_HDR_2],
                 "###0 2Swing ⭐⭐ picks right now")
    # 4️⃣ 2Swing-AI ⭐⭐⭐ — AI overlay 3★ picks
    star_section("4️⃣", f"{DESK_AI_NAME} · ⭐⭐⭐ · 🧪 AI overlay · branch main",
                 None if failed_main else (list(ai_lines or []) if ai_fallback else ai[AI_HDR_3]),
                 "###0 AI ⭐⭐⭐ picks today (waiting on today's 2Swing main run)")
    # 5️⃣ 2Swing-AI ⭐⭐ — AI overlay 2★ picks
    star_section("5️⃣", f"{DESK_AI_NAME} · ⭐⭐ · 🧪 AI overlay · branch main",
                 None if (tape_fallback or failed_main) else ai[AI_HDR_2],
                 "###0 AI ⭐⭐ picks today (waiting on today's 2Swing main run)")
    # 6️⃣ 2Swing ⭐ — main engine 1★ picks (the rest of the tape)
    star_section("6️⃣", f"{DESK_MAIN_NAME} · ⭐ · main engine · branch main",
                 None if (tape_fallback or failed_main) else tape[TAPE_HDR_1],
                 "###0 2Swing ⭐ picks right now")

    # 7️⃣ 2Swing-Exp — RS-VCP SWING (user design, EMA-ladder SL)
    desk_section(f"###7️⃣ {DESK_EXP_NAME} · {DESK_EXP_DESC} · {len(exp_rows)}",
                 exp_rows,
                 "###⚠️ 2Swing-Exp desk FAILED this run — see Actions log (other desks are fresh)"
                 if "2Swing-Exp" in failed else "###0 RS-VCP setups right now (regime gate may be closed)")

    total_stocks = sum(1 for l in payload if l and not l.startswith("###"))
    payload[0] = f"###Last updated: {now.strftime('%d.%m.%y %I:%M %p IST')} · Total Stocks {total_stocks}"
    return payload


def compose_for_account(exp2_rows, exp_rows, main_data, account_label: str, failed: list | None = None) -> list[str]:
    ai_lines, swing_lines = split_main_desk(account_main_lines(main_data, account_label))
    return compose(exp2_rows, exp_rows, ai_lines, swing_lines, RISK)


# ─────────────────── legacy standalone list retirement ───────────────────
def _retire_legacy_lists(accounts) -> None:
    """Replace the old standalone exp lists on Account 1 with a pointer note.
    Only runs after a successful merged push, and only on Account 1 (the only
    account the exp scanners ever pushed to)."""
    acc1 = next((a for a in accounts if a["label"] == "TradingView Account 1"), None)
    if not acc1:
        return
    session = requests.Session()
    headers = eng.build_tradingview_headers(session, acc1)
    try:
        resp = session.get("https://www.tradingview.com/api/v1/symbols_list/custom/", headers=headers, timeout=20)
        if resp.status_code != 200:
            return
    except Exception:
        return
    pointer = [
        "###↪ Moved — this desk now lives INSIDE watchlist '2Swing' as a labelled section",
        "###Order: 2Swing ⭐⭐⭐ → ⭐⭐ → AI ⭐⭐⭐ → AI ⭐⭐ → ⭐ → exp2 → Exp — one merged list (07 Sep 2026)",
    ]
    for wl in resp.json():
        if wl.get("name") in LEGACY_LISTS:
            try:
                session.post(
                    f"https://www.tradingview.com/api/v1/symbols_list/custom/{wl['id']}/replace/?unsafe=true",
                    headers=headers,
                    json=pointer,
                    timeout=20,
                )
                print(f"   🪦 retired legacy list '{wl['name']}' (Account 1) → pointer to '2Swing'")
            except Exception as exc:
                print(f"   ⚠️ could not retire '{wl.get('name')}': {exc}")


# ─────────────────────────────── main ───────────────────────────────
def main() -> int:
    print("📦 2Swing MERGED PUBLISHER — one TV list '2Swing', 7 sections")
    print("   order: 1️⃣ 2Swing ⭐⭐⭐ → 2️⃣ 2Swing ⭐⭐ → 3️⃣ 2Swing-AI ⭐⭐⭐ → 4️⃣ 2Swing-AI ⭐⭐ → 5️⃣ 2Swing ⭐ → 6️⃣ 2Swing-exp2 → 7️⃣ 2Swing-Exp (user, 07 Sep 2026)")
    print(f"   running on desk: {SELF}")

    print("1️⃣  Reading desk data…")
    LOCAL = (os.environ.get("MERGED_LOCAL") or "").strip() == "1"
    own = None
    failed = []
    if LOCAL:
        # 08 Sep 2026 merge: unified run — all three desks ran in THIS run;
        # their JSONs are local. Missing file (desk crashed) = visible failure.
        exp2_data, exp_data, main_data, failed = load_local_desk_data(".")
        for name, marker in ((DESK_EXP2_NAME, "doji_desk.FAILED"),
                             (DESK_EXP_NAME, "rsvcp_desk.FAILED"),
                             ("2Swing", "swing_engine.FAILED")):
            if name not in failed and os.path.exists(marker):
                failed.append(name)
    else:
        own = load_own_results()
        if SELF == "exp2":
            exp2_data = own or fetch_branch_json("exp2", EXP_RESULTS_FILE)
            exp_data = fetch_branch_json("exp", EXP_RESULTS_FILE)
        else:
            exp2_data = fetch_branch_json("exp2", EXP_RESULTS_FILE)
            exp_data = own or fetch_branch_json("exp", EXP_RESULTS_FILE)
        main_data = fetch_branch_json("main", MAIN_RESULTS_PATH)

    exp2_rows = build_exp2_rows(exp2_data)
    exp_rows = build_exp_rows(exp_data)
    if LOCAL:
        s_exp2 = "local" if exp2_data is not None else "FAILED ⚠️"
        s_exp = "local" if exp_data is not None else "FAILED ⚠️"
        s_main = "local" if (main_data or {}).get("tvPayload") else "FAILED ⚠️"
    else:
        s_exp2 = "fresh local" if SELF == "exp2" and own else "GitHub" if exp2_data else "NO DATA"
        s_exp = "fresh local" if SELF == "exp" and own else "GitHub" if exp_data else "NO DATA"
        s_main = "mirror ok" if (main_data or {}).get("tvPayload") else "fallback note"
    print(f"   desk 2Swing-exp2: {len(exp2_rows)} rows ({s_exp2})")
    print(f"   desk 2Swing-Exp : {len(exp_rows)} rows ({s_exp})")
    print(f"   desk 2Swing     : {s_main}")

    print("2️⃣  Composing merged payload…")
    ai_lines, swing_lines = split_main_desk(main_desk_lines(main_data))
    if failed and len(failed) == 3:
        payload = [
            f"###Last updated: {ist_now().strftime('%d.%m.%y %I:%M %p IST')} · Total Stocks 0",
            "###⚠️ ALL DESKS FAILED this run — see Actions log (2Swing). List stays empty until the next successful run.",
        ]
    else:
        payload = compose(exp2_rows, exp_rows, ai_lines, swing_lines, RISK, failed=failed)

    audit = (f"DESK AUDIT: {DESK_EXP2_NAME}={len(exp2_rows)} | {DESK_EXP_NAME}={len(exp_rows)} | "
             f"main tape={_count_tickers(swing_lines)} | AI={_count_tickers(ai_lines)} | "
             + (f"⚠️ FAILED: {', '.join(failed)}" if failed else "all desks ok"))
    print("   " + audit)

    # Mirror JSON committed to THIS branch (full audit trail)
    mirror = {
        "generatedAt": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "generatedAtIST": ist_now().strftime("%d.%m.%y %I:%M %p IST"),
        "watchlist": WATCHLIST,
        "deskOrder": ["2Swing ⭐⭐⭐", "2Swing ⭐⭐", "2Swing-AI ⭐⭐⭐", "2Swing-AI ⭐⭐",
               "2Swing ⭐", DESK_EXP2_NAME, DESK_EXP_NAME],
        "publisherBranch": SELF,
        "deskRowCounts": {DESK_EXP2_NAME: len(exp2_rows), DESK_EXP_NAME: len(exp_rows)},
        "deskAudit": audit,
        "lines": payload,
    }
    with open("merged_2swing_payload.json", "w", encoding="utf-8") as fh:
        json.dump(mirror, fh, indent=2, ensure_ascii=False)
    print("   📁 merged_2swing_payload.json written (audit mirror)")

    print(f"3️⃣  Pushing to TradingView watchlist '{WATCHLIST}'…")
    os.environ["TV_WATCHLIST_NAME"] = WATCHLIST
    eng.TRADINGVIEW_WATCHLIST_NAME = WATCHLIST
    accounts = eng.get_tradingview_accounts()
    if not accounts:
        print("⚠️ no TV_SESSIONID secrets — merged push skipped (mirror JSON still committed)")
        return 0
    per_account = {
        acc["label"]: compose_for_account(exp2_rows, exp_rows, main_data, acc["label"], failed=failed)
        for acc in accounts
    }
    ok = eng.update_tradingview_final(payload, accounts, per_account_payloads=per_account)

    if ok:
        print("4️⃣  Retiring legacy standalone lists (Account 1)…")
        _retire_legacy_lists(accounts)
        eng.send_telegram_alert(
            f"<b>📦 2SWING — merged list, 7 sections (order: user, 07 Sep 2026)</b>\n"
            f"1️⃣ 2Swing ⭐⭐⭐ · 2️⃣ 2Swing ⭐⭐ (main tape: {_count_tickers(swing_lines)} total)\n"
            f"3️⃣ AI ⭐⭐⭐ · 4️⃣ AI ⭐⭐ ({_count_tickers(ai_lines)} AI picks)\n"
            f"5️⃣ 2Swing ⭐ · 6️⃣ {DESK_EXP2_NAME}: {len(exp2_rows)} · 7️⃣ {DESK_EXP_NAME}: {len(exp_rows)}",
            title=None,
        )
    else:
        print("⚠️ TV push failed on every account — legacy lists left untouched")

    print("✅ merged publish done")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
