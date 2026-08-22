# Strategy Reference — 3 Setups Worth Adopting (idea-level)

> Source: public research-style library `Raj1984/swing-trading-strategies`
> (reviewed 22 Aug 2026). These are published, attributed methodologies
> (Minervini, O'Neil, Dan Zanger, Brian Shannon). **Ideas only — no code
> copied.** Any implementation will be written from the published rules
> below, with our own math, our own tests, and our own vendored files
> (formula isolation).
>
> Where it fits: **1Pre** (pre-open/intraday engine) and **2Swing**
> (daily swing engine).

---

## 1. Trend Template "Fresh Pass" → 2Swing

**Origin:** Mark Minervini — *Trade Like a Stock Market Wizard* (2013);
"fresh pass" framing is a derived specialisation.

**The 8-point Trend Template (a stock qualifies when ALL are true):**

1. Price > SMA150 **and** Price > SMA200
2. SMA150 > SMA200
3. SMA200 rising ≥ 1 month (preferably 4–5)
4. SMA50 > SMA150 **and** SMA50 > SMA200
5. Price > SMA50
6. Price ≥ 30% above 52-week low
7. Price within 25% of 52-week high
8. RS rank in top quartile (≥ 70)

**The Fresh-Pass trigger:** the FIRST day in the last N days (≈20) where
all 8 flip true together, after previously failing ≥ 2 of them.

**Why it's better than a static filter:** names already deep in the template
have run far from their breakout (worse R, worse drawdown). The fresh-pass
day is the moment the stock *joins the leadership cohort* — earliest entry
with the tightest risk.

**Exits (from the source):** SL = tighter of (1.5×ATR below entry, SMA50) ·
T1 = 2×ATR (scale 33%) · trail via swing-low/SMA50 · hard exit on close
below SMA50 or any template condition failing.

### Why this helps 2Swing specifically
- Our engine computes **SMA50/150/200, 52w highs/lows, and RS already** —
  all 8 conditions are cheap additions (~30 lines).
- We currently screen the template *statically* (any pass = candidate).
  Adding the **fresh-pass gate** would surface the *first qualifying day*
  instead of re-listing names that have been Stage-2 for weeks.
- Natural fit as a new signal tier (e.g. `⭐ TREND_FRESH` alongside the
  VCP engine), pushing to the 2Swing watchlist with the 5K-risk narration.

---

## 2. VWAP Reclaim → 1Pre (post-open) / 2Swing (swing confirmation)

**Origin:** Brian Shannon — *Technical Analysis Using Multiple Timeframes*
(2008); institutional execution concept.

**Rules:**
1. Stock sells off below VWAP in the first 30–60 minutes
2. Price reclaims and CLOSES above VWAP
3. Stock is above daily SMA20 (pullback within an uptrend — not a
   dead-cat bounce)
4. Higher-TF trend aligned (e.g. daily SMA20 rising)

**Why it works:** institutions benchmark execution against VWAP; dips below
it attract benchmark buying, and the reclaim forces shorts to cover —
institutional dip-buying + short-covering + a "losing→winning" shift all
stack at the same moment.

### Why this helps us specifically
- **1Pre:** our scan runs 09:08–09:15 (pre-open) — VWAP doesn't exist yet,
  so this becomes a **second-pass rule**: the 09:30–10:00 re-run finds
  pre-open picks that dipped below session VWAP and reclaimed — a concrete
  intraday entry confirmation we don't currently have.
- **2Swing:** at 15:20, "today's close > VWAP after an intraday dip" is a
  cheap confirmation filter on top of existing breakout candidates
  (we already fetch intraday bars for the exp engines).

---

## 3. Power Earnings Gap (PEG) → 1Pre (follow-up tier)

**Origin:** Dan Zanger / Mark Minervini.

**Rules:**
1. Gap up ≥ 5% on an earnings announcement
2. Gap-day volume ≥ 2× the 50-day average
3. **3-day hold test:** gap does not fill within 3 days (price stays
   above the pre-gap close)
4. RS rank > 60 · sector RS positive · price > SMA50

**Why it works:** a big earnings gap forces institutions to buy
aggressively at the new level; the unfilled gap becomes a defended
institutional floor.

### Why this helps 1Pre specifically
- 1Pre already scans daily gap-ups pre-open — but it treats every gap the
  same. PEG's contribution is the **follow-up filter**: re-check the gap
  list on days 3–5; names whose gap *held* get flagged as institutional
  floors (highest-conviction hold candidates), names that filled get
  dropped. A small `PEG_HOLD` tag on the daily results is all it needs.

---

## Adoption plan (whenever you say go)

| Setup | Repo | Effort | Suggested signal |
|---|---|---|---|
| Trend Template Fresh Pass | 2Swing (engine) | ~1 day | `TREND_FRESH` ⭐⭐⭐ tier + 5K narration |
| VWAP Reclaim | 1Pre (post-open) + 2Swing | ~half day | confirm filter on existing picks |
| PEG hold test | 1Pre | ~half day | `PEG_HOLD` tag on daily gap results |

All three are **published/public methodologies** — no licence or
attribution concerns. Implementations would be our own code + tests, per
the formula-isolation rule (each repo keeps its own vendored copy).
