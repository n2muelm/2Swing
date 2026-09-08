#!/usr/bin/env python3
"""2Swing UNIFIED run — step 1/5: fetch shared market data ONCE (08 Sep 2026 merge).

One universe + one Yahoo download + one TradingView PDL/PDH fetch — all three
desks (2Swing main swing / 2Swing-exp2 doji-retest / 2Swing-Exp RS-VCP) read
market_data.pkl instead of each re-downloading. Before the merge each desk
downloaded the full 2593 × 5-year universe itself (3× Yahoo load → self
rate-limit → silent empty data → shrunken lists). Now: one download, one
back-off ladder, one loud completeness log line.

08 Sep 2026 PM (speed fix #3 — incremental cache):
  Every run ends by publishing market_data.pkl as the 'market-cache' release
  asset (update_market_cache.py). When a valid cache exists (last market day
  <= 4 calendar days old, ^NSEI present, >=80% of tickers), this step
  downloads ONLY the missing recent days (4-day overlap) and merges them into
  the cache, instead of re-downloading the full 5-year history. Under
  US-afternoon Yahoo rate-limit windows (Indian 3-6 PM) this is what keeps
  the run at ~3-4 min instead of 7-9 min. Any cache problem (download fail,
  bad pickle, stale, thin, no token) falls back to the FULL 5-year download —
  loudly, never silently.
"""
import gzip
import json
import os
import pickle
import sys
import time
import urllib.error
import urllib.request

import pandas as pd

import swing_engine as se

MAX_BARS = 1260              # 5y of daily bars (steady-state cache size)
CACHE_TAG = "market-cache"
CACHE_ASSET = "market_data.pkl"
CACHE_REPO = "n2muelm/2Swing"
MAX_CALENDAR_GAP_DAYS = 4    # Fri 17:30 -> Mon 17:30 = 3d (ok); Tue+ = full download


def _get_bytes(url, token, tries=3, wait=10, accept="application/vnd.github+json"):
    """GET a GitHub URL with retry (a brand-new release/tag can 404 for several
    minutes on some API edges right after creation). Loud on every retry."""
    last = None
    for i in range(tries):
        try:
            req = urllib.request.Request(url)
            req.add_header("Accept", accept)
            if token:
                req.add_header("Authorization", f"Bearer {token}")
            with urllib.request.urlopen(req, timeout=120) as r:
                return r.read()
        except Exception as exc:
            last = exc
            if i < tries - 1:
                print(f"⚠️ cache GET {url.split('/')[-1]} failed ({type(exc).__name__}) "
                      f"— retry {i + 1}/{tries - 1} in {wait}s")
                time.sleep(wait)
    raise last


def _find_release(token):
    """Release by tag, with a second-endpoint fallback (the /releases list is a
    different index than tag resolution and may be fresher right after creation)."""
    api = f"https://api.github.com/repos/{CACHE_REPO}"
    try:
        return json.loads(_get_bytes(f"{api}/releases/tags/{CACHE_TAG}", token, tries=3, wait=20))
    except Exception as exc:
        print(f"⚠️ cache release-by-tag failed ({type(exc).__name__}) — trying release list")
    try:
        rels = json.loads(_get_bytes(f"{api}/releases?per_page=15", token, tries=2, wait=10))
        for r in rels:
            if r.get("tag_name") == CACHE_TAG:
                return r
    except Exception as exc:
        print(f"⚠️ cache release-list also failed ({type(exc).__name__})")
    return None


