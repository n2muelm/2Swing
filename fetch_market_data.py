#!/usr/bin/env python3
"""2Swing UNIFIED run — step 1/5: fetch shared market data ONCE (08 Sep 2026 merge).

One universe + one Yahoo download + one TradingView PDL/PDH fetch — all three
desks (2Swing main swing / 2Swing-exp2 doji-retest / 2Swing-Exp RS-VCP) read
market_data.pkl instead of each re-downloading. Before the merge each desk
downloaded the full 2593 × 5-year universe itself (3× Yahoo load → self
rate-limit → silent empty data → shrunken lists). Now: one download, one
back-off ladder, one loud completeness log line.
"""
import gzip
import os
import pickle
import sys

import swing_engine as se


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
    frames = se._download_yahoo_batched(yf_tickers, period="5y", batch_size=50, workers=4)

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
