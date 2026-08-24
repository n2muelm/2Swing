# 🎓 day1/ — Day-1 Course Bridge (from n2muelm/NishantKumar)

This folder ports the **Day-1 Trading Basics course** (Nishant Kumar) onto 2Swing
so you can read each pick in plain trading language instead of raw numbers.

> The full course notes, modules, quizzes, and the integration plan live in the
> **n2muelm/NishantKumar** repo. This folder is just the runnable bridge for 2Swing.

## What's here

- **`explain_pick.py`** — reads `latest_results.json` and prints every pick as a
  **Day-1 English readout** (direction, retest-vs-extended, volume, candle,
  risk math, sacrosanct stop, warnings). Uses only the Python standard library
  (no new dependencies).

## Usage

```bash
# from the 2Swing repo root
python3 day1/explain_pick.py                      # explain all picks
python3 day1/explain_pick.py --symbol TITAN       # one pick
python3 day1/explain_pick.py --json               # machine-readable
python3 day1/explain_pick.py --top 5              # first 5
python3 day1/explain_pick.py --file path/to/latest_results.json
```

It auto-locates `latest_results.json` (current dir, `./2Swing/`, or `../2Swing/`).

## Day-1 concepts it encodes

- **Direction (the two lines)** — from the ⭐ EMA-stack rating
- **Risk math** — `(entry − SL) × qty` vs your ₹5,000 budget
- **Reward:Risk** — RR at T1/T2 (course: aim ≥ 1.5:1)
- **Never chase** — flags `RETEST ✓` vs `EXTENDED ⚠️`
- **Volume = conviction** — from the VCP X/11 composite score
- **Candle reading** — maps `candlePattern` to a Day-1 signal meaning
- **Sacrosanct stop** — SL as the structure floor; a daily close below it = exit
- **Warnings** — left-side monster, AI-overlay divergence, bearish candle

> Reminder (Day 1): the machine finds candidates; **you** verify the two lines
> on the chart. This tool is a bridge, not a black box.
