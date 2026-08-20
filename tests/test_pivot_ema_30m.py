"""Tests for pivot_ema_30m_scanner.py — offline pivot/EMA math only.

Spec v2 (21 Aug 2026):
  1. EMA ladder 30m      : EMA10 > EMA20 > EMA50
  2. Open in H4-H5       : open source = NSE pre-open IEP (today's) → real
                           session open → none (then WATCH-READY tier)
  3. Close > EMA10
  4. GPZ modes           : plus (L3>BC) default · minus (H3<BC) · either · off
"""

import os
import sys
import unittest

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pivot_ema_30m_scanner as pb

TODAY = "2026-08-20"


def make_daily(idx, h, l, c):
    return pd.DataFrame(
        {"High": [h], "Low": [l], "Close": [c]},
        index=[pd.Timestamp(idx)],
    )


def make_30m(closes, start, opens=None):
    """30m frame with the given closes; optional per-bar opens (default=closes)."""
    n = len(closes)
    idx = pd.date_range(start=start, periods=n, freq="30min")
    opens = opens if opens is not None else list(closes)
    return pd.DataFrame(
        {"Open": list(opens)[:n], "High": list(closes), "Low": list(closes), "Close": list(closes)},
        index=idx,
    )


class DailyPivotSetTests(unittest.TestCase):
    def test_camarilla_and_bc_math(self):
        # ref bar: H=100, L=90, C=95 -> r=10
        # EXACT pivotboss.com formulas
        df = make_daily("2026-08-19", 100, 90, 95)
        ps = pb.daily_pivot_set(df, TODAY)
        self.assertAlmostEqual(ps["range"], 10.0)
        self.assertAlmostEqual(ps["H3"], 95 + 10 * (1.1 / 4), places=2)      # 97.75
        self.assertAlmostEqual(ps["H4"], 95 + 10 * (1.1 / 2), places=2)      # 100.50
        self.assertAlmostEqual(ps["H5"], (100 / 90) * 95, places=2)          # 105.56 (H/L * C)
        self.assertAlmostEqual(ps["L3"], 95 - 10 * (1.1 / 4), places=2)      # 92.25
        self.assertAlmostEqual(ps["L4"], 95 - 10 * (1.1 / 2), places=2)      # 89.50
        self.assertAlmostEqual(ps["L5"], 95 - ((100 / 90) * 95 - 95), places=2)  # C-(H5-C) = 84.44
        self.assertAlmostEqual(ps["BC"], 95.0, places=2)

    def test_reference_skips_todays_live_bar(self):
        df = pd.DataFrame(
            {"High": [100, 110, 120], "Low": [90, 95, 100], "Close": [95, 100, 105]},
            index=[pd.Timestamp("2026-08-18"), pd.Timestamp("2026-08-19"), pd.Timestamp(TODAY)],
        )
        ps = pb.daily_pivot_set(df, TODAY)
        self.assertEqual(ps["refDate"], "2026-08-19")
        self.assertAlmostEqual(ps["BC"], (110 + 95) / 2, places=2)

    def test_zero_range_returns_none(self):
        self.assertIsNone(pb.daily_pivot_set(make_daily("2026-08-19", 100, 100, 100), TODAY))

    def test_gpz_plus_when_close_in_top_quartile(self):
        # k = (C-L)/r = 0.9 → L3 > BC (GPZ+), H3 > BC (no GPZ-)
        ps = pb.daily_pivot_set(make_daily("2026-08-19", 100, 90, 99), TODAY)
        self.assertTrue(ps["gpzBullish"])
        self.assertFalse(ps["gpzBearish"])

    def test_gpz_minus_when_close_in_bottom_quartile(self):
        # k = 0.1 → H3 < BC (GPZ-), L3 < BC (no GPZ+)
        ps = pb.daily_pivot_set(make_daily("2026-08-19", 100, 90, 91), TODAY)
        self.assertTrue(ps["gpzBearish"])
        self.assertFalse(ps["gpzBullish"])

    def test_no_gpz_when_close_mid_range(self):
        ps = pb.daily_pivot_set(make_daily("2026-08-19", 100, 90, 95), TODAY)
        self.assertFalse(ps["gpzBullish"])
        self.assertFalse(ps["gpzBearish"])


