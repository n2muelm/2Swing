# 🔒 LOCKED — 2Swing-Exp2 conditions (user-approved, 22 Aug 2026)

**Do not modify the scanner on this branch.** `swing_exp_mixed.py` here is the
locked reference implementation of the user's final, approved setup.
Recoverable any time via the tag `RestorePoint2-exp2`.

## The system (2Swing-Exp2)

| # | Condition | Values |
|---|---|---|
| 1 | VCP score (original 2Swing engine, vendored — math untouched) | **11 or 12** |
| 2 | RUN-UP — traded above EMA10 recently | ≥ +3% in last 6 sessions |
| 3 | RETEST — candle's LOW touches EMA10 from above | band −2% / +1% |
| 4 | HOLD — that candle CLOSES back above EMA10 | close > EMA10 |
| 5 | DOJI — body ≤30% **and** wicks ≥70% of the candle | else flagged ⭐ RETEST |
| 6 | EXTENSION GUARD — last close not too far above EMA10 | ≤ +5% (EMA10 only) |

**Trade rules:** SL = retest-candle low · T1/T2 = 2R / 3R · ₹5,000 risk ·
quantity floor-10 · TV push = `2Swing-Exp` watchlist, **Account 1 only**.

## Calibration references

- **MUNJALAU** (20 Aug 2026): EMA10 ₹112.78 · low ₹112.21 · close ₹115.13 —
  the doji-on-EMA10 hold the user approved.
- **DEEPINDS** (19 Aug 2026): big red candle retesting EMA10 — allowed as
  ⭐ RETEST (doji preferred, not mandatory).
- Doji definition narrowed from body ≤20% (too strict) to body ≤30% + wicks
  ≥70% per user.
- Extension guard is EMA10-only; names >5% above EMA20 are allowed
  (user: "rule out only the ones 5% above ema10").

## Experiment changes must go elsewhere

The `exp` branch remains the live experiment. If a new rule is tested:
copy this file to `exp` (never edit the locked copy), change it there, and
only after user approval lock the new version here again.
