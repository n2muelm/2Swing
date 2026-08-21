"""Tests for pivot_ema_30m_scanner.py — offline pivot/EMA math only.

Spec v3 (21 Aug 2026) — PRE-MARKET ONLY, LONG + SHORT:
  LONG : EMA10>EMA20>EMA50 · H4 < IEP < H5 · prevClose > EMA10 · GPZ+ (L3>BC)
  SHORT: EMA10<EMA20<EMA50 · L5 < IEP < L4 · prevClose < EMA10 · GPZ- (H3<BC)
  Universe: NSE F&O pre-open → wider Stocks list → GPZ skipped (cascade).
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
    n = len(closes)
    idx = pd.date_range(start=start, periods=n, freq="30min")
    opens = opens if opens is not None else list(closes)
    return pd.DataFrame(
        {"Open": list(opens)[:n], "High": list(closes), "Low": list(closes), "Close": list(closes)},
        index=idx,
    )


class DailyPivotSetTests(unittest.TestCase):
    def test_camarilla_and_bc_math(self):
        # EXACT pivotboss.com formulas; ref H=100 L=90 C=95 -> r=10
        df = make_daily("2026-08-19", 100, 90, 95)
        ps = pb.daily_pivot_set(df, TODAY)
        self.assertAlmostEqual(ps["H3"], 95 + 10 * (1.1 / 4), places=2)
        self.assertAlmostEqual(ps["H4"], 95 + 10 * (1.1 / 2), places=2)
        self.assertAlmostEqual(ps["H5"], (100 / 90) * 95, places=2)
        self.assertAlmostEqual(ps["L3"], 95 - 10 * (1.1 / 4), places=2)
        self.assertAlmostEqual(ps["L4"], 95 - 10 * (1.1 / 2), places=2)
        self.assertAlmostEqual(ps["L5"], 95 - ((100 / 90) * 95 - 95), places=2)
        self.assertAlmostEqual(ps["BC"], 95.0, places=2)

    def test_reference_skips_todays_live_bar(self):
        df = pd.DataFrame(
            {"High": [100, 110, 120], "Low": [90, 95, 100], "Close": [95, 100, 105]},
            index=[pd.Timestamp("2026-08-18"), pd.Timestamp("2026-08-19"), pd.Timestamp(TODAY)],
        )
        ps = pb.daily_pivot_set(df, TODAY)
        self.assertEqual(ps["refDate"], "2026-08-19")
        self.assertEqual(ps["refLow"], 95.0)
        self.assertEqual(ps["refHigh"], 110.0)

    def test_zero_range_returns_none(self):
        self.assertIsNone(pb.daily_pivot_set(make_daily("2026-08-19", 100, 100, 100), TODAY))

    def test_gpz_plus_minus_by_close_position(self):
        self.assertTrue(pb.daily_pivot_set(make_daily("2026-08-19", 100, 90, 99), TODAY)["gpzBullish"])
        self.assertTrue(pb.daily_pivot_set(make_daily("2026-08-19", 100, 90, 91), TODAY)["gpzBearish"])
        mid = pb.daily_pivot_set(make_daily("2026-08-19", 100, 90, 95), TODAY)
        self.assertFalse(mid["gpzBullish"])
        self.assertFalse(mid["gpzBearish"])


class EmaTests(unittest.TestCase):
    def test_ema_matches_pandas(self):
        closes = pd.Series(np.linspace(100, 110, 30))
        self.assertAlmostEqual(
            pb.ema(closes, 10),
            float(closes.ewm(span=10, adjust=False).mean().iloc[-1]),
            places=4,
        )


class SignalTests(unittest.TestCase):
    # Bullish day: H=100 L=90 C=99 → H4=104.5, H5=110.0, L4=94.5, L5=89.0, GPZ+
    DAILY_BULL = make_daily("2026-08-19", 100, 90, 99)
    # Bearish day: H=100 L=90 C=91 → H4=96.5, H5=101.11, L4=85.5, L5=80.89, GPZ-
    DAILY_BEAR = make_daily("2026-08-19", 100, 90, 91)

    def test_long_fires(self):
        # pre-market bars end yesterday; rising closes → ladder up; prevC>EMA10
        closes = np.linspace(100.0, 103.0, 70)
        df30 = make_30m(closes, "2026-08-18 12:00")  # all bars before today
        ev = pb.evaluate_symbol("TEST", df30, self.DAILY_BULL, TODAY,
                                iep=106.0, prev_close_nse=103.0)
        m = ev["metrics"]
        self.assertTrue(m["ladderUp"])
        self.assertTrue(m["prevClose"] > m["ema10"])
        self.assertEqual(len(ev["signals"]), 1)
        sg = ev["signals"][0]
        self.assertEqual(sg["type"], "LONG")
        self.assertEqual(sg["stars"], "⭐⭐⭐")
        self.assertEqual(sg["sl"], 90.0)          # prev day LOW
        self.assertEqual(sg["iep"], 106.0)
        self.assertEqual(sg["gpz"], "PLUS")

    def test_short_fires(self):
        closes = np.linspace(100.0, 87.0, 70)  # falling → ladder down
        df30 = make_30m(closes, "2026-08-18 12:00")
        ev = pb.evaluate_symbol("TEST", df30, self.DAILY_BEAR, TODAY,
                                iep=83.0, prev_close_nse=86.5)
        m = ev["metrics"]
        self.assertTrue(m["ladderDn"])
        self.assertTrue(m["prevClose"] < m["ema10"])
        self.assertEqual(len(ev["signals"]), 1)
        sg = ev["signals"][0]
        self.assertEqual(sg["type"], "SHORT")
        self.assertEqual(sg["sl"], 100.0)         # prev day HIGH
        self.assertEqual(sg["iep"], 83.0)
        self.assertEqual(sg["gpz"], "MINUS")

    def test_live_todays_bars_ignored_premarket(self):
        # same as test_long but with extra bars TODAY (9:00-9:30) — must not
        # change the ladder/close computation at all
        closes = list(np.linspace(100.0, 103.0, 70)) + [107.0, 108.0, 109.0]
        df30 = make_30m(closes, "2026-08-18 13:00")  # extras land 08-20 00:00-01:00
        ev = pb.evaluate_symbol("TEST", df30, self.DAILY_BULL, TODAY,
                                iep=106.0, prev_close_nse=103.0)
        self.assertEqual(len(ev["signals"]), 1)  # identical to pre-market result

    def test_no_iep_skips(self):
        closes = np.linspace(100.0, 103.0, 70)
        df30 = make_30m(closes, "2026-08-18 12:00")
        ev = pb.evaluate_symbol("TEST", df30, self.DAILY_BULL, TODAY, iep=None)
        self.assertEqual(len(ev["signals"]), 0)
        self.assertNotIn("iep", ev["metrics"])

    def test_gpz_off_allows_neutral_day(self):
        mid = make_daily("2026-08-19", 100, 90, 95)  # no GPZ either way
        closes = np.linspace(90.0, 99.0, 70)  # EMA10 lands in (H3 97.75, H4 100.5)
        df30 = make_30m(closes, "2026-08-18 12:00")
        # H4=100.5 H5=105.56; iep 102 works; GPZ on → blocked, off → fires
        self.assertEqual(len(pb.evaluate_symbol("T", df30, mid, TODAY, iep=102.0, prev_close_nse=103.0, gpz_on=True)["signals"]), 0)
        ev = pb.evaluate_symbol("T", df30, mid, TODAY, iep=102.0, prev_close_nse=103.0, gpz_on=False)
        self.assertEqual(len(ev["signals"]), 1)
        self.assertEqual(ev["signals"][0]["gpz"], "OFF")

    def test_iep_outside_band_no_signal(self):
        closes = np.linspace(100.0, 103.0, 70)
        df30 = make_30m(closes, "2026-08-18 12:00")
        ev = pb.evaluate_symbol("T", df30, self.DAILY_BULL, TODAY, iep=111.0, prev_close_nse=103.0)
        self.assertEqual(len(ev["signals"]), 0)  # above H5

    def test_prev_close_vs_ema_gate(self):
        closes = np.linspace(100.0, 103.0, 70)
        df30 = make_30m(closes, "2026-08-18 12:00")
        # prevClose BELOW EMA10 → no long even though ladder up
        ev = pb.evaluate_symbol("T", df30, self.DAILY_BULL, TODAY, iep=106.0, prev_close_nse=100.0)
        self.assertEqual(len(ev["signals"]), 0)


    def test_ema10_below_h3_rejects(self):
        # EMA10 must sit between H3 and H4 — here it drifts below H3 (101.75)
        closes = np.linspace(100.0, 101.0, 70)  # EMA10 ≈ 100.9 < H3
        df30 = make_30m(closes, "2026-08-18 12:00")
        ev = pb.evaluate_symbol("TEST", df30, self.DAILY_BULL, TODAY,
                                iep=106.0, prev_close_nse=101.5)
        self.assertEqual(len(ev["signals"]), 0)

    def test_iep_above_h5_rejects(self):
        closes = np.linspace(100.0, 103.0, 70)
        df30 = make_30m(closes, "2026-08-18 12:00")
        ev = pb.evaluate_symbol("T", df30, self.DAILY_BULL, TODAY,
                                iep=111.0, prev_close_nse=103.0)  # > H5 110
        self.assertEqual(len(ev["signals"]), 0)


class RowTests(unittest.TestCase):
    def test_long_row_narration_5k(self):
        ev = {"symbol": "ARTEMISMED",
              "signals": [{"type": "LONG", "stars": "⭐⭐⭐", "iep": 321.3,
                           "sl": 313.0, "gpz": "PLUS"}]}
        caption = pb.build_rows([ev], risk=5000)[0][2]
        self.assertIn("⭐⭐⭐ BUY Q 550", caption)   # (5000/9)//10*10
        self.assertIn("SL 9", caption)
        self.assertIn("SL ₹313", caption)
        self.assertIn("₹321", caption)
        self.assertIn("GPZPLUS", caption)

    def test_short_row_uses_prev_high_sl(self):
        ev = {"symbol": "MCX",
              "signals": [{"type": "SHORT", "stars": "⭐⭐⭐", "iep": 3126.0,
                           "sl": 3180.0, "gpz": "MINUS"}]}
        caption = pb.build_rows([ev], risk=5000)[0][2]
        self.assertIn("SELL Q 90", caption)        # 5000/54=92 -> floor 90
        self.assertIn("SL 54", caption)
        self.assertIn("SL ₹3180", caption)
        self.assertIn("₹3126", caption)
        self.assertIn("GPZMINUS", caption)

    def test_1k_risk_smaller_qty(self):
        ev = {"symbol": "X",
              "signals": [{"type": "LONG", "stars": "⭐⭐⭐", "iep": 321.3,
                           "sl": 313.0, "gpz": "PLUS"}]}
        caption = pb.build_rows([ev], risk=1000)[0][2]
        self.assertIn("BUY Q 110", caption)        # (1000/9)//10*10


class UniverseTests(unittest.TestCase):
    def test_norm_helper(self):
        self.assertEqual(pb._norm("M&M"), "MM")
        self.assertEqual(pb._norm("BAJAJ-AUTO"), "BAJAJAUTO")


if __name__ == "__main__":
    unittest.main()


class SectionHeaderTests(unittest.TestCase):
    def test_no_duplicate_section_headers_when_sides_interleave(self):
        results = [
            {"symbol": "HINDZINC", "signals": [{"type": "LONG", "stars": "⭐⭐⭐", "iep": 582.0, "sl": 566.75, "gpz": "PLUS"}]},
            {"symbol": "ADANIPORTS", "signals": [{"type": "LONG", "stars": "⭐⭐⭐", "iep": 1697.2, "sl": 1667.0, "gpz": "PLUS"}]},
            {"symbol": "CUMMINSIND", "signals": [{"type": "SHORT", "stars": "⭐⭐⭐", "iep": 5116.0, "sl": 5347.0, "gpz": "MINUS"}]},
        ]
        rows = pb.build_rows(results, risk=5000)
        # alphabetical symbol sort would interleave LONG/SHORT/LONG — the
        # fixed sort must keep both LONG rows together so '###LONG' appears once
        types = [r[0] for r in rows]
        self.assertEqual(types, ["LONG", "LONG", "SHORT"])
        # simulate the section header emission like push_watchlist does
        headers = []
        cur = None
        for sig, _, _ in rows:
            if sig != cur:
                headers.append(sig)
                cur = sig
        self.assertEqual(headers, ["LONG", "SHORT"])  # each header exactly once
