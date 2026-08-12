# Changelog

All notable changes to **2Swing** are recorded here.

## 2026-08-12 — Remove scheduled run

- Dropped the weekday cron (`0 13 * * 1-5`, 18:30 IST) from `2swing.yml`.
- Workflow is **manual only** (`workflow_dispatch`). Trigger from Actions or APTrade.
