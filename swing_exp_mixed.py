#!/usr/bin/env python3
"""swing_exp_mixed.py — 2Swing-Exp = ORIGINAL 2Swing VCP engine + Raj setups.

User spec (22 Aug 2026): "For 2Swing-Exp, just make a mix of original 2Swing
and Raj's repos. Gann experiment wasn't good." → the Gann scanner is retired
from the exp flow.

The mix:
  * VCP     — the original 2Swing Mega-VCP / 19-filter engine (vendored as
              swing_engine_original.py, math untouched)
  * FRESH   — Minervini Trend Template fresh-pass (raj_setups.py)
  * VWAP    — VWAP Reclaim on the latest completed session (raj_setups.py)
  * PEG     — Power Earnings Gap hold test (raj_setups.py)

Merging rules:
  * One row per symbol (TV rejects duplicate symbols). Priority when a
    symbol qualifies for several: FRESH > VCP > VWAP > PEG; lower-priority
    hits become "+tags" suffixes on the kept row.
  * VCP rows keep the original 2Swing narration (BUY Q · SL · T1/T2 · ₹).
  * Push to TV watchlist "2Swing-Exp" — Account 1 only.
"""

import json
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, timezone

import pandas as pd
import yfinance as yf

import swing_engine_original as eng
import raj_setups as raj

TV_WATCHLIST_NAME = "2Swing-Exp"
RISK = int(os.environ.get("RISK_APPETITE", "5000"))


def ist_now() -> datetime:
    return datetime.now(timezone.utc) + timedelta(hours=5, minutes=30)


def _download_batched(tickers, period, interval, batch_size=40, workers=3):
    """Parallel batched Yahoo downloader (the original engine's downloader
    has no interval parameter, so the 30m pass uses this local one)."""
    frames = {}
    chunks = [tickers[i:i + batch_size] for i in range(0, len(tickers), batch_size)]

    def _fetch(chunk):
        for attempt in (1, 2):
            try:
                data = yf.download(
                    chunk, period=period, interval=interval, group_by="ticker",
                    progress=False, threads=False, auto_adjust=False,
                )
                break
            except Exception:
                if attempt == 2:
                    return {}
                time.sleep(3)
        out = {}
        for tkr in chunk:
            try:
                df = data if len(chunk) == 1 else data[tkr]
                if df is not None and len(df) > 0:
                    out[tkr] = df
            except Exception:
                continue
        return out

    with ThreadPoolExecutor(max_workers=workers) as ex:
        futs = [ex.submit(_fetch, c) for c in chunks]
        for fut in as_completed(futs):
            try:
                frames.update(fut.result())
            except Exception:
                continue
    return frames


# ── local RS math (cross-sectional percentile vs NIFTY) ──────────────────────
def rel_returns(close, nifty_close) -> dict:
    """Relative returns vs NIFTY over 1m/3m/6m/12m (stock - nifty)."""
    out = {}
    for key, days in (("1m", 21), ("3m", 63), ("6m", 126), ("12m", 252)):
        if len(close) > days and len(nifty_close) > days:
            r_stock = float(close.iloc[-1] / close.iloc[-1 - days] - 1.0)
            r_nifty = float(nifty_close.iloc[-1] / nifty_close.iloc[-1 - days] - 1.0)
            out[key] = r_stock - r_nifty
    return out


def rs_weighted(rel: dict) -> float:
    """Weighted RS (same windows/weights as the suite's RS rating)."""
    return (0.4 * rel.get("1m", 0.0) + 0.2 * rel.get("3m", 0.0)
            + 0.2 * rel.get("6m", 0.0) + 0.2 * rel.get("12m", 0.0))


def compute_rs_ranks(symbols, frames, nifty_df):
    """Cross-sectional RS percentile (0-100) per symbol."""
    if nifty_df is None or len(nifty_df) < 252:
        return {}
    nifty_close = nifty_df["Close"]
    scores = {}
    for s in symbols:
        df = frames.get(f"{s}.NS")
        if df is None:
            continue
        df = df.dropna(subset=["Close"])
        if len(df) < 252:
            continue
        scores[s] = rs_weighted(rel_returns(df["Close"], nifty_close))
    if not scores:
        return {}
    vals = sorted(scores.values())
    n = len(vals)
    ranks = {}
    for s, v in scores.items():
        # percentile rank 0-100 (how many values are below this one)
        below = sum(1 for x in vals if x < v)
        ranks[s] = round(below / max(1, n - 1) * 100.0, 1)
    return ranks


