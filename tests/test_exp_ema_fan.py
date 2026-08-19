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


class IndustryStrengthTests(unittest.TestCase):
    def setUp(self):
        self.nifty = {"1m": 0.0, "3m": 2.0, "6m": -6.0, "12m": -1.0}

    def test_aggregation_strong_vs_weak(self):
        rets = {
            "A": {"1m": 20.0, "3m": 30.0, "6m": 40.0, "12m": 50.0},
            "B": {"1m": 10.0, "3m": 15.0, "6m": 20.0, "12m": 25.0},
            "C": {"1m": -5.0, "3m": -4.0, "6m": -3.0, "12m": -2.0},
            "D": {"1m": -8.0, "3m": -7.0, "6m": -6.0, "12m": -5.0},
        }
        imap = {"A": "steel", "B": "steel", "C": "banks", "D": "banks"}
        out = m.industry_strength(rets, self.nifty, imap, min_count=2)
        # steel per-stock rels: (20, 28, 46, 51) and (10, 13, 26, 26)
        # → means 36.25 and 18.75 → industry score = 27.5 (MEAN, not sum)
        self.assertAlmostEqual(out["steel"]["score"], 27.5, places=1)
        # banks per-stock rels: (-5,-6,3,-1) and (-8,-9,0,-4) → -2.25 & -5.25 → -3.75
        self.assertAlmostEqual(out["banks"]["score"], -3.75, places=1)
        self.assertEqual(out["steel"]["count"], 2)
        self.assertGreater(out["steel"]["score"], 0)
        self.assertLess(out["banks"]["score"], 0)

    def test_min_constituents(self):
        rets = {"A": {"1m": 20.0, "3m": 30.0, "6m": 40.0, "12m": 50.0}}
        imap = {"A": "single-stock-industry"}
        out = m.industry_strength(rets, self.nifty, imap, min_count=3)
        self.assertNotIn("single-stock-industry", out)

    def test_leaderboard_line_strong_only(self):
        ind = {
            "steel": {"score": 36.2, "count": 5},
            "banks": {"score": -2.3, "count": 6},
            "chem": {"score": 12.4, "count": 4},
        }
        line = m.industry_leaderboard_line(ind)
        self.assertIn("Steel", line)
        self.assertIn("Chem", line)
        self.assertNotIn("Banks", line)
        self.assertIn("▲", line)

    def test_pref_sort_strong_industry_first(self):
        weak5 = {"industry_strong": False, "stars": 5, "score": 10, "price": 100}
        strong4 = {"industry_strong": True, "stars": 4, "score": 8, "price": 200}
        self.assertGreater(m.pref_sort_key(strong4), m.pref_sort_key(weak5))
        # within strong: stars desc
        strong5 = {"industry_strong": True, "stars": 5, "score": 10, "price": 300}
        self.assertGreater(m.pref_sort_key(strong5), m.pref_sort_key(strong4))

    def test_window_returns(self):
        idx = pd.date_range("2023-01-01", periods=300, freq="D")
        close = pd.Series([100.0 * (1.001) ** i for i in range(300)], index=idx)
        r = m.window_returns(close)
        for k in ("1m", "3m", "6m", "12m"):
            self.assertIsNotNone(r[k])
        self.assertGreater(r["12m"], r["1m"])


if __name__ == "__main__":
    unittest.main()
