# 2Swing Restore Points

## RestorePoint1 *(current)*

Stable snapshot of production `main` after the 13 Aug 2026 desk lock:

- **Tag:** `RestorePoint1`
- **Commit:** `842d57e9c46236da68c739439c5656d93facecd2` (desk code; this tag also carries these docs)
- **Created:** 13 August 2026, 22:10 IST
- **Release:** [RestorePoint1 — Stable 2Swing](https://github.com/n2mu2/2Swing/releases/tag/RestorePoint1)

Locked behaviour:

- Workflow is **manual only** (`workflow_dispatch`). No cron.
- Actions run title is the `narration` input (what changed), not the generic workflow name.
- Universe is the full `n2mu2/Stocks` India master (~1,173 official NSE codes). No 1Pre-style liquidity cut at the book. Inside the screen: price ≤ ₹50 or today’s vol ≤ 1L → drop. Need 252 daily + 50 weekly bars.
- **SL** is the **lower EMA**: close > EMA10 → EMA20; else EMA50 (missing EMA50 → close × 0.95). No 0.995 buffer. No 1.5% floor.
- Risk is **₹5,000 or skip**. No ₹2,500 / half-qty / Nifty&lt;SMA50 cut. Qty floored to 10, min 10. Entry and SL rounded to the nearest rupee before sizing.
- Targets on the TV line: **T1 = 2R**, **T2 = 3R**.
- **Longs only.** No short sleeve.
- **Stars** are VCP / Minervini score, not EMA angle:
  - 5★ if (score ≥ 11 and coil) or squat-reversal or (score ≥ 10 and tennis-ball)
  - 4★ if score ≥ 10
  - else 3★
- Entry gate: **19-Filter Chartink** **or** Mega VCP score ≥ 10 with (coil+dry or SMA stack + close > SMA10).
- TV `2Swing` is 5★ → 4★ → 3★ with an `🔶🔶🔶…` bar (22+, unique length) before each star group.
- Human overlay (not code): prefer 19-Filter + `[VCP COIL]` + score 12–13. Raw 5★ is loose.

Verified live on 13 Aug 2026: Actions run **`🔶 bar between 5★ / 4★ / 3★`** green on `842d57e`.

Paired with **1Pre `RestorePoint1`** (`b3aa2ed` / release [RestorePoint1 — Stable 1Pre](https://github.com/n2mu2/1Pre/releases/tag/RestorePoint1)).

## Create a recovery branch

```bash
git fetch --tags
git switch -c restore-restorepoint1 RestorePoint1
```

This creates a new branch from the restore point without changing `main`.

## Return to the current production branch

```bash
git switch main
```

> Do not reset or force-push `main` unless restoration has been explicitly approved and the recovery branch has been verified.
