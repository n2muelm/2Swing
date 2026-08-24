# 2Swing — Unified Swing Engine

**Restore point:** [`RestorePoint1`](https://github.com/n2muelm/2Swing/releases/tag/RestorePoint1) — see [`RESTORE_POINT.md`](RESTORE_POINT.md).


**Merged from:**
- `chartink-tv-sync` — Chartink Atlas `VCP - JohnXWick` (https://chartink.com/dashboard/447848) → TV `2Swing`
- `5SwingGH` — 19-Filter + Mega VCP Indicator → TV `2Swing`

**Single workflow `2Swing — Unified Swing Engine` pushes merged picks to TV watchlist `2Swing` (mirror). Nothing else interferes.**

## Merged watchlist `2Swing` — 4 desks (22 Aug 2026 rev.)

User rule: every working 2Swing technique lives in the ONE TradingView
watchlist **`2Swing`**, as a labelled desk, in this exact priority:

| # | Desk | Technique | Lives on branch | Publishes minutes after |
|---|---|---|---|---|
| 1️⃣ | **`2Swing-exp2`** | 🔥 DOJI-RETEST × VCP 11/12 ("dodgy" — locked; SL = retest-candle low) | `exp2` | main 2Swing scan |
| 2️⃣ | **`2Swing-Exp`** | RS-VCP SWING — user's design (VCP 11+ · NIFTY>SMA50 · RS · fresh 20d high; **EMA-ladder SL**) | `exp` | exp2 |
| 3️⃣ | **`2Swing-AI`** | this engine's 🧪 AI overlay (stage2 · coil · dry · ≥12 · RS strong) | `main` | — (its own run) |
| 4️⃣ | **`2Swing`** | this engine's **full tape** — 5★→4★→3★ ("having most of the stocks") | `main` | — (its own run) |

The AI overlay was pulled **out of the main desk** into its own desk 3
(correction of 22 Aug 2026: "first will be dodgy, second RS, third AI,
fourth 2Swing — having most of the stocks").

Chain: `main` scan ✅ → auto-dispatches `exp2` ✅ → auto-dispatches `exp`.
Each branch recomputes only its own desk and re-publishes the whole merged
list via `publish_merged_2swing.py` (identical vendored copy on exp/exp2;
desk captions rebuilt 1:1 from each branch's committed results JSON).
The old standalone lists `2Swing-Exp` / `2Swing-Exp2` are retired to a
pointer note after each merged push (Account 1), and can be cleared manually
any time via *Clear Experimental Watchlists*.

## How it works

```
Chartink Atlas VCP (dashboard widget, 1:1 CSV export) 
  → chartink_to_tradingview.py (TVWLFORMAT 🟢 BUY Q: 219 || SL: 22 || SL ₹: 1852 || ₹1875, RISK_APPETITE 5000)
   +
5SwingGH Mega VCP (19-Filter, yfinance + tvDatafeed, EMA stack, 5K risk)
  → swing_engine.py (same TV 2Swing, same format)

Both write to TV watchlist "2Swing" — last push wins, but unified main.py ensures deduped merge.
Repo `latest_results.json` is committed as mirror of TV `2Swing`.
```

## Watchlist `2Swing` — Mirror Rule

- **Name exactly `2Swing`** (like `1Pre` repo ↔ `1Pre` WL) — no other WL touches `2Swing`.
- **Format:** `🟢 BUY Q: 219 || SL: 22 || SL ₹: 1852 || ₹1875` + `NSE:SYMBOL`
- **Accounts:** Up to 10 via `TV_SESSIONID` / `TV_SESSIONID_SIGN` (or `ACCOUNTS_JSON` for Chartink)

## Stars, stop, targets

| Stars | Rule |
|---|---|
| **5★** | score ≥ 11 **and** VCP coil, **or** squat-reversal recovery candle, **or** score ≥ 10 and tennis-ball close (top 25% of the day) |
| **4★** | score ≥ 10 but no coil / squat / tennis-ball |
| **3★** | everything else that still passed the 19-filter door |

TV watchlist is a **flat 5★ → 4★ → 3★** list (no candle-category sections). Candle type is only on the line above each symbol. Full tape stays in `latest_results.json`.

**Stop:** if close > SMA10 → SMA20 × 0.995; else SMA50 × 0.995; never tighter than 1.5%. Qty = floor(₹5,000 / SL pts / 10) × 10.

**Targets:** T1 = entry + 2×SL pts (2R), T2 = entry + 3×SL pts (3R). On the chart, add `2swing_targets.pine` (watchlists cannot draw lines).

**TV tickers:** `BAJAJ-AUTO` → `NSE:BAJAJ_AUTO`.

## Universe

5SwingGH no longer uses a hardcoded 79-name list. It pulls `india/Indian_Stocks.json` from private [`n2muelm/Stocks`](https://github.com/n2muelm/Stocks) and maps company-style Swings names onto official NSE tickers before Yahoo download.

## Workflow

- **Manual only** (`workflow_dispatch`). Trigger from Actions or APTrade.
- Secrets needed (in `2Swing` repo → Settings → Secrets):
  ```
  TV_SESSIONID, TV_SESSIONID_SIGN ... TV_SESSIONID_10
  TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID (optional)
  ACCOUNTS_JSON (optional, for Chartink Atlas widget: {"chartink": {"dashboard_id":..., "widget_name":"VCP - JohnXWick"}})
  GH_TOKEN or GH_PAT_FOR_SECRETS (n2muelm/Stocks access)
  ```

## Local Test

```bash
pip install -r requirements.txt
export TV_SESSIONID=...
python chartink_to_tradingview.py  # Chartink only
python swing_engine.py              # 5Swing only
python main.py                      # Unified → TV 2Swing
```

> This repo is the successor to the 2 archived sources. They will be archived after verification.
