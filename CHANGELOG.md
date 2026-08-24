# Changelog

## 2026-08-23 — 🗄️ Universe source = pools_union (DB refresh only, criteria frozen)

Shared master watchlist (2,593 NSE symbols) now primary, same as exp/main — user 23 Aug.
Doji-retest × VCP 11/12 gates untouched; only WHICH stocks reach the funnel changed.

## 2026-08-22 (rev.) — 🧬 4 desks: the AI overlay is its own desk now

User correction (22 Aug 2026): *"first will be dodgy (doji), second RS,
third AI, fourth 2Swing, which will be having most of the stocks."*

Desk order inside the merged watchlist `2Swing` is now:

1️⃣ **`2Swing-exp2`** — 🔥 DOJI-RETEST × VCP 11/12 (branch exp2)
2️⃣ **`2Swing-Exp`** — RS-VCP SWING, EMA-ladder SL (branch exp)
3️⃣ **`2Swing-AI`** — 🧪 main engine's AI overlay (stage2+coil+dry+≥12+RS)
4️⃣ **`2Swing`** — main tape, full 5★→4★→3★ (the most stocks)

`publish_merged_2swing.py` now splits branch main's own payload at the
`###2Swing` section marker into the AI region (desk 3) and the full tape
(desk 4). Fallback when the mirror is pending: honest "waiting on today's
2Swing main run" notes.

All notable changes to **2Swing** are recorded here.

User request (22 Aug 2026): *"rename them as per their setup in their repo to
recognise them easily … push them all under tv wl in this sequence:
1) 2Swing-exp2 — doji-retest × VCP 11/12, 2) 2Swing-Exp — RS-VCP SWING
(my design, EMA-ladder SL), 3) 2Swing as it is."*

- This branch's desk is name-stamped **`2Swing-exp2`** everywhere (workflow
  title, TV section bar, README) — same as the branch.
- NEW `publish_merged_2swing.py` (also vendored on `exp`): composes ONE
  TradingView watchlist `2Swing` with 3 labelled desks in the contractual
  order **2Swing-exp2 → 2Swing-Exp → 2Swing**, pushing to all configured
  TV accounts. Captions for this desk are rebuilt 1:1 from this branch's
  committed `swing_exp_results.json` (identical caption format).
- The standalone watchlists `2Swing-Exp` / `2Swing-Exp2` are retired to a
  pointer note after every successful merged push (Account 1).
- **Bugfix:** results were being committed to branch `exp` from the exp2
  workflow (`git push origin exp`) — now pushes to `exp2`.
- LOCKED scanner (`swing_exp_mixed.py`) untouched — conditions intact; the
  scanner's own `2Swing-Exp` staging write is superseded by the merged push.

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

## exp2 — persistence badge (@rpmrpm4 step-2) — 23 Aug 2026
- same persistence_badge.py as exp: rolling 20-session history, 🔁×N badge in TV caption (≥2), persistent list (≥4) + repeatInWindow per hit. BADGE ONLY — setup logic untouched; doji/RETEST desk rules identical.
- workflow commits results/history/ so the window accumulates.
