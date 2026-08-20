"""GannSwing — Gann box math + EMA fan + signal tests (offline, synthetic)."""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import numpy as np
import pandas as pd

import gann_angle_scanner as g


def make_df(n=400, seed=7):
    """Wavy series with clear pivots, ending near the top of a box."""
    rng = np.random.default_rng(seed)
    base = 100.0
    trend = np.linspace(0, 40, n)
    wave = 8.0 * np.sin(np.linspace(0, 10 * np.pi, n))
    close = base + trend + wave + rng.normal(0, 0.4, n)
    high = close + rng.uniform(0.5, 2.0, n)
    low = close - rng.uniform(0.5, 2.0, n)
    open_ = close - rng.uniform(-0.5, 0.5, n)
    vol = np.full(n, 250_000.0)
    idx = pd.date_range("2024-01-01", periods=n, freq="D")
    return pd.DataFrame({"Open": open_, "High": high, "Low": low, "Close": close, "Volume": vol}, index=idx)


class AngleTests(unittest.TestCase):
    def test_angle_formula_matches_pine(self):
        # atan(((e-e1)/e1)*100) * 180/pi → 1% change ≈ 45°
        self.assertAlmostEqual(g.ema_angle(101.0, 100.0), 45.0, places=1)
        self.assertAlmostEqual(g.ema_angle(100.0, 100.0), 0.0, places=1)
        self.assertLess(g.ema_angle(99.0, 100.0), 0)

    def test_fan_bullish_rule(self):
        self.assertTrue(g.is_bullish_fan({"a10": 20.0, "a20": 5.0, "a50": 2.0, "a200": 1.0}))
        self.assertFalse(g.is_bullish_fan({"a10": 10.0, "a20": 5.0, "a50": 2.0, "a200": 1.0}))  # a10 < 15
        self.assertFalse(g.is_bullish_fan({"a10": 20.0, "a20": -1.0, "a50": 2.0, "a200": 1.0}))  # a20 < 0
        self.assertFalse(g.is_bullish_fan({"a10": 20.0, "a20": 5.0, "a50": -2.0, "a200": 1.0}))  # a50 < 0


class BoxTests(unittest.TestCase):
    def test_pivots_find_extremes(self):
        df = make_df(n=300)
        hi, lo = g.pivots(df["High"], 10)
        self.assertTrue(len(hi) > 2 and len(lo) > 2)
        # a pivot high is the max of its 21-bar window
        for idx, val in hi[:5]:
            self.assertAlmostEqual(val, float(df["High"].iloc[idx - 10:idx + 11].max()), places=1)

    def test_box_geometry(self):
        box = g.build_box((100, 220.0), (80, 180.0))
        self.assertEqual(box["t1"], 80)
        self.assertEqual(box["t2"], 100)
        self.assertEqual(box["dT"], 20)
        self.assertEqual(box["top"], 220.0)
        self.assertEqual(box["bot"], 180.0)
        self.assertEqual(box["dP"], 40.0)

    def test_forward_projection_repeats(self):
        # t2=100, dT=20, now=150 → ox=2, current box [140,160]
        box = g.build_box((100, 220.0), (80, 180.0))
        proj = g.project_box(box, 150)
        self.assertEqual(proj["left"], 140)
        self.assertEqual(proj["right"], 160)
        self.assertEqual(proj["ox"], 2)

    def test_box_metrics_fibs_and_diag(self):
        box = g.build_box((100, 220.0), (80, 180.0))
        m = g.box_metrics(box, close_now=205.0, now=150)
        # π = (205-180)/40 = 0.625 ; τ = (150-140)/20 = 0.5
        self.assertAlmostEqual(m["pi"], 0.625, places=2)
        self.assertAlmostEqual(m["tau"], 0.5, places=2)
        self.assertEqual(m["fibs"]["61.8%"], round(180 + 40 * 0.618, 2))
        # rising diagonal at τ=0.5 → mid price
        self.assertEqual(m["diag_up"], 200.0)

    def test_current_box_rejects_tiny_noise_boxes(self):
        # flat series → any pivots give dT tiny or dP tiny → no usable box
        n = 300
        idx = pd.date_range("2024-01-01", periods=n, freq="D")
        df = pd.DataFrame({
            "Open": 100.0, "High": 100.5, "Low": 99.5, "Close": 100.0,
            "Volume": 200_000.0,
        }, index=idx)
        self.assertIsNone(g.current_daily_box(df, lb=20))


class EventStudyTests(unittest.TestCase):
    def test_study_counts_breaks(self):
        df = make_df(n=400)
        st = g.event_study(df, lb=20)
        self.assertGreaterEqual(st["boxes"], 1)
        s = g.summarize_study(st)
        self.assertIn("break_rate_pct", s)
        self.assertIn("median_ret20_after_break_pct", s)


class Exp2PushTests(unittest.TestCase):
    def test_build_rows_sizes_5k_rule(self):
        ev = {
            "symbol": "TESTCO",
            "metrics": {"price": 500.0, "ema20": 480.0, "avgVol": 300000},
            "signals": [
                {"type": "GANN_BREAK", "stars": "⭐⭐⭐", "top": 495.0,
                 "tau": 0.5, "pi": 1.02, "fan": "52°/40°/22°/12°"},
                {"type": "GANN_EXTENDED", "stars": "—", "top": 495.0,
                 "tau": 0.9, "pi": 1.5, "fan": "60°/50°/30°/15°"},
            ],
        }
        rows = g.build_rows([ev])
        # EXTENDED excluded; only BREAK remains; SL = ema20 (480) → 20 pts → qty = floor(5000/20/10)*10 = 240
        self.assertEqual(len(rows), 1)
        sig, sym, caption = rows[0]
        self.assertEqual(sig, "GANN_BREAK")
        self.assertEqual(sym, "TESTCO")
        self.assertIn("⭐⭐⭐", caption)
        self.assertIn("Q 250", caption)
        self.assertIn("SL ₹ 480", caption)
        self.assertIn("τ 0.50 π 1.02", caption)

    def test_account1_only_when_no_creds(self):
        old = os.environ.pop("TV_SESSIONID", None)
        try:
            self.assertIsNone(g.get_tradingview_account1())
        finally:
            if old:
                os.environ["TV_SESSIONID"] = old

    def test_account1_reads_creds(self):
        os.environ["TV_SESSIONID"] = "dummy"
        try:
            acc = g.get_tradingview_account1()
            self.assertEqual(acc["label"], "TradingView Account 1")
            self.assertEqual(acc["session_id"], "dummy")
        finally:
            os.environ.pop("TV_SESSIONID", None)


if __name__ == "__main__":
    unittest.main()
