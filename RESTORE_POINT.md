# RestorePoint3 — 2Swing (09 Sep 2026)

User-requested restore point (09 Sep 2026) — family snapshot alongside 1Pre/2Swing/3Nifty/7Vol. Native VCP engine + Chartink merge — verified working (previous: RestorePoint2, 16 Aug).

## How to roll back
```bash
git fetch --all --tags
git reset --hard RestorePoint3
```

# RestorePoint2 — 2Swing (16 Aug 2026)

Verified-working snapshot.

## What this contains
- Native VCP engine + optional Chartink "Swing - JohnXWick" merge (include_chartink input)
- Per-account risk sizing: TV Account 1 = ₹5,000, Account 2 = ₹1,000 (both main engine and Chartink path)
- Manual trigger (workflow_dispatch via APTrade app)
- 12/12 tests green · last live run: both accounts updated (list IDs 341829632 / 340842959)

## How to roll back
```bash
git fetch --all --tags
git reset --hard RestorePoint2
```

## Secrets needed
GH_PAT_FOR_SECRETS, GH_TOKEN, TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID,
TV_SESSIONID, TV_SESSIONID_SIGN, TV_SESSIONID_2, TV_SESSIONID_SIGN_2

---

# RestorePoint3 — 2Swing GOAT v1 NON-CHOKING (28 Aug 2026, EOD-verified)

Verified-live snapshot: GOAT scoring overlay on the unified 2Swing engine (Mega VCP + AI overlay, EMA-ladder SL).

## What this contains
- **Tag `goat-v1-nonchoking-20260828-verified` @ `495ccf9`** (GOAT v1 code). Current main = same code + TV-mirror chores only.
- GOAT semantics: scoring, not filtering — goat_score = VCP 11pt + ADX/vol/200DMA/quality/RS/coil/dry bonuses (max ~21); sort by (stars, goat_score, score, price) so **count preserved, best first**; extreme demote only (ADX<12 or vol<0.8 → -1★, min 3★); conviction 0-5 → 0.5-3x sizing (base risk ₹2K, max daily ₹6K).
- **Verified 28 Aug EOD run**: 140 picks; tvPayload 140 symbols / 0 orphan ### rows; TV captions carry `ADX… Vol… 200↑/↓ C… R… G…`; scanName + goat block in latest_results.json.
- Env flags (backward compat, default = non-choking scoring): `GOAT_ADX_FILTER`, `GOAT_VOLUME_FILTER`, `GOAT_200DMA_FILTER`, `GOAT_CONVICTION_SIZING`, `GOAT_BASE_RISK=2000`, `GOAT_MAX_DAILY_LOSS=6000`, `GOAT_ADX_THRESHOLD=18`, `GOAT_VOLUME_RATIO_MIN=1.2`.

## How to roll back
```bash
git fetch --all --tags
# pre-GOAT engine:
git checkout tags/pre-goat-20260827-IST      # 536d1ed
```

## Previous restore points
- RestorePoint2 (16 Aug) — native VCP + Chartink merge, per-account sizing (5K/1K)
