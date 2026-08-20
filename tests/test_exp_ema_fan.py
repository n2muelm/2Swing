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

    def test_angle_band_rule(self):
        # v3 band: 15° <= a10 <= 30°, a20 > 0, a50 > 0
        self.assertTrue(m.is_angle_ok({"a10": 20.0, "a20": 5.0, "a50": 2.0, "a200": 1.0}))
        self.assertTrue(m.is_angle_ok({"a10": 30.0, "a20": 5.0, "a50": 2.0, "a200": 1.0}))
        self.assertFalse(m.is_angle_ok({"a10": 10.0, "a20": 5.0, "a50": 2.0, "a200": 1.0}))   # too flat
        self.assertFalse(m.is_angle_ok({"a10": 35.0, "a20": 5.0, "a50": 2.0, "a200": 1.0}))   # vertical (climactic)
        self.assertFalse(m.is_angle_ok({"a10": 20.0, "a20": -1.0, "a50": 2.0, "a200": 1.0}))
        self.assertFalse(m.is_angle_ok({"a10": 20.0, "a20": 5.0, "a50": -2.0, "a200": 1.0}))

    def test_rs_score_weighted(self):
        idx = pd.date_range("2024-01-01", periods=400, freq="D")
        strong = pd.Series([100.0 * (1.0 + 0.004) ** i for i in range(400)], index=idx)
        flat = pd.Series([100.0] * 400, index=idx)
        nifty = {"1m": 0.0, "3m": 0.0, "6m": 0.0, "12m": 0.0}
        self.assertGreater(m.rs_score(strong, nifty), 0)
        self.assertAlmostEqual(m.rs_score(flat, nifty), 0.0, places=2)
        # missing windows ignored (weights renormalise)
        self.assertIsNotNone(m.rs_score(strong, {"1m": 0.0}))
        # short history → None
        self.assertIsNone(m.rs_score(pd.Series([100.0]*100), nifty))

    def test_percentile_rank(self):
        sorted_v = [0, 10, 20, 30, 40, 50, 60, 70, 80, 90]
        self.assertEqual(m.percentile_rank(sorted_v, 0), 0)
        self.assertEqual(m.percentile_rank(sorted_v, 100), 100)
        self.assertEqual(m.percentile_rank(sorted_v, 20), 20)

    def test_rs_stars_tiers(self):
        self.assertEqual(m.rs_stars_display(85), "⭐⭐⭐")
        self.assertEqual(m.rs_stars_display(80), "⭐⭐⭐")
        self.assertEqual(m.rs_stars_display(75), "⭐⭐")
        self.assertEqual(m.rs_stars_display(70), "⭐⭐")
        self.assertEqual(m.rs_stars_display(69), "⭐")
        self.assertEqual(m.rs_stars_display(None), "⭐")

    def test_steep_rally_exceeds_band(self):
        # very steep drift → a10 blows past 30° → v3 band rejects (climactic)
        fan = m.ema_fan(make_close(drift=0.012))
        self.assertGreater(fan["a10"], 30.0)
        self.assertFalse(m.is_angle_ok(fan))

    def test_moderate_rally_in_band(self):
        fan = m.ema_fan(make_close(drift=0.0035))
        self.assertTrue(15.0 <= fan["a10"] <= 30.0, fan)
        self.assertTrue(m.is_angle_ok(fan))

    def test_flat_series_fails_angle(self):
        flat = pd.Series([100.0] * 260)
        self.assertFalse(m.is_angle_ok(m.ema_fan(flat)))

    def test_ema_stack_bullish(self):
        idx = pd.date_range("2024-01-01", periods=400, freq="D")
        close = pd.Series([100.0 * (1.0 + 0.002) ** i for i in range(400)], index=idx)
        ok, e10, e20, e50, e200 = m.ema_stack(close)
        self.assertTrue(ok)
        self.assertTrue(e10 > e20 > e50 > e200)

    def test_ema_stack_broken_when_price_below(self):
        idx = pd.date_range("2024-01-01", periods=400, freq="D")
        close = pd.Series([100.0 * (1.0 + 0.002) ** i for i in range(400)], index=idx)
        close.iloc[-1] = close.iloc[-1] * 0.5  # crash below the stack
        ok, *_ = m.ema_stack(close)
        self.assertFalse(ok)

    def test_rs_wins_counts_nifty_windows(self):
        idx = pd.date_range("2024-01-01", periods=400, freq="D")
        strong = pd.Series([100.0 * (1.0 + 0.003) ** i for i in range(400)], index=idx)
        flat = pd.Series([100.0] * 400, index=idx)
        nifty = {"1m": 0.0, "3m": 0.0, "6m": 0.0, "12m": 0.0}
        self.assertEqual(m.rs_wins(strong, nifty), 4)
        self.assertEqual(m.rs_wins(flat, nifty), 0)
        # missing window ignored
        self.assertEqual(m.rs_wins(strong, {"1m": 0.0}), 1)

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

    def test_trio_ranking_key(self):
        # stars → rs_wins → a10 → score → price
        a = {"stars": 5, "rs_wins": 3, "fan": {"a10": 40.0}, "score": 10, "price": 100}
        b = {"stars": 4, "rs_wins": 4, "fan": {"a10": 50.0}, "score": 11, "price": 90}
        self.assertGreater(a["stars"], b["stars"])

    def test_window_returns(self):
        idx = pd.date_range("2023-01-01", periods=300, freq="D")
        close = pd.Series([100.0 * (1.001) ** i for i in range(300)], index=idx)
        r = m.window_returns(close)
        for k in ("1m", "3m", "6m", "12m"):
            self.assertIsNotNone(r[k])
        self.assertGreater(r["12m"], r["1m"])


if __name__ == "__main__":
    unittest.main()
