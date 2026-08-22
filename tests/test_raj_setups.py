"""Tests for raj_setups.py + swing_exp_mixed.py (offline, synthetic frames)."""

import os
import sys
import unittest

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import raj_setups as raj


def make_daily(closes, start="2025-08-01", vols=None):
    n = len(closes)
    idx = pd.bdate_range(start=start, periods=n)
    vols = vols if vols is not None else [2_000_000.0] * n
    return pd.DataFrame(
        {"Open": closes, "High": [c * 1.01 for c in closes],
         "Low": [c * 0.99 for c in closes], "Close": closes,
         "Volume": vols},
        index=idx,
    )


class TemplateStateTests(unittest.TestCase):
    def test_uptrend_passes_all_eight(self):
        st = raj.template_state(make_daily(np.linspace(100.0, 250.0, 280)), rs_rank=85.0)
        self.assertTrue(st["ok"])
        self.assertEqual(st["passed"], 8)

    def test_weak_rs_breaks_template(self):
        st = raj.template_state(make_daily(np.linspace(100.0, 250.0, 280)), rs_rank=20.0)
        self.assertEqual(st["passed"], 7)

    def test_downtrend_fails(self):
        st = raj.template_state(make_daily(np.linspace(250.0, 100.0, 280)), rs_rank=85.0)
        self.assertLess(st["passed"], 4)


class FreshPassTests(unittest.TestCase):
    def test_fresh_pass_fires_after_recent_fails(self):
        closes = list(np.linspace(100.0, 60.0, 270)) + list(np.linspace(70.0, 260.0, 30))
        fp = raj.trend_template_fresh_pass(make_daily(closes), rs_rank=90.0)
        self.assertTrue(fp)
        self.assertGreaterEqual(fp["failed_days"], 2)

    def test_longstanding_pass_is_not_fresh(self):
        fp = raj.trend_template_fresh_pass(make_daily(np.linspace(100.0, 250.0, 300)), rs_rank=90.0)
        self.assertEqual(fp, {})


if __name__ == "__main__":
    unittest.main()