class EmaTests(unittest.TestCase):
    def test_ema_matches_pandas(self):
        closes = pd.Series(np.linspace(100, 110, 30))
        self.assertAlmostEqual(
            pb.ema(closes, 10),
            float(closes.ewm(span=10, adjust=False).mean().iloc[-1]),
            places=4,
        )

    def test_ema_short_series_nan(self):
        self.assertTrue(np.isnan(pb.ema(pd.Series([1, 2, 3]), 10)))


class SignalTests(unittest.TestCase):
    # daily ref: H=100 L=90 C=99 → r=10 · H4=104.5 H5=105.424 · GPZ+ (k=0.9)
    DAILY_BULL = make_daily("2026-08-19", 100, 90, 99)
    # daily ref: H=100 L=90 C=91 → r=10 · H4=96.5 H5=97.424 · GPZ- (k=0.1)
    DAILY_BEAR = make_daily("2026-08-19", 100, 90, 91)

    def test_full_confluence_fires_actual_open(self):
        closes = np.linspace(100.0, 101.0, 70)
        opens = list(closes)
        opens[0] = 105.0  # today's session open between H4 104.5 and H5 105.424
        df30 = make_30m(closes, "2026-08-20 09:15", opens)
        ev = pb.evaluate_symbol("TEST", df30, self.DAILY_BULL, TODAY)
        m = ev["metrics"]
        self.assertTrue(m["ladder"], f"EMA {m['ema10']}>{m['ema20']}>{m['ema50']}")
        self.assertTrue(104.5 < m["open"] < 105.424)
        self.assertTrue(m["price"] > m["ema10"])
        self.assertEqual(len(ev["signals"]), 1)
        sg = ev["signals"][0]
        self.assertEqual(sg["type"], "PIVOT_BOSS_30M")
        self.assertEqual(sg["stars"], "⭐⭐⭐")
        self.assertEqual(sg["gpz"], "PLUS")

    def test_preopen_no_open_source_gives_watch_ready(self):
        # No session bars and no IEP -> can't pass the open filter, but the
        # run still surfaces the name as WATCH-READY (conditions 1+3+4).
        closes = np.linspace(100.0, 105.0, 70)  # all bars yesterday
        df30 = make_30m(closes, "2026-08-18 12:00")
        ev = pb.evaluate_symbol("TEST", df30, self.DAILY_BULL, TODAY)
        self.assertEqual(len(ev["signals"]), 1)
        sg = ev["signals"][0]
        self.assertEqual(sg["type"], "WATCH_READY")
        self.assertEqual(sg["stars"], "⭐⭐")
        self.assertIsNone(ev["metrics"]["open"])
        self.assertEqual(ev["metrics"]["openTag"], "NONE")
        self.assertIsNotNone(ev["metrics"]["gapToH4Pct"])

    def test_iep_open_source_fires_pre(self):
        closes = np.linspace(100.0, 101.0, 70)
        df30 = make_30m(closes, "2026-08-18 12:00")  # no session bars yet
        preopen = {"TEST": {"iep": 105.0, "when": "21-Aug-2026 09:07:07"}}
        ev = pb.evaluate_symbol("TEST", df30, self.DAILY_BULL, TODAY, preopen=preopen)
        self.assertEqual(len(ev["signals"]), 1)
        sg = ev["signals"][0]
        self.assertEqual(sg["type"], "PIVOT_BOSS_30M")
        self.assertEqual(sg["openTag"], "PRE")
        self.assertEqual(sg["open"], 105.0)  # between H4 104.5 and H5 105.424

    def test_iep_outside_band_no_signal(self):
        closes = np.linspace(100.0, 101.0, 70)
        df30 = make_30m(closes, "2026-08-18 12:00")
        preopen = {"TEST": {"iep": 111.0, "when": "21-Aug-2026 09:07:07"}}  # above H5 (110.0)
        ev = pb.evaluate_symbol("TEST", df30, self.DAILY_BULL, TODAY, preopen=preopen)
        self.assertEqual(len(ev["signals"]), 0)  # open source exists but fails the band

    def test_ladder_failure_yields_no_watch(self):
        closes = np.full(70, 100.0)  # flat -> no ladder
        df30 = make_30m(closes, "2026-08-18 12:00")
        ev = pb.evaluate_symbol("TEST", df30, self.DAILY_BULL, TODAY)
        self.assertEqual(len(ev["signals"]), 0)
        self.assertFalse(ev["metrics"]["ladder"])

    def test_gpz_minus_mode(self):
        # bearish levels daily; default 'plus' must NOT fire, 'minus' must
        closes = np.linspace(96.0, 97.5, 70)
        opens = list(closes)
        opens[0] = 97.0  # between H4 96.5 and H5 97.424
        df30 = make_30m(closes, "2026-08-20 09:15", opens)
        ev_plus = pb.evaluate_symbol("TEST", df30, self.DAILY_BEAR, TODAY, gpz_mode="plus")
        self.assertEqual(len(ev_plus["signals"]), 0)
        ev_minus = pb.evaluate_symbol("TEST", df30, self.DAILY_BEAR, TODAY, gpz_mode="minus")
        self.assertEqual(len(ev_minus["signals"]), 1)
        self.assertEqual(ev_minus["signals"][0]["gpz"], "MINUS")

    def test_gpz_either_and_off(self):
        closes = np.linspace(96.0, 97.5, 70)
        opens = list(closes)
        opens[0] = 97.0
        df30 = make_30m(closes, "2026-08-20 09:15", opens)
        self.assertEqual(len(pb.evaluate_symbol("TEST", df30, self.DAILY_BEAR, TODAY, gpz_mode="either")["signals"]), 1)
        # off: even a mid-range (no-GPZ) day fires
        mid = make_daily("2026-08-19", 100, 90, 95)  # H4=100.5 H5=101.42
        opens2 = list(closes)
        opens2[0] = 101.0
        df30b = make_30m(closes, "2026-08-20 09:15", opens2)
        self.assertEqual(len(pb.evaluate_symbol("TEST", df30b, mid, TODAY, gpz_mode="off")["signals"]), 1)
        self.assertEqual(len(pb.evaluate_symbol("TEST", df30b, mid, TODAY, gpz_mode="plus")["signals"]), 0)

    def test_flat_series_fails_ladder(self):
        closes = np.full(70, 100.0)  # no ladder
        opens = list(closes)
        opens[0] = 105.0
        df30 = make_30m(closes, "2026-08-20 09:15", opens)
        ev = pb.evaluate_symbol("TEST", df30, self.DAILY_BULL, TODAY)
        self.assertFalse(ev["metrics"]["ladder"])
        self.assertEqual(len(ev["signals"]), 0)

    def test_close_below_ema10_fails(self):
        closes = list(np.linspace(100.0, 101.0, 69)) + [100.6]  # last close below EMA10
        opens = list(closes)
        opens[0] = 105.0
        df30 = make_30m(closes, "2026-08-20 09:15", opens)
        ev = pb.evaluate_symbol("TEST", df30, self.DAILY_BULL, TODAY)
        self.assertTrue(ev["metrics"]["ladder"])
        self.assertLessEqual(ev["metrics"]["price"], ev["metrics"]["ema10"])
        self.assertEqual(len(ev["signals"]), 0)

    def test_open_outside_h4_h5_fails(self):
        closes = np.linspace(100.0, 101.0, 70)
        opens = list(closes)
        opens[0] = 104.0  # below H4 104.5
        df30 = make_30m(closes, "2026-08-20 09:15", opens)
        ev = pb.evaluate_symbol("TEST", df30, self.DAILY_BULL, TODAY)
        self.assertEqual(len(ev["signals"]), 0)

    def test_short_30m_history_returns_empty(self):
        df30 = make_30m(pd.Series([1.0, 2.0, 3.0]), "2026-08-20 09:15")
        ev = pb.evaluate_symbol("TEST", df30, self.DAILY_BULL, TODAY)
        self.assertEqual(len(ev["signals"]), 0)


