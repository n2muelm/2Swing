"""Tests for pivot_ema_30m_scanner.py — offline pivot/EMA math only."""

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


class DailyPivotSetTests(unittest.TestCase):
    def test_camarilla_and_bc_math(self):
        # ref bar: H=100, L=90, C=95 -> r=10
        df = make_daily("2026-08-19", 100, 90, 95)
        ps = pb.daily_pivot_set(df, TODAY)
        self.assertAlmostEqual(ps["range"], 10.0)
        self.assertAlmostEqual(ps["H3"], 95 + 10 * (1.1 / 4), places=2)        # 97.75
        self.assertAlmostEqual(ps["H4"], 95 + 10 * (1.1 / 2), places=2)        # 100.50
        self.assertAlmostEqual(ps["H5"], 95 + 10 * (1.1 * 1.168 / 2), places=2)  # 101.42
        self.assertAlmostEqual(ps["BC"], 95.0, places=2)                       # (100+90)/2

    def test_reference_skips_todays_live_bar(self):
        df = pd.DataFrame(
            {"High": [100, 110, 120], "Low": [90, 95, 100], "Close": [95, 100, 105]},
            index=[pd.Timestamp("2026-08-18"), pd.Timestamp("2026-08-19"), pd.Timestamp(TODAY)],
        )
        ps = pb.daily_pivot_set(df, TODAY)
        self.assertEqual(ps["refDate"], "2026-08-19")  # yesterday, not today's live bar
        self.assertAlmostEqual(ps["BC"], (110 + 95) / 2, places=2)

    def test_reference_uses_latest_when_all_before_today(self):
        df = pd.DataFrame(
            {"High": [100, 110], "Low": [90, 95], "Close": [95, 100]},
            index=[pd.Timestamp("2026-08-18"), pd.Timestamp("2026-08-19")],
        )
        ps = pb.daily_pivot_set(df, TODAY)
        self.assertEqual(ps["refDate"], "2026-08-19")

    def test_zero_range_returns_none(self):
        df = make_daily("2026-08-19", 100, 100, 100)
        self.assertIsNone(pb.daily_pivot_set(df, TODAY))

    def test_gpz_bearish_mapping(self):
        """User spec: 'breached GPZ on daily = DH3 < DBC' → H3 < BC."""
        # C in the lower part of the range puts H3 below BC
        df = make_daily("2026-08-19", 100, 90, 91)  # r=10, H3=93.75, BC=95
        ps = pb.daily_pivot_set(df, TODAY)
        self.assertTrue(ps["gpzBearish"])           # H3 < BC  ✓
        # strong close: H3 above BC → no bearish breach
        df2 = make_daily("2026-08-19", 100, 90, 99)  # H3=101.75, BC=95
        ps2 = pb.daily_pivot_set(df2, TODAY)
        self.assertFalse(ps2["gpzBearish"])


class EmaTests(unittest.TestCase):
    def test_ema10_matches_pandas(self):
        closes = pd.Series(np.linspace(100, 110, 30))
        self.assertAlmostEqual(pb.ema10(closes), float(closes.ewm(span=10, adjust=False).mean().iloc[-1]), places=4)

    def test_ema10_short_series_nan(self):
        self.assertTrue(np.isnan(pb.ema10(pd.Series([1, 2, 3]))))


class SignalTests(unittest.TestCase):
    def _make_30m(self, closes):
        return pd.DataFrame({"Open": closes, "High": closes, "Low": closes, "Close": closes})

    def test_full_confluence_fires(self):
        # daily ref: H=100 L=90 C=91 → H3=93.75, H4=96.5, H5=97.42, BC=95 (H3<BC ✓)
        daily = make_daily("2026-08-19", 100, 90, 91)
        # 30m closes ramping so EMA10 ≈ 94.5 and last close 97.0
        closes = pd.Series(np.linspace(90, 97, 40))
        df30 = self._make_30m(closes)
        ev = pb.evaluate_symbol("TEST", df30, daily, TODAY)
        m = ev["metrics"]
        self.assertTrue(93.75 < m["ema10"] < 96.5, f"ema10 {m['ema10']} not in H3..H4")
        self.assertTrue(96.5 < m["price"] < 97.42, f"price {m['price']} not in H4..H5")
        self.assertEqual(len(ev["signals"]), 1)
        self.assertEqual(ev["signals"][0]["type"], "PIVOT_BOSS_30M")
        self.assertEqual(ev["signals"][0]["stars"], "⭐⭐⭐")

    def test_no_signal_when_gpz_not_breached(self):
        daily = make_daily("2026-08-19", 100, 90, 99)  # H3=101.75 > BC=95 → no breach
        closes = pd.Series(np.linspace(90, 97, 40))
        ev = pb.evaluate_symbol("TEST", self._make_30m(closes), daily, TODAY)
        self.assertEqual(len(ev["signals"]), 0)

    def test_no_signal_when_ema10_outside_h3_h4(self):
        daily = make_daily("2026-08-19", 100, 90, 91)
        closes = pd.Series(np.linspace(90, 99, 40))  # ema10 too high (> H4)
        ev = pb.evaluate_symbol("TEST", self._make_30m(closes), daily, TODAY)
        self.assertEqual(len(ev["signals"]), 0)

    def test_no_signal_when_close_outside_h4_h5(self):
        daily = make_daily("2026-08-19", 100, 90, 91)
        closes = pd.Series(np.linspace(90, 95.5, 40))  # close below H4
        ev = pb.evaluate_symbol("TEST", self._make_30m(closes), daily, TODAY)
        self.assertEqual(len(ev["signals"]), 0)

    def test_short_30m_history_returns_empty(self):
        daily = make_daily("2026-08-19", 100, 90, 91)
        ev = pb.evaluate_symbol("TEST", self._make_30m(pd.Series([1, 2, 3])), daily, TODAY)
        self.assertEqual(len(ev["signals"]), 0)


class RowTests(unittest.TestCase):
    def test_build_rows_shape(self):
        ev = {
            "symbol": "TEST",
            "metrics": {"price": 97.0, "ema10": 94.5},
            "signals": [{"type": "PIVOT_BOSS_30M", "stars": "⭐⭐⭐",
                         "ema10": 94.5, "h3": 93.75, "h4": 96.5, "h5": 97.42, "bc": 95.0}],
        }
        rows = pb.build_rows([ev])
        self.assertEqual(len(rows), 1)
        sig, sym, caption = rows[0]
        self.assertEqual(sig, "PIVOT_BOSS_30M")
        self.assertEqual(sym, "TEST")
        self.assertIn("⭐⭐⭐", caption)
        self.assertIn("TEST", caption)
        self.assertIn("EMA10 94.5", caption)


if __name__ == "__main__":
    unittest.main()