# ── passes ───────────────────────────────────────────────────────────────────
def run_vcp(symbols, frames, tv_meta, nifty_meta):
    """Original 2Swing VCP engine pass. Returns list of qualified items."""
    qualified = []
    for s in symbols:
        try:
            df = frames.get(f"{s}.NS")
            if df is None:
                continue
            df = df.dropna(subset=["Close"])
            if len(df) < 252:
                continue
            weekly_df = df.resample("W-FRI").last().dropna(subset=["Close"])
            if len(weekly_df) < 50:
                continue
            meta = tv_meta.get(s, {})
            mcap = eng.NSE_UNIVERSE_CAPS.get(s, 10000)
            result = eng.screen_mega_vcp(s, df, weekly_df, nifty_meta, mcap, meta)
            if result:
                st = int(result.get("stars") or 3)
                result["stars"] = 5 if st >= 5 else (4 if st == 4 else 3)
                qualified.append(result)
        except Exception:
            continue
    return qualified


def run_raj(symbols, frames, frames_30m, rs_ranks):
    """Raj-setup pass. Returns dict family -> list of items."""
    out = {"FRESH": [], "VWAP": [], "PEG": []}
    for s in symbols:
        try:
            df = frames.get(f"{s}.NS")
            if df is None:
                continue
            df = df.dropna(subset=["Close"])
            if len(df) < 252:
                continue
            rank = rs_ranks.get(s, 0.0)
            fp = raj.trend_template_fresh_pass(df, rank)
            if fp:
                out["FRESH"].append({"clean_symbol": s, **fp})
            vw = raj.vwap_reclaim(frames_30m.get(f"{s}.NS"), df)
            if vw:
                out["VWAP"].append({"clean_symbol": s, **vw})
            peg = raj.peg_hold(df)
            if peg and peg.get("held"):
                out["PEG"].append({"clean_symbol": s, **peg})
        except Exception:
            continue
    return out


# ── caption builders ─────────────────────────────────────────────────────────
def fresh_row(s, it):
    entry, stop, sl_pts, qty = eng.round_qty_5k_rule(it["close"], it["sma50"])
    t1, t2 = eng.compute_targets(entry, sl_pts)
    return {
        "family": "FRESH",
        "tv_symbol": eng.nse_to_tv_ticker(s),
        "caption": (f"⭐⭐⭐ 🟢 BUY Q {qty} • SL {sl_pts} • SL ₹ {stop} • "
                    f"T1 ₹ {t1} • T2 ₹ {t2} • ₹ {entry} • FRESH-PASS"),
    }


def vcp_row(it):
    return {
        "family": "VCP",
        "tv_symbol": it["tv_symbol"],
        "caption": eng.format_watchlist_header(it),  # stars already inside
    }


# ── selection (Option A, user 22 Aug 2026) ──────────────────────────────────
def build_mixed(vcp_items, raj_items):
    """PURE INTERSECTION (user, 22 Aug 2026): a row exists only when BOTH
    engines agree — the original 2Swing VCP engine AND at least one Raj
    setup (FRESH/VWAP/PEG). Standalone FRESH, standalone VWAP/PEG and
    unconfirmed VCP are all dropped. Family = FRESH when the name is a
    fresh pass, else VCP. Pure helper — testable.
    Returns (mixed, dropped_vcp, dropped_fresh)."""
    vcp_by_sym = {it["clean_symbol"]: it for it in vcp_items}
    fresh_by_sym = {it["clean_symbol"]: it for it in raj_items["FRESH"]}
    vwap_syms = {it["clean_symbol"] for it in raj_items["VWAP"]}
    peg_syms = {it["clean_symbol"] for it in raj_items["PEG"]}

    raj_syms = set(fresh_by_sym) | vwap_syms | peg_syms
    mixed = {}
    dropped_vcp = 0
    for s, it in vcp_by_sym.items():
        if s not in raj_syms:
            dropped_vcp += 1  # VCP without any Raj confirmation
            continue
        if s in fresh_by_sym:
            row = fresh_row(s, fresh_by_sym[s])
            tags = ["FRESH", "VCP"]
        else:
            row = vcp_row(it)
            tags = ["VCP"]
        if s in vwap_syms:
            tags.append("VWAP")
        if s in peg_syms:
            tags.append("PEG")
        row["tags"] = tags
        mixed[s] = row
    dropped_fresh = sum(1 for s in fresh_by_sym if s not in vcp_by_sym)
    return mixed, dropped_vcp, dropped_fresh


# ── merge + payload ──────────────────────────────────────────────────────────
def build_payload(mixed_rows):
    now = ist_now()
    payload = [
        f"###Last updated: {now.strftime('%d.%m.%y %I:%M %p IST')}",
        f"###₹{RISK} risk per stock",
        "###2Swing-Exp · INTERSECTION: 2Swing VCP ∩ Raj setups",
        "###FRESH rows: VCP + fresh-pass both confirmed",
        "###VCP rows: confirmed by +VWAP/+PEG",
    ]
    count = 0
    for fam in ("FRESH", "VCP", "VWAP", "PEG"):
        fam_syms = [s for s in mixed_rows if mixed_rows[s]["family"] == fam]
        if not fam_syms:
            continue
        payload.append(f"###{fam}")
        for sym in sorted(fam_syms):
            row = mixed_rows[sym]
            # symbol appended: TV rejects duplicate note lines, and
            # low-priced names can produce identical captions otherwise
            payload.append(f"###{row['caption']} • {sym}")
            payload.append(row["tv_symbol"])
            count += 1
    if count == 0:
        payload.append("###0 mixed signals today")
    return payload, count


