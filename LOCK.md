# 🔒 2Swing — CONDITIONS LOCK (08 Sep 2026)

User order, 08 Sep 2026: *"ye conditions ko save and lock kar do ab change nahi
karenge."* From this commit on, **every run starts with a lock check**
(`lock_check.py`, first workflow step). If any file below differs by even one
byte, the run is **REFUSED** — red, loud, nothing scans, nothing pushes.
A silent condition change is structurally impossible now.

## What is locked (sha256 pinned in `LOCK_HASHES.json`)

| File | What it pins |
|---|---|
| `swing_engine.py` | Main 2Swing desk — 19 Chartink cash filters OR Mega-VCP 11/11 + coil (w1<w2<w3), dry-up, weekly SMA200, AI overlay (stage2+coil+dry+≥10+near 52w+RS), star logic, 5K qty rule |
| `swing_engine_original.py` | Vendored original engine (shared helpers for desks) |
| `doji_desk.py` | **2Swing-exp2 — DOJI-RETEST × VCP 11/12 (user-locked 22 Aug, RestorePoint2-exp2)**: VCP 11+, run-up ≥3%, EMA10 retest (band -2/+1%), hold above, doji body ≤30%/wicks ≥70%, guard ≤5% above EMA10. No weak-evening-star skip (doji-on-EMA10 = morning star, kept per user) |
| `rsvcp_desk.py` | **2Swing-Exp — RS-VCP (user design)**: VCP 11+ · NIFTY > SMA50 regime · RS 6m > NIFTY · fresh 20d-high · EMA-ladder SL (close>EMA10→EMA20 else EMA50) |
| `publish_merged_2swing.py` | Merged '2Swing' TV list — 7-section order, exact captions (doji: `⭐⭐⭐ 🟢 BUY Q … • SL … • SL ₹ … (EMA) • T1/T2 • ₹ • SYM`, max 3 stars, no clutter), desk-FAILED ⚠️ sections, stale-results (skipped-desk) gate, both TV accounts |
| `run_desk.py` | Desk runner — crash → `<desk>.FAILED` + run continues (desks never hide each other) |
| `fetch_market_data.py` | Market data: daily pkl cache + 4-day delta (early abort: hard-block <40% @15 batches, stale/truncated window <25% fresh @15 batches, median ticker date as freshness baseline), merge-never-replace, ≥70% accept, SEVERE <25% loud re-run note, ^NSEI guard |
| `update_market_cache.py` | Cache publish + post-publish heal (15s probe → skip if window hard; else ≤200 missing tickers) |
| `star_rating.py` | Star/rating helpers |
| `chartink_to_tradingview.py` | TV push mechanics (headers, sessions, sizing) |
| `stock_database.py` | Universe loader — pools_union master watchlist (user-decree 23 Aug, rev 4, shared across swing repos) + fallbacks |
| `requirements.txt` | Pinned deps (pandas==3.0.5, numpy==2.4.6, yfinance==1.7.0) — versions that produced the verified results |
| `.github/workflows/2swing.yml` | The unified pipeline itself: 3 desks ALWAYS run (no pause, no switch, no if-gate on desks), one download, merged publish always, cache update always |
| `.github/workflows/ci-tests.yml` | Test gate (must stay on) |
| `lock_check.py` | This guard (so the guard itself can't be removed silently) |

## Not locked (allowed to change, no conditions)
`accounts.json` (TV credentials, stays in secrets), results JSONs, mirror files,
`README/CHANGELOG/RESTORE_POINT`, `day1/`, `backups/`, `docs/`, `data/` reference
tables (universe is fetched live from n2muelm/Stocks at run time), tests.

## To change a locked file (only with explicit user approval)
1. Make the edit.
2. Update the pin in the SAME commit: `python3 -c "import hashlib,json; json.dump(hashlib.sha256(open('<file>','rb').read()).hexdigest())"` — or simply re-run the pin script and commit `LOCK_HASHES.json` together.
3. Note the change in this file (what + why + user OK).

## Re-pin log
- **08 Sep 2026 (night):** `.github/workflows/2swing.yml` re-pinned — 08 Sep (night): +Telegram failure alerts with EXACT error details (failed-step log tail, run link) — infrastructure only, zero condition change
- **08 Sep 2026 (evening, audit):** `swing_engine.py` + `publish_merged_2swing.py` re-pinned —
  ONE metadata fix: the main desk's `latest_results.json.lastUpdated` was the runner's UTC
  wall time under an "IST" label (GH runners are UTC). No filter/score/condition byte changed.
  The fix adds `generatedAt` (ISO UTC) and writes true IST, and the publisher's freshness
  gate (new, same commit) verifies desk files are from THIS run.

Any lock violation shows up as a RED run with `🔒🚨 FILTER LOCK VIOLATION` in
the step "🔒 Filter lock check" — you will always see it in Actions.

---

## 🔓 Approved changes log (explicit user approval required — none without it)

| Date | File | Change | Approval |
|---|---|---|---|
| 08 Sep 2026 | (all 15) | Initial lock — "conditions ko save and lock kar do ab change nahi karenge" | User order |
| 08 Sep 2026 | all (metadata re-pin) | lastUpdated UTC→IST fix + generatedAt in publish output only — **no condition touched** | Audit, same day |
| 09 Sep 2026 | `.github/workflows/2swing.yml` | ⛓ **Chain step added (last step, `if: success()`)**: on 2Swing success, auto-dispatch 7Vol repo's `7vol.yml` (master). No filter/condition touched. | **User order 09 Sep 2026: "hang 7Vol with 2Swing, 2Swing chale 7Vol bhi automatically chalni chahiye. do that"** |
| 15 Sep 2026 | `swing_engine.py`, `chartink_to_tradingview.py`, `LOCK_HASHES.json` | **NSE gap-fill (data plumbing) + `import time` fix + `load_config` accepts array-form accounts.json (crash fix — Chartink step was exit 1 on the repo's own committed config). All filter/condition/threshold code byte-identical. Re-pin also heals the 15-Sep gap-fill commit.** | **User order 15 Sep 2026: "Pending issues fix kardo"** |
| 15 Sep 2026 | `swing_engine.py`, `LOCK_HASHES.json` | **NSE session hardening (data plumbing only):** 3Nifty-proven warm-up port (option-chain page first, Accept-Encoding, Chrome 120 UA) + 503/429 throttle handling = fresh-cookie re-warm-up + back-off, 3 attempts (laptop got 503 x3 at 22:41 IST with old homepage-only warm-up while 3Nifty worked). No condition touched. | **User order 15 Sep 2026: "Pending issues fix kardo"** |
| 15 Sep 2026 | `swing_engine.py`, `LOCK_HASHES.json` | **TV push failure = LOUD run failure (user rule: no silent skips).** `update_tradingview_final` return value now checked in main() — all-accounts-failed → SystemExit(1); watchlist-not-found prints ❌ (was silent continue). 14 Sep 23:42 incident: TV 2Swing stayed stale (14.09 01:52 PM) while the run reported SUCCESS. No filter/condition changed. | **User 15 Sep 2026: "I doubt 1Pre and 2Swing are getting updated in tradingview"** (verified: 1Pre updated, 2Swing stale) |
| 15 Sep 2026 | `swing_engine.py`, `LOCK_HASHES.json` | **NSE 503 diagnostics + bigger back-off (data plumbing only):** on first 503 prints cookie names + 120-char body snippet (to identify Akamai challenge vs plain throttle); back-off 2s/4s → 3s/8s. No condition touched. | **User 15 Sep 2026: NSE gap-fill 503 persists even with 3 attempts (07:46 pre-market run)** |
| 16 Sep 2026 | `chartink_to_tradingview.py`, `LOCK_HASHES.json`, `LOCK.md` | **Chartink->TV sync crash fix (display/plumbing only — zero condition/threshold byte changed):** `tradingview_sync_time_section` returned a 2-tuple that `build_2swing_watchlist_symbols` inserted as a single element → `AttributeError: 'tuple' object has no attribute 'startswith'` blocked every Chartink->TV push (introduced 08 Sep, still present in RestorePoint3). Now returns one timezone-aware UTC string (`datetime.now(timezone.utc)`); also removes the `datetime.utcnow()` DeprecationWarning seen in v17. Re-pin. | **User approval — "apply" this session** |
| 16 Sep 2026 | `chartink_to_tradingview.py`, `swing_engine.py`, `LOCK_HASHES.json`, `LOCK.md` | **Display/plumbing cleanups (zero condition/threshold change):** (a) real last-bar candle label in `format_tvwl_line` replaces the fake SL-parity DOJI/HAMMER; (b) removed dead unreachable block in `get_ema_support_sl`; (c) `_yf_download_quiet` wrapper silences yfinance's '$TICKER.NS: No data found, symbol may be delisted' stderr noise (false positives for valid NSE tickers) while keeping real errors. Re-pin. | **User approval — "perform all fix" this session** |
| 16 Sep 2026 | `chartink_to_tradingview.py`, `swing_engine.py`, `LOCK_HASHES.json`, `LOCK.md` | **24h format + swing_engine IST fix (display/plumbing):** chartink leg 'Last updated' -> 24h; swing_engine `ist_now` was naive `datetime.now()+5:30` (wrong +5:30 on IST host) -> now `datetime.now(timezone.utc)+5:30`; both legs + Telegram headers -> 24h `%H:%M`. Zero condition change. Re-pin. | **User request (24h) + found naive-time bug in swing leg** |
