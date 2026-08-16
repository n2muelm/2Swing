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
