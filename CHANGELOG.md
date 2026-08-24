# Changelog

## 2026-08-23 (3) — 🏭 Sector-RS prefilter on 2Swing-Exp + shared pools_union DB

Two changes per user, CRITERIA FULLY FROZEN (nothing in the VCP funnel touched):

1. **Shared stock database across all swing repos**: `stock_database.py` now
   reads `Stocks/india/pools_union.json` (2,593 NSE symbols deduped master
   watchlist — standard vol≥1L-shares + liquidity ≥₹1L/day + mid/small bench +
   overlay144) as the PRIMARY universe source on exp/main/exp2, falling back to
   the old Stocks-master → F&O → legacy-144 chain exactly as before.

2. **2Swing-Exp sector-RS prefilter** (user: *"first look for 4 strong sectors,
   consider slightly weaker ones also; do not consider the weakest"*):
   - per-symbol weighted RS vs NIFTY (1m 40% / 3m 20% / 6m 20% / 12m 20%, the
     10y backtest weights) → sector strength = median member RS → rank sectors
   - keep 🔥 top-4 STRONG + slightly weaker bands down to `SECTOR_KEEP_FRACTION`
     (75%) of sectors; the weakest quartile's members never reach the funnel
   - multi-membership respected: a stock stays if ANY of its sectors survives;
     untagged (32) symbols always in play
   - env: `SECTOR_PREFILTER=off` restores the pre-change behavior completely
   - then the UNCHANGED VCP≥11 ∩ fresh-20d-high ∩ RS>NIFTY-6m ∩ regime funnel
     runs on that narrowed universe; sector metadata lands in results JSON
## 2026-08-23 — 🌐 Universe: +65 hot-sector tickers (sugar & Aug-2026 rotation)

User report: sugar stocks staged an exceptional run (BAJAJHIND +29% in 5
days, DWARKESH +19%, BANARISUG +16%, BALRAMCHIN +11% — rally since 7 Aug,
+4–13% prints on 20 Aug 2026 after the govt halved stockholding limits) but
**none could appear on any 2Swing desk: the legacy NSE_UNIVERSE_CAPS pool had
ZERO sugar, ZERO PSU-bank, ZERO defence-major, ZERO realty names**, and names
missing there only reach the scan if the n2muelm/Stocks master happens to
include them.

Fix: `NSE_UNIVERSE_CAPS` 79 → 144. 65 Yahoo-validated tickers appended,
grouped by the rotating industries seen in Aug 2026 research:
Sugar+ethanol (22), PSU banks (12), Defence (9), Pharma-S2 leaders (3),
Realty (4), Metals (5), IT small caps (2), ConsDisc/EV (3), Energy svcs (5).
Excluded as Yahoo-unresolvable: MAGADHSUG, DHAMPURBIO, DCMSHRIND.
Universe merge is unchanged — these names are now guaranteed in every scan
via the legacy-union rule. NOTE: inclusion ≠ a pick; the exp desk still
requires VCP≥11 ∩ fresh-20d-high ∩ RS>NIFTY-6m ∩ NIFTY>50D.
## 2026-08-22 (rev.) — 🧬 4 desks: the AI overlay is its own desk now

User correction (22 Aug 2026): *"first will be dodgy (doji), second RS,
third AI, fourth 2Swing, which will be having most of the stocks."*

Desk order inside the merged watchlist `2Swing` is now:

1️⃣ **`2Swing-exp2`** — 🔥 DOJI-RETEST × VCP 11/12 (branch exp2)
2️⃣ **`2Swing-Exp`** — RS-VCP SWING, EMA-ladder SL (branch exp)
3️⃣ **`2Swing-AI`** — 🧪 main engine's AI overlay (stage2+coil+dry+≥12+RS)
4️⃣ **`2Swing`** — main tape, full 5★→4★→3★ (the most stocks)

Vendored `publish_merged_2swing.py` synced 1:1 from branch exp2.

All notable changes to **2Swing** are recorded here.

User request (22 Aug 2026): *"rename them as per their setup in their repo to
recognise them easily … push them all under tv wl in this sequence:
1) 2Swing-exp2 — doji-retest × VCP 11/12, 2) 2Swing-Exp — RS-VCP SWING
(my design, EMA-ladder SL), 3) 2Swing as it is."*

- This branch's desk is name-stamped **`2Swing-Exp`** everywhere (workflow
  title, TV section bar, README/changelog) — same as the branch.
- NEW `publish_merged_2swing.py` (identical vendored copy on `exp2`):
  composes ONE TradingView watchlist `2Swing` with 3 labelled desks in the
  contractual order **2Swing-exp2 → 2Swing-Exp → 2Swing**, pushing to all
  configured TV accounts. This desk's rows are rebuilt 1:1 from this
  branch's committed `swing_exp_results.json` (RS-VCP caption unchanged).
- The standalone watchlists `2Swing-Exp` / `2Swing-Exp2` are retired to a
  pointer note after every successful merged push (Account 1).
- RS-VCP scanner (`swing_exp_mixed.py`) untouched — its `2Swing-Exp` staging
  write is superseded by the merged push (single writer of '2Swing').

All notable changes to **2Swing** are recorded here.

## 2026-08-18 — EMA angle removed (moved to APTools)
- ema_angle_rating.py deleted: the import was dead code — angle and
  VCP coil are contradictory (tight range = flat EMA), so 2Swing's
  score has never used it. Angle stays primary in 1Pre.