class RowTests(unittest.TestCase):
    def test_build_rows_1pre_narration_5k(self):
        # mirrors the 1Pre watchlist format:
        # "⭐⭐⭐ BUY Q 550 · SL 9 · SL ₹313 · ₹321 · GPZPLUS PRE"
        ev = {
            "symbol": "ARTEMISMED",
            "metrics": {"price": 321.30, "open": 325.0, "openTag": "PRE",
                        "ema10": 318.9, "ema20": 315.1, "ema50": 310.0,
                        "ladder": True, "gpzMode": "plus"},
            "signals": [{"type": "PIVOT_BOSS_30M", "stars": "⭐⭐⭐",
                         "open": 325.0, "openTag": "PRE", "ema10": 318.9,
                         "h3": 313.0, "h4": 316.0, "h5": 318.0, "bc": 305.0,
                         "gpz": "PLUS", "refDate": "2026-08-19",
                         "refLow": 313.0}],
        }
        rows = pb.build_rows([ev], risk=5000)
        self.assertEqual(len(rows), 1)
        sig, sym, caption = rows[0]
        self.assertEqual(sig, "PIVOT_BOSS_30M")
        self.assertEqual(sym, "ARTEMISMED")
        # SL = prev-day low: 321.30 - 313 = 8.3 -> ceil 9
        # Q = (5000/9)//10*10 = 550
        self.assertIn("⭐⭐⭐ BUY Q 550", caption)
        self.assertIn("SL 9", caption)
        self.assertIn("SL ₹313", caption)
        self.assertIn("₹321", caption)
        self.assertIn("GPZPLUS PRE", caption)

    def test_build_rows_1k_risk_smaller_qty(self):
        ev = {
            "symbol": "TEST",
            "metrics": {"price": 321.30, "open": 325.0, "openTag": "PRE",
                        "ema10": 318.9, "ema20": 315.1, "ema50": 310.0,
                        "ladder": True, "gpzMode": "plus"},
            "signals": [{"type": "PIVOT_BOSS_30M", "stars": "⭐⭐⭐",
                         "open": 325.0, "openTag": "PRE", "ema10": 318.9,
                         "h3": 313.0, "h4": 316.0, "h5": 318.0, "bc": 305.0,
                         "gpz": "PLUS", "refDate": "2026-08-19",
                         "refLow": 313.0}],
        }
        caption = pb.build_rows([ev], risk=1000)[0][2]
        self.assertIn("BUY Q 110", caption)  # (1000/9)//10*10 = 110

    def test_sl_qty_helper(self):
        sl, pts, qty = pb._sl_and_qty(price=1835.0, ref_low=1826.0, risk=5000)
        self.assertEqual(sl, 1826.0)
        self.assertEqual(pts, 9)
        self.assertEqual(qty, 550)  # 5000/9 -> 555 -> floor to 550

    def test_caption_open_tag(self):
        ev = {
            "symbol": "X",
            "metrics": {"price": 101.0, "open": 105.0,
                        "ema10": 100.9, "ema20": 100.8, "ema50": 100.5,
                        "ladder": True, "gpzMode": "plus"},
            "signals": [{"type": "PIVOT_BOSS_30M", "stars": "⭐⭐⭐",
                         "open": 105.0, "openTag": "OPEN", "ema10": 100.9,
                         "h3": 101.75, "h4": 104.5, "h5": 105.42, "bc": 95.0,
                         "gpz": "PLUS", "refDate": "2026-08-19", "refLow": 99.0}],
        }
        caption = pb.build_rows([ev], risk=5000)[0][2]
        self.assertIn("GPZPLUS OPEN", caption)


    def test_watch_row_shape(self):
        ev = {
            "symbol": "WATCHCO",
            "metrics": {"price": 104.0, "open": None, "openTag": "NONE",
                        "ema10": 103.5, "ema20": 103.0, "ema50": 102.0,
                        "ladder": True, "gpzMode": "plus", "gapToH4Pct": 0.48},
            "signals": [{"type": "WATCH_READY", "stars": "⭐⭐",
                         "ema10": 103.5, "h3": 101.75, "h4": 104.5, "h5": 105.42,
                         "bc": 95.0, "gpz": "PLUS", "gapToH4Pct": 0.48,
                         "refDate": "2026-08-19", "refLow": 100.0}],
        }
        rows = pb.build_rows([ev], risk=5000)
        self.assertEqual(len(rows), 1)
        sig, sym, caption = rows[0]
        self.assertEqual(sig, "WATCH_READY")
        self.assertEqual(sym, "WATCHCO")
        self.assertIn("WATCH WATCHCO", caption)
        self.assertIn("SL ₹100", caption)      # refLow
        self.assertIn("gapH4 0.48%", caption)


if __name__ == "__main__":
    unittest.main()