def main() -> int:
    print("🚀 2Swing-Exp · MIX: original 2Swing VCP + Raj setups (FRESH/VWAP/PEG)")
    symbols = eng.load_scan_universe()
    if not symbols:
        print("❌ No universe — aborting.")
        return 1
    print(f"📚 universe: {len(symbols)}")

    tv_meta = {}
    for i in range(0, len(symbols), 150):
        tv_meta.update(eng.fetch_tradingview_pdl_pdh(symbols[i:i + 150]))

    yf_tickers = [f"{s}.NS" for s in symbols] + ["^NSEI"]
    frames = eng._download_yahoo_batched(yf_tickers, period="5y", batch_size=80)
    print(f"📥 daily 5y: {len(frames)}/{len(yf_tickers)}")

    nifty_meta = {"nClose": 24500, "nSMA50": 24000, "nRet50": 1.02}
    nifty_df = None
    try:
        nifty_df = frames["^NSEI"].dropna(subset=["Close"])
        if len(nifty_df) >= 50:
            n_close = float(nifty_df["Close"].iloc[-1])
            n_sma50 = float(nifty_df["Close"].rolling(50).mean().iloc[-1])
            nifty_meta = {"nClose": n_close, "nSMA50": n_sma50,
                          "nRet50": n_close / float(nifty_df["Close"].iloc[-50])}
            print(f"📈 NIFTY: {n_close:.1f} vs SMA50 {n_sma50:.1f}")
    except Exception:
        pass

    frames_30m = _download_batched(
        [f"{s}.NS" for s in symbols], period="5d", interval="30m", batch_size=40)
    print(f"📥 30m 5d: {len(frames_30m)}")

    vcp_items = run_vcp(symbols, frames, tv_meta, nifty_meta)
    print(f"🔍 VCP qualified: {len(vcp_items)}")
    rs_ranks = compute_rs_ranks(symbols, frames, nifty_df)
    raj_items = run_raj(symbols, frames, frames_30m, rs_ranks)
    print(f"🔍 FRESH: {len(raj_items['FRESH'])} · VWAP: {len(raj_items['VWAP'])} · "
          f"PEG: {len(raj_items['PEG'])}")

    # ── selection: INTERSECTION — both engines must agree ──
    mixed, dropped_vcp, dropped_fresh = build_mixed(vcp_items, raj_items)
    print(f"🎯 selected: {len(mixed)} rows (2Swing VCP ∩ Raj) · "
          f"dropped {dropped_vcp} unconfirmed VCP + {dropped_fresh} standalone FRESH")

    # append extra qualification tags
    for s, row in mixed.items():
        extra = [t for t in row["tags"] if t != row["family"]]
        if extra:
            row["caption"] = row["caption"] + " • +" + "+".join(extra)

    payload, count = build_payload(mixed)

    # ── TV push (Account 1 only; vendored engine's final updater) ──
    os.environ["TV_WATCHLIST_NAME"] = TV_WATCHLIST_NAME
    eng.TRADINGVIEW_WATCHLIST_NAME = TV_WATCHLIST_NAME
    accounts = eng.get_tradingview_accounts()
    if accounts:
        eng.update_tradingview_final(payload, accounts)
    else:
        print("⚠️ TV push skipped: no TradingView sessions set")

    result_payload = {
        "generatedAt": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "generatedAtIST": ist_now().strftime("%d.%m.%y %I:%M %p IST"),
        "scanName": "2Swing-Exp · Original VCP + Raj setups (FRESH/VWAP/PEG)",
        "universeSize": len(symbols),
        "vcpCount": len(vcp_items),
        "freshCount": len(raj_items["FRESH"]),
        "vwapCount": len(raj_items["VWAP"]),
        "pegCount": len(raj_items["PEG"]),
        "pushedRows": count,
        "rows": {s: mixed[s] for s in sorted(mixed)},
        "vcp": vcp_items[:80],
        "fresh": raj_items["FRESH"],
        "vwap": raj_items["VWAP"],
        "peg": raj_items["PEG"],
    }
    out_file = os.environ.get("EXP_RESULTS_FILE", "swing_exp_results.json")
    with open(out_file, "w", encoding="utf-8") as f:
        json.dump(result_payload, f, indent=2, ensure_ascii=False)
    print(f"📁 {out_file} written")

    print("\n═══ 2Swing-Exp rows ═══")
    for s in sorted(mixed):
        print(f"  {s:14s} [{mixed[s]['family']:5s}] {mixed[s]['caption'][:95]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