- Canonical copies now live in n2muelm/APTools (with 9 tests).
- Docstring fixed: 13-Point → 11-Point.

## 2026-08-18 — Redundancy clean-up (score /13 → /11)
- Removed c8 (Close ≥ ₹10) and c11 (Volume ≥ 80,000) — both were
  ALWAYS true because the hard gates (price > ₹50, volume > 1L) run
  first; they were free points.
- c1 simplified to Close > SMA50 (Close > SMA150/200 follow from the
  c2 stack by transitivity).
- 19-filter chain: dropped the redundant c8 + vol>1L checks.
- Thresholds scaled −2 so behaviour is IDENTICAL: entry gate ≥ 8/11,
  4★ ≥ 8, 5★ ≥ 9, AI pick ≥ 10.
- Verified with synthetic equivalence test: old 13/13 == new 11/11,
  same qualification, same stars.

All notable changes to **2Swing** are recorded here.

## 2026-08-13 — 🧪 AI overlay on top of TV `2Swing`

- Live list `2Swing` now opens with the tight EXP gate (**stage-2 + coil + dry + score ≥ 12 + near 52w + beats Nifty**), max 12, 5★ only if also 19-Filter.
- 🔶 bar, then **your** full 2Swing tape (5★ → 4★ → 3★). AI names are not repeated below.
- Production entry gate / ₹5k / lower-EMA SL / RestorePoint1 tag unchanged. This is a publish-order upgrade.
- Hotfix: `ai_pick` was computed then dropped from the return dict, so the first publish had an empty AI block. Flags now travel with each name.

## 2026-08-13 — RestorePoint1

- Locked production `main` as tag **`RestorePoint1`** (see `RESTORE_POINT.md`).
- Snapshot includes ₹5k-or-skip, lower-EMA SL, T1/T2, narration title, and `🔶` star-group bars.
- Verified on Actions run `🔶 bar between 5★ / 4★ / 3★` (green on `842d57e`).
- Paired with 1Pre `RestorePoint1`.

## 2026-08-13 — 🔶 bar between 5★ / 4★ / 3★

- Same `🔶🔶🔶…` separator as the other desks, before each star group.
- Each bar is a unique length (TradingView drops duplicate `###` lines).

## 2026-08-13 — Actions title shows narration

- `workflow_dispatch` now has a **narration** input. That text is the GitHub Actions run title so you can see *what changed* instead of a generic name.

## 2026-08-13 — Always ₹5,000 risk

- Removed Nifty&lt;SMA50 half-size (₹2,500). 2Swing is **₹5,000 or skip**, same as Stocks `rules/TRADING_RULES.md`.

## 2026-08-13 — 2Swing SL is the lower EMA

- Stop was SMA10/20/50 with a 0.995 buffer and a 1.5% floor. That is gone.
- Rule: **close > EMA10 → SL = EMA20**; **EMA20 < close ≤ EMA10 → SL = EMA50**; else EMA50.
- Qty is recut from ₹5,000 / SL points, floored to 10.

## 2026-08-12 — Flat 5/4/3★ watchlist, no category sections

- Dropped HAMMER / DOJI / MARUBOZU section headers (clutter). Candle type stays **only** on the `###` line above each ticker.
- Sort **5★ → 4★ → 3★**. Only those three ratings are kept.
- TV list includes 5, 4 and 3 star (`TV_MIN_STARS=3`).

## 2026-08-12 — 5★ watchlist, TV ticker underscores, T1/T2

- TradingView list is **5★ only** (all names still written to `latest_results.json`). Override with `TV_MIN_STARS`.
- NSE tickers with `-` / `&` are pushed as TV underscores: `BAJAJ-AUTO` → `NSE:BAJAJ_AUTO`, `NAM-INDIA` → `NSE:NAM_INDIA`.
- Narration now includes **T1 = 2R** and **T2 = 3R** from the 5K stop. Watchlists cannot draw on the chart — add `2swing_targets.pine` on the layout for Stop / Target 1 / Target 2 lines.

## 2026-08-12 — Universe from n2muelm/Stocks + candle crash fix

- 2Swing no longer screens a hardcoded 79-name dict. Universe is pulled live from [`n2muelm/Stocks`](https://github.com/n2muelm/Stocks) `india/Indian_Stocks.json` (1,178 Indian names).
- Swings rows are company-style strings, not NSE codes — they are mapped through the official NSE equity list (TradingView scanner fallback) before Yahoo download.
- Batched Yahoo (80) and TradingView PDL fetches so ~1,000 names fit in Actions.
- Fixed `identify_candlestick_pattern` NameError (`high` / `open_s` / `close` undefined) that silently dropped every non-doji pass (SOTL, IOLCP, LLOYDSENGG, …).
- Hardcoded 79 remains only as a fallback / missing-ticker merge.

## 2026-08-12 — Remove scheduled run

- Dropped the weekday cron (`0 13 * * 1-5`, 18:30 IST) from `2swing.yml`.
- Workflow is **manual only** (`workflow_dispatch`). Trigger from Actions or APTrade.

## exp — persistence badge (@rpmrpm4 step-2) — 23 Aug 2026
- new persistence_badge.py: rolling results/history/persistence.json (20 sessions), per-symbol repeat counts, 🔁×N badge (≥2), persistent flag (≥4).
- badge appears in 2Swing-Exp TV caption + `repeatInWindow` on each signal + `persistence` meta block. BADGE ONLY — no pick rejected (criteria frozen).
- workflow: results/history/ added to the results-commit so the window accumulates daily.
