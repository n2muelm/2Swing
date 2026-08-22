"""2Swing-Exp — Gann Square Box 1D engine tests (offline, synthetic)."""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import numpy as np
import pandas as pd

import gann_1d_scanner as g


def make_df(n=420, seed=11):
    """Wavy uptrend with clear pivots, ending near the top of a box."""
    rng = np.random.default_rng(seed)
    trend = np.linspace(0, 45, n)
    wave = 9.0 * np.sin(np.linspace(0, 9 * np.pi, n))
    close = 100.0 + trend + wave + rng.normal(0, 0.4, n)
    high = close + rng.uniform(0.5, 2.0, n)
    low = close - rng.uniform(0.5, 2.0, n)
    open_ = close - rng.uniform(-0.5, 0.5, n)
    vol = np.full(n, 250_000.0)
    idx = pd.date_range("2024-01-01", periods=n, freq="D")
    return pd.DataFrame({"Open": open_, "High": high, "Low": low, "Close": close, "Volume": vol}, index=idx)


class BoxGeometryTests(unittest.TestCase):
    def test_pivots_find_extremes(self):
        df = make_df(n=300)
        hi, lo = g.pivots(df["High"], 10)
        self.assertTrue(len(hi) > 2 and len(lo) > 2)
        for idx, val in hi[:5]:
            self.assertAlmostEqual(val, float(df["High"].iloc[idx - 10:idx + 11].max()), places=1)

    def test_build_box_geometry(self):
        box = g.build_box((100, 220.0), (80, 180.0))
        self.assertEqual((box["t1"], box["t2"], box["top"], box["bot"]), (80, 100, 220.0, 180.0))
        self.assertEqual((box["dT"], box["dP"]), (20, 40.0))

    def test_forward_projection_repeats(self):
        box = g.build_box((100, 220.0), (80, 180.0))
        proj = g.project_box(box, 150)
        self.assertEqual((proj["left"], proj["right"], proj["ox"]), (140, 160, 2))

    def test_box_metrics_fibs_diag_time(self):
        box = g.build_box((100, 220.0), (80, 180.0))
        m = g.box_metrics(box, close_now=205.0, now=150)
        self.assertAlmostEqual(m["pi"], 0.625, places=2)
        self.assertAlmostEqual(m["tau"], 0.5, places=2)
        self.assertEqual(m["fibs"]["61.8%"], round(180 + 40 * 0.618, 2))
        self.assertEqual(m["diag_up"], 200.0)
        # fib time is a session index
        self.assertEqual(m["ftimes"]["50%"], 140 + 10)

    def test_current_box_rejects_noise(self):
        n = 300
        idx = pd.date_range("2024-01-01", periods=n, freq="D")
        df = pd.DataFrame({"Open": 100.0, "High": 100.5, "Low": 99.5, "Close": 100.0, "Volume": 200_000.0}, index=idx)
        self.assertIsNone(g.current_daily_box(df, lb=20))


class SignalTests(unittest.TestCase):
    def test_extended_flag_when_above_top(self):
        box = g.build_box((100, 220.0), (80, 180.0))
        m = g.box_metrics(box, close_now=230.0, now=150)  # above top → π > 1
        self.assertGreaterEqual(m["pi"], 1.0)

    def test_spring_requires_inside_upper_quadrant(self):
        box = g.build_box((100, 220.0), (80, 180.0))
        m = g.box_metrics(box, close_now=205.0, now=158)  # τ=0.9, π=0.625
        self.assertTrue(0.618 <= m["pi"] < 1.0)
        self.assertGreaterEqual(m["tau"], 0.618)
        self.assertGreaterEqual(205.0, m["fibs"]["61.8%"])

    def test_build_rows_5k_rule_and_excludes_extended(self):
        ev = {
            "symbol": "TESTCO",
            "metrics": {"price": 500.0, "low3d": 480.0, "avgVol": 300000,
                        "box": {"tau": 0.5, "pi": 1.02}},
            "signals": [
                {"type": "GANN_BREAK", "stars": "⭐⭐⭐", "top": 495.0, "tau": 0.5, "pi": 1.02, "fib618": 470.0},
                {"type": "GANN_EXTENDED", "stars": "—", "top": 495.0, "tau": 0.9, "pi": 1.5},
            ],
        }
        rows = g.build_rows([ev])
        self.assertEqual(len(rows), 1)  # EXTENDED excluded
        sig, sym, caption = rows[0]
        self.assertEqual(sig, "GANN_BREAK")
        self.assertEqual(sym, "TESTCO")
        # SL = low3d 480 → 20 pts → qty = floor(5000/20/10)*10 = 250
        self.assertIn("Q 250", caption)
        self.assertIn("SL ₹ 480", caption)
        self.assertIn("⭐⭐⭐", caption)
        self.assertIn("τ 0.50 π 1.02", caption)

    def test_build_rows_sorted_break_first(self):
        ev = {
            "symbol": "MIX",
            "metrics": {"price": 300.0, "low3d": 290.0},
            "signals": [
                {"type": "GANN_DIAG", "stars": "⭐", "tau": 0.5, "pi": 0.7},
                {"type": "GANN_BREAK", "stars": "⭐⭐⭐", "top": 295.0, "tau": 0.6, "pi": 1.01, "fib618": 280.0},
                {"type": "GANN_SPRING", "stars": "⭐⭐", "tau": 0.8, "pi": 0.7, "fib618": 280.0, "r3": 1.1},
            ],
        }
        rows = g.build_rows([ev])
        # per-symbol dedupe: one row, highest priority (BREAK) kept
        self.assertEqual([r[0] for r in rows], ["GANN_BREAK"])
        self.assertEqual(len(rows), 1)


class UniverseTests(unittest.TestCase):
    def test_load_universe_filters_junk(self):
        lines = "RELIANCE\n\t\nNSE:NIFTY\nBAD SYM\nACC\n"
        with open("/tmp/_uni_test.txt", "w") as f:
            f.write(lines)
        syms = g.load_universe("/tmp/_uni_test.txt", cap=10)
        self.assertIn("RELIANCE", syms)
        self.assertIn("ACC", syms)
        self.assertNotIn("NSE:NIFTY", syms)
        self.assertNotIn("BAD SYM", syms)


if __name__ == "__main__":
    unittest.main()

class DedupeTests(unittest.TestCase):
    def _result(self, sym, signals):
        return {"symbol": sym,
                "metrics": {"price": 1203.0, "low3d": 1180.0},
                "signals": signals}

    def test_one_row_per_symbol_best_signal_wins(self):
        ev = self._result("360ONE", [
            {"type": "GANN_SPRING", "stars": "⭐⭐", "tau": 0.85, "pi": 0.89, "fib618": 1121.0},
            {"type": "GANN_DIAG", "stars": "⭐", "tau": 0.85, "pi": 0.89},
        ])
        rows = g.build_rows([ev])
        syms = [r[1] for r in rows]
        self.assertEqual(len(syms), len(set(syms)))   # no duplicate symbol
        self.assertEqual(rows[0][0], "GANN_SPRING")   # higher priority kept
        self.assertIn("SPRING", rows[0][2])

    def test_break_beats_spring(self):
        ev = self._result("X", [
            {"type": "GANN_SPRING", "stars": "⭐⭐", "tau": 0.8, "pi": 0.8, "fib618": 100.0},
            {"type": "GANN_BREAK", "stars": "⭐⭐⭐", "tau": 0.8, "pi": 0.8, "fib618": 100.0},
        ])
        rows = g.build_rows([ev])
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0][0], "GANN_BREAK")


if __name__ == "__main__":
    unittest.main()
