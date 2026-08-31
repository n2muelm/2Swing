# Changelog

## 2026-08-28 — 🐐 GOAT v1 NON-CHOKING (scoring, not filtering) — tag `goat-v1-nonchoking-20260828-verified`

`swing_engine.py` (`495ccf9`) — GOAT overlay on the unified design (19 Chartink cash filters + Mega VCP 11-pt composite, EMA-ladder SL, 5K qty rule):

- **`goat_calc_metrics(df)`**: Wilder ADX (fallback), vol_ratio (today/avg20), above_200dma, sma20/50/200, quality_score (above200 + vol + ADX)
- **`goat_score_2swing`** = VCP 11pt + bonuses: ADX>18 +1 / >25 +1, vol>1.5 +1 / >2.0 +1, above200DMA +1, quality≥2 +1, beats-Nifty RS +1, near-52w-high +1, coil +1, dry-up +1 (max ~21)
- **Sort by (stars, goat_score, score, price)** → count preserved, best first — **no filtering** (user decree: keep ~235, no choking)
- Extreme demote only: ADX<12 or vol<0.8 → -1★ (min 3★)
- Conviction 0-5 → sizing 0.5x/1x/2x/3x (GOAT_BASE_RISK=2000, GOAT_MAX_DAILY_LOSS=6000) → qtyConviction + goatRisk in JSON and TV
- TV caption: `ADX52 Vol1.01x 200↑ C5 R6K G18`; `scanName = "2Swing GOAT (PineScript Mega VCP + AI overlay + ADX/Vol/200DMA scoring)"`; `output_data.goat = {adx_threshold: 18, volume_min: 1.2, filter_mode: "non-choking scoring only", conviction_sizing: true, base_risk: 2000, max_daily_loss: 6000}`
- **Verified 28 Aug EOD run**: 140 picks (count tracks market — 235 on 27 Aug → 140 on 28 Aug, not choking), tvPayload integrity: 140 symbols / 0 orphan ### rows, GOAT tags on all captions
- Env flags (backward compat; default = scoring-only, never filtering): `GOAT_ADX_FILTER`, `GOAT_VOLUME_FILTER`, `GOAT_200DMA_FILTER`, `GOAT_CONVICTION_SIZING`, `GOAT_ADX_THRESHOLD=18`, `GOAT_VOLUME_RATIO_MIN=1.2`
- Tags: GOAT v1 = `495ccf9` (tag `goat-v1-nonchoking-20260828-verified`); pre-GOAT engine = `536d1ed` (tag `pre-goat-20260827-IST`)

## 2026-08-23 — 🗄️ Universe source = pools_union (DB refresh only, criteria frozen)

`stock_database.py` now scans the shared master watchlist `Stocks/india/pools_union.json`
(2,593 NSE symbols: standard + liquidity + mid/small bench + overlay144). Same file is the
primary DB on exp and exp2 — per user, 23 Aug: *"keep this stock database across all swing
repos but don't change any filter criteria."* Fallback chain (Indian master → F&O → legacy)
untouched. No gate/score/SL/publisher change; only WHICH stocks reach them.

## 2026-08-23 — 🌐 Universe: +65 hot-sector tickers (sugar & Aug-2026 rotation)

Same fix as branch exp `4471852` (see exp CHANGELOG for the diagnosis):
`NSE_UNIVERSE_CAPS` 79 → 144 with Yahoo-validated tickers for Sugar+ethanol,
PSU banks, Defence, Pharma stage-2 leaders, Realty, Metals, IT small caps,
ConsDisc/EV and Energy services — the industries rotating in Aug 2026 that
were absent from the legacy pool. Union-merged into every scan universe.

## 2026-08-22 (rev.) — 🧬 4 desks: the AI overlay is its own desk now

User correction (22 Aug 2026): *"first will be dodgy (doji), second RS,
third AI, fourth 2Swing, which will be having most of the stocks."*

Desk order inside the merged watchlist `2Swing`:

1️⃣ **`2Swing-exp2`** → 2️⃣ **`2Swing-Exp`** → 3️⃣ **`2Swing-AI`** →
4️⃣ **`2Swing`** (full tape, most stocks).

`publish_merged_2swing.py` now splits branch main's own payload at the
`###2Swing` section marker into the AI region (desk 3) and the full tape
(desk 4) via `split_main_desk()`. Synced to all branches (main/exp/exp2).

All notable changes to **2Swing** are recorded here.

User request (22 Aug 2026): *"Total how many techniques are working under/for
2Swing? rename them as per their setup in their repo to recognise them
easily. then push them all under tv wl in this sequence: 1) 2Swing-exp2 —
your doji-retest × VCP 11/12, 2) 2Swing-Exp — RS-VCP SWING (my design,
EMA-ladder SL), 3) 2Swing as it is."*

Answer: **3 active techniques** — 🔥 DOJI-RETEST × VCP 11/12 (`exp2`,
locked), RS-VCP SWING (`exp`, user design), and the main 2Swing engine
(`main`). Plus parked: Gann 1D (retired), Raj FRESH/VWAP/PEG (parked),
1Pre-Exp Chartink mirror (paused by repo variable).

- Desks are name-stamped after their branches: `2Swing-exp2`, `2Swing-Exp`,
  `2Swing` — visible as section bars inside the single TV watchlist `2Swing`.
- `swing_engine.py` now embeds `tvPayload` + `tvPayloadsByAccount` inside
  `latest_results.json` (mirror of exactly what this engine pushes) so the
  exp/exp2 merged publisher can re-publish desk 3 *as it is*. Push behaviour
  itself is unchanged.
- Chain rebuilt: `main` ✅ → dispatch `exp2` ✅ → dispatch `exp`
  (`chain-exp2.yml` + reworked `chain-exp.yml`); each branch republishes the
  merged list. No cron anywhere.
- Legacy standalone lists `2Swing-Exp` / `2Swing-Exp2` retire to a pointer
  note automatically after each merged push (Account 1); the manual
  *Clear Experimental Watchlists* workflow now writes the same pointer.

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

## main — watchlist priority ordering (23 Aug 2026, user directive)
- '2Swing' payload: inside each ⭐ block, rows strictly quality-descending (stars → score → price). Previously scan-alphabetical.
- merged publisher: desk rows sorted — exp: repeatInWindow → score → RS; exp2: DOJI > RETEST, then repeat → score. Captions now carry the 🔁×N persistence badge.
- tombstone: publish_merged_2swing imports swing_engine(=live) when vendored swing_engine_original is absent — main suite now 100% green.