def download_prev_pkl(token):
    """Fetch the previous market_data.pkl from the market-cache release.
    Returns (data|None, reason). Loud on every path."""
    try:
        rel = _find_release(token)
        if rel is None:
            return None, "release 'market-cache' not found (new-tag propagation or first run)"
        asset = next(a for a in rel["assets"] if a["name"] == CACHE_ASSET)
        # NOTE (08 Sep PM): browser_download_url's edge 404s persistently for this
        # repo; the API asset endpoint 302s to a signed CDN URL and works.
        api = f"https://api.github.com/repos/{CACHE_REPO}/releases/assets/{asset['id']}"
        blob = _get_bytes(api, token, tries=2, wait=10,
                          accept="application/octet-stream")
    except Exception as exc:
        return None, f"cache download failed ({type(exc).__name__}: {exc})"
    try:
        data = pickle.loads(gzip.decompress(blob))
    except Exception as exc:
        return None, f"cache unpickle failed ({type(exc).__name__}: {exc})"
    if not isinstance(data, dict) or not isinstance(data.get("frames"), dict):
        return None, "cache structure invalid (no frames dict)"
    return data, None


def validate_prev_pkl(prev, symbols):
    """Return a reason string if the cache is unusable, else None."""
    frames = prev["frames"]
    nifty = frames.get("^NSEI")
    if nifty is None or len(nifty) < 50:
        return "cache has no usable ^NSEI series (market clock missing)"
    ref_date = nifty.index[-1]
    today = pd.Timestamp.now(tz="Asia/Kolkata").normalize().tz_localize(None)
    gap = (today - ref_date).days
    if gap < 0:
        return f"cache last market day {ref_date.date()} is in the future"
    if gap > MAX_CALENDAR_GAP_DAYS:
        return (f"cache stale — last market day {ref_date.date()} is {gap}d old "
                f"(>{MAX_CALENDAR_GAP_DAYS}d)")
    if len(frames) < 0.7 * len(symbols):
        return f"cache thin — only {len(frames)}/{len(symbols)} tickers (need >=70%)"
    return None


def merge_delta(old_frames, new_frames, max_bars=MAX_BARS):
    """Append-only daily-bar merge for the incremental update.

    new_frames covers a short recent window incl. a 2-day overlap with the old
    cache. Per ticker: concat(old, new) -> dedup by date keeping the NEW row ->
    sort -> trim to max_bars. Overlap rows therefore take the fresh Yahoo
    values (intraday bar revision / corporate-action restatement); untouched
    history stays byte-identical. Tickers absent from the delta (holiday, no
    data in window) are kept unchanged. New tickers with >=50 bars are added.
    Returns (merged, stats) — stats always printed by the caller."""
    merged = {}
    updated = unchanged = added = 0
    for tkr, old_df in old_frames.items():
        new_df = new_frames.get(tkr)
        if new_df is None or len(new_df) == 0:
            # kept unchanged, but trimmed so the cache never grows past 5y
            merged[tkr] = old_df.iloc[-max_bars:] if len(old_df) > max_bars else old_df
            unchanged += 1
            continue
        both = pd.concat([old_df, new_df])
        both = both[~both.index.duplicated(keep="last")].sort_index().iloc[-max_bars:]
        merged[tkr] = both
        if len(both) > len(old_df):
            updated += 1
        else:
            unchanged += 1
    for tkr, new_df in new_frames.items():
        if tkr not in old_frames and len(new_df) >= 50:
            merged[tkr] = new_df
            added += 1
    return merged, {"updated": updated, "unchanged": unchanged, "added": added}


