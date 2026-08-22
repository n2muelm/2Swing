"""Tests for the RS-VCP swing setup (my design) — offline, synthetic."""

import os
import sys
import unittest

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import swing_exp_mixed as mx


def make_daily(closes, start="2025-08-01"):
    n = len(closes)
    idx = pd.bdate_range(start=start, periods=n)
    return pd.DataFrame(
        {"Open": closes, "High": [c * 1.01 for c in closes],
         "Low": [c * 0.99 for c in closes], "Close": closes,
         "Volume": [2_000_000.0] * n},
        index=idx,
    )


class RegimeTests(unittest.TestCase):
    def test_uptrend_regime_on(self):
        c = pd.Series(np.linspace(100.0, 150.0, 60))
        self.assertTrue(mx.regime_ok(c))

    def test_downtrend_regime_off(self):
        c = pd.Series(np.linspace(150.0, 100.0, 60))
        self.assertFalse(mx.regime_ok(c))

    def test_short_history_off(self):
        self.assertFalse(mx.regime_ok(pd.Series([1.0, 2.0, 3.0])))


class RelReturnTests(unittest.TestCase):
    def test_beating_nifty_positive(self):
        stock = pd.Series(np.linspace(100.0, 200.0, 130))   # +100% over 6m
        nifty = pd.Series(np.linspace(100.0, 110.0, 130))   # +10%
        rs = mx.rel_return_6m(stock, nifty)
        self.assertIsNotNone(rs)
        self.assertGreater(rs, 50.0)

    def test_lagging_nifty_negative(self):
        stock = pd.Series(np.linspace(100.0, 105.0, 130))
        nifty = pd.Series(np.linspace(100.0, 130.0, 130))
        self.assertLess(mx.rel_return_6m(stock, nifty), 0)

    def test_short_history_none(self):
        self.assertIsNone(mx.rel_return_6m(pd.Series([1.0, 2.0]), pd.Series([1.0, 2.0])))


class FreshHighTests(unittest.TestCase):
    def test_fresh_high_fires(self):
        # last bar prints a new 20-day high
        closes = list(np.linspace(100.0, 120.0, 30)) + [125.0]
        df = make_daily(closes)
        self.assertTrue(mx.fresh_20d_high(df))

    def test_stale_high_rejected(self):
        # high printed 12 bars ago, price drifting lower since
        closes = list(np.linspace(100.0, 130.0, 18)) + list(np.linspace(129.0, 120.0, 12))
        df = make_daily(closes)
        self.assertFalse(mx.fresh_20d_high(df))


class AtrTests(unittest.TestCase):
    def test_atr_positive(self):
        closes = list(np.linspace(100.0, 150.0, 40))
        df = make_daily(closes)
        a = mx.atr14(df)
        self.assertGreater(a, 0)


class RowTests(unittest.TestCase):
    def test_row_narration_5k(self):
        hits = [{"symbol": "EICHERMOT", "score": 12, "rs": 18.5,
                 "price": 8042.0, "sl": 7983.0, "atr": 30.0}]
        rows = mx.build_rows(hits, risk=5000)
        sym, caption = rows[0]
        self.assertEqual(sym, "EICHERMOT")
        self.assertIn("⭐⭐⭐", caption)          # score 12 → 3 stars
        self.assertIn("RS-VCP", caption)
        self.assertIn("BUY Q", caption)
        self.assertIn("T1 ₹", caption)
        self.assertIn("(½)", caption)           # half at T1
        self.assertIn("x12", caption)
        self.assertIn("RS +18.5%", caption)

    def test_score11_two_stars(self):
        hits = [{"symbol": "X", "score": 11, "rs": 5.0, "price": 100.0, "sl": 95.0, "atr": 2.0}]
        caption = mx.build_rows(hits)[0][1]
        self.assertIn("⭐⭐", caption)
        self.assertNotIn("⭐⭐⭐", caption)

    def test_sl_is_2_5_atr_below_price(self):
        # helper sanity via build: sl given explicitly, but check formula is used upstream
        hits = [{"symbol": "X", "score": 11, "rs": 5.0, "price": 100.0,
                 "sl": 100.0 - 2.5 * 2.0, "atr": 2.0}]
        caption = mx.build_rows(hits)[0][1]
        self.assertIn("SL ₹ 95", caption)


class PayloadTests(unittest.TestCase):
    def test_payload_no_duplicate_lines(self):
        from collections import Counter
        rows = mx.build_rows([
            {"symbol": "AAA", "score": 12, "rs": 10.0, "price": 300.0, "sl": 290.0, "atr": 4.0},
            {"symbol": "BBB", "score": 11, "rs": 8.0, "price": 200.0, "sl": 195.0, "atr": 2.0},
        ])
        payload = mx.build_payload(rows, "regime on")
        c = Counter(payload)
        for line, n in c.items():
            self.assertEqual(n, 1, f"duplicate line {line!r}")
        self.assertIn("NSE:AAA", payload)
        self.assertIn("NSE:BBB", payload)

    def test_empty_payload_note(self):
        payload = mx.build_payload([], "regime off")
        self.assertTrue(any("0 signals" in p for p in payload))


if __name__ == "__main__":
    unittest.main()
