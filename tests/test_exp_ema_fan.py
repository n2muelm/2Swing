"""2Swing-Exp (exp branch) — EMA angle fan tests. Branch-only."""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import numpy as np
import pandas as pd

import swing_engine as m


def make_close(n=260, drift=0.005):
    """Deterministic rising series (steep enough for a positive fan)."""
    return pd.Series([100.0 * (1.0 + drift) ** i for i in range(n)])


class EmaFanTests(unittest.TestCase):
    def test_fan_shape(self):
        fan = m.ema_fan(make_close())
        for k in ("a10", "a20", "a50", "a200"):
            self.assertIn(k, fan)
            self.assertIsInstance(fan[k], float)

    def test_steep_rally_is_preferred(self):
        # steep rally → strong angles on all four EMAs
        fan = m.ema_fan(make_close(drift=0.012))
        self.assertTrue(fan["a10"] >= m.FAN_A10_MIN, fan)
        self.assertTrue(m.is_preferred_fan(fan), fan)

    def test_flat_series_not_preferred(self):
        flat = pd.Series([100.0] * 260)
        fan = m.ema_fan(flat)
        self.assertFalse(m.is_preferred_fan(fan))

    def test_declining_series_not_preferred(self):
        declining = make_close(drift=-0.005)
        fan = m.ema_fan(declining)
        self.assertFalse(m.is_preferred_fan(fan))

    def test_fan_label_format(self):
        fan = m.ema_fan(make_close(drift=0.012))
        label = m.fan_label(fan)
        # "66°/51°/29°/16°" style (the FAN/D·W prefix lives in the header)
        self.assertEqual(label.count("/"), 3)
        self.assertTrue(label.endswith("°"))

    def test_weekly_fan_computed(self):
        idx = pd.date_range("2021-01-01", periods=1500, freq="D")
        daily = pd.Series([100.0 * (1.0 + 0.012) ** i for i in range(1500)], index=idx)
        weekly = daily.resample("W-FRI").last().dropna()
        self.assertGreater(len(weekly), 200)
        fan_w = m.ema_fan(weekly)
        self.assertTrue(all(k in fan_w for k in ("a10", "a20", "a50", "a200")))
        # steep weekly rally → positive weekly fan
        self.assertTrue(fan_w["a10"] > 0)
        self.assertTrue(fan_w["a50"] > 0)

    def test_extended_gate_5pct_above_ema10(self):
        # ≤ +5% above EMA10 passes; > +5% is dropped (no chased names)
        self.assertTrue(m.is_not_extended({"ema10_ext_pct": 5.0}))
        self.assertTrue(m.is_not_extended({"ema10_ext_pct": 2.1}))
        self.assertTrue(m.is_not_extended({"ema10_ext_pct": -3.0}))
        self.assertFalse(m.is_not_extended({"ema10_ext_pct": 5.1}))
        self.assertFalse(m.is_not_extended({"ema10_ext_pct": 12.0}))
        # missing field → treated as extended (safe default)
        self.assertFalse(m.is_not_extended({}))

    def test_angle_formula_matches_pine(self):
        # canonical formula: atan(((e - e[1]) / e[1]) * 100) * 180/pi
        if m.calc_ema_angle is None:
            self.skipTest("ema_angle_rating not importable")
        ang = m.calc_ema_angle(101.0, 100.0)
        import math
        self.assertAlmostEqual(ang, math.degrees(math.atan(1.0)), places=3)


if __name__ == "__main__":
    unittest.main()