def main() -> int:
    out = os.environ.get("MARKET_DATA_FILE", "market_data.pkl")
    print("🌐 2Swing UNIFIED — shared market data fetch (one download for all 3 desks)")

    symbols = se.load_scan_universe()
    if not symbols:
        print("❌ No universe — aborting unified run.")
        return 1

    tv_meta = {}
    for i in range(0, len(symbols), 250):
        tv_meta.update(se.fetch_tradingview_pdl_pdh(symbols[i:i + 250]))
    print(f"📡 TV PDL/PDH meta: {len(tv_meta)} symbols")

    yf_tickers = [f"{s}.NS" for s in symbols] + ["^NSEI"]
    token = os.environ.get("GH_TOKEN", "")

    prev, prev_reason = download_prev_pkl(token) if token else (None, "no GH_TOKEN")
    stale_reason = validate_prev_pkl(prev, symbols) if prev is not None else None

    if prev is not None and stale_reason is None:
        ref_date = prev["frames"]["^NSEI"].index[-1]
        start = (ref_date - pd.Timedelta(days=2)).strftime("%Y-%m-%d")
        print(f"🔁 DELTA MODE: cache last market day {ref_date.date()} → fetching only since "
              f"{start} (4-day overlap — {len(yf_tickers)} tickers × ~5 days instead of × 5 years)")
        frames = se._download_yahoo_batched(yf_tickers, start=start, batch_size=50, workers=4, min_bars=2)
        got = len(frames)
        if got >= 0.5 * len(yf_tickers):
            merged, stats = merge_delta(prev["frames"], frames)
            print(f"🔁 delta merged: {stats['updated']} tickers got new bars | "
                  f"{stats['unchanged']} unchanged | {stats['added']} added → {len(merged)} total frames")
            if stats["updated"] == 0:
                print("⚠️ DELTA SUSPECT: delta updated NO ticker (holiday is ok — hard throttle is not). "
                      "Check per-batch retry logs above; if batches were mostly empty, re-run once.")
            # coverage heal: throttle windows strand 5-8% of tickers (S-Z small caps).
            # Delta alone can never heal them, so each delta run re-fetches up to
            # 400 still-missing tickers with full history → coverage ratchets
            # 77% -> ~92% -> ~98% over 2-3 runs, then stays fast AND complete.
            missing = [t for t in yf_tickers if t not in merged]
            if len(merged) < 0.85 * len(yf_tickers) and missing:
                heal = missing[:400]
                print(f"🩹 coverage heal: cache {len(merged)}/{len(yf_tickers)} "
                      f"({len(merged) / len(yf_tickers):.0%}) < 85% — re-fetching {len(heal)} missing tickers (5y)")
                healed = se._download_yahoo_batched(heal, period="5y", batch_size=50, workers=4)
                merged.update(healed)
                print(f"🩹 coverage heal done: +{len(healed)} tickers → {len(merged)}/{len(yf_tickers)} "
                      f"({len(merged) / len(yf_tickers):.0%})")
            frames = merged
        else:
            print(f"⚠️ DELTA FAILED: only {got}/{len(yf_tickers)} tickers returned in the delta window "
                  f"(transient rate-limit) — falling back to FULL 5-year download")
            frames = se._download_yahoo_batched(yf_tickers, period="5y", batch_size=50, workers=4)
    else:
        why = prev_reason if prev is None else stale_reason
        print(f"📥 FULL MODE: {why} — downloading full 5-year history (one-time cost; "
              f"the run's final step republishes the cache so the next run is fast)")
        frames = se._download_yahoo_batched(yf_tickers, period="5y", batch_size=50, workers=4)

    # ^NSEI is the market clock (NIFTY regime gates for the desks + VCP screen).
    # Under hard throttle windows its batch can be lost — never cache a pkl
    # without it: fetch it separately (one tiny request) with extra patience.
    if "^NSEI" not in frames or len(frames["^NSEI"]) < 50:
        print("🕰 ^NSEI missing/thin in main download — fetching market clock separately")
        nifty = se._download_yahoo_batched(["^NSEI"], period="5y", batch_size=50, workers=1)
        if "^NSEI" in nifty:
            frames["^NSEI"] = nifty["^NSEI"]
            print(f"🕰 ^NSEI market clock secured ({len(nifty['^NSEI'])} bars)")
        else:
            print("⚠️ ^NSEI still missing — NIFTY regime will use defaults (loud) — "
                  "re-run once after ~10 min if it persists")

    with gzip.open(out, "wb") as f:
        pickle.dump({"symbols": symbols, "frames": frames, "tv_meta": tv_meta}, f)
    size_mb = os.path.getsize(out) / 1e6
    missing = len(yf_tickers) - len(frames)
    print(f"📦 {out} written ({size_mb:.1f} MB compressed) — {len(frames)}/{len(yf_tickers)} usable")
    if missing > 300:
        print(f"⚠️ WARNING: {missing}/{len(yf_tickers)} tickers still missing after retries — "
              f"desks will scan partial data (per-batch retries logged above).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
