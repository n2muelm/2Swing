"""2Swing pure-logic tests — Chartink half + Mega VCP risk math.

No network calls. Includes the regression for the `math` import bug that
killed the Chartink half on every run.
"""
import unittest

import pandas as pd

import chartink_to_tradingview as ctv
import swing_engine as se


class ChartinkTests(unittest.TestCase):
    def test_conservative_long_rounding_math_regression(self):
        # Previously raised NameError: name 'math' is not defined.
        price, sl_price, sl_points, qty = ctv.conservative_long_rounding(1875, 1852, 5000)
        self.assertEqual(price, 1875)
        self.assertEqual(sl_price, 1852)
        self.assertEqual(sl_points, 23)   # ceil(|1875-1852|)
        self.assertEqual(qty, 210)        # floor(5000/23 /10)*10

    def test_floor_qty_to_10(self):
        self.assertEqual(ctv.floor_qty_to_10(151.5), 150)
        self.assertEqual(ctv.floor_qty_to_10(5000 / 9), 550)

    def test_ema_support_sl_ladder_with_buffer(self):
        # close > EMA10 → SL = EMA20 * 0.995
        self.assertAlmostEqual(ctv.get_ema_support_sl(105.0, 104.0, 100.0, 95.0), 99.5)
        # EMA20 < close <= EMA10 → EMA50 * 0.995
        self.assertAlmostEqual(ctv.get_ema_support_sl(103.0, 105.0, 100.0, 95.0), 94.525)
        # nothing above → 5% below close
        sl = ctv.get_ema_support_sl(100.0, 0, 0, 0)
        self.assertAlmostEqual(sl, 95.0)

    def test_min_1_5_pct_stop_floor(self):
        # EMA50 stop sits only 0.7% below price → floor forces 1.5% distance
        # price(100) <= ema10(101), price <= ema20(100.5) → ladder gives
        # ema50*0.995 = 99.301 → (100-99.301)/100 = 0.7% < 1.5% → floored.
        sl = ctv.get_ema_support_sl(100.0, 101.0, 100.5, 99.8)
        self.assertAlmostEqual(sl, 98.5)  # 100 * 0.985

    def test_format_tvwl_line_shape(self):
        line = ctv.format_tvwl_line("BUY", 210, 23, 1852, 1875)
        self.assertIn("BUY", line)
        self.assertIn("Q 210", line)
        self.assertIn("SL 23", line)


class SwingEngineTests(unittest.TestCase):
    def test_ema_support_ladder(self):
        # close > EMA10 → EMA20
        self.assertEqual(se.get_ema_support_sl(105.0, 104.0, 100.0, 95.0), 100.0)
        # EMA20 < close <= EMA10 → EMA50
        self.assertEqual(se.get_ema_support_sl(103.0, 105.0, 100.0, 95.0), 95.0)
        # no valid EMA → 5% below close
        self.assertAlmostEqual(se.get_ema_support_sl(100.0, 0, 0, 0), 95.0)

    def test_round_qty_5k_rule(self):
        entry, stop, sl_pts, qty = se.round_qty_5k_rule(1875, 1852, 5000)
        self.assertEqual((entry, stop, sl_pts), (1875, 1852, 23))
        self.assertEqual(qty, 210)  # floor(5000/23 /10)*10
        self.assertLessEqual(qty * sl_pts, 5000)

    def test_round_qty_min_10(self):
        # wide stop → tiny qty still floored to minimum 10
        _, _, _, qty = se.round_qty_5k_rule(2000, 1500, 5000)
        self.assertEqual(qty, 10)

    def test_round_qty_invalid_stop_uses_3pct(self):
        entry, stop, sl_pts, qty = se.round_qty_5k_rule(2000, 2000, 5000)
        self.assertEqual(sl_pts, 60)       # 3% of 2000
        self.assertEqual(qty, 80)          # floor(5000/60 /10)*10

    def test_build_watchlist_payload_per_account_risk(self):
        """A1 ₹5K / A2 ₹1K: same rows, different Q in captions."""
        import swing_engine as se
        item = {
            "clean_symbol": "HIRECT", "tv_symbol": "NSE:HIRECT",
            "sl_pts": 246, "sl_price": 1000, "price": 1256,
            "stars": 5, "qty": 20, "candle": "HAMMER",
            "ai_stars": 0, "ai_pick": False,
        }
        p1 = se.build_watchlist_payload([], [item], risk=5000)
        p2 = se.build_watchlist_payload([], [item], risk=1000)
        h1 = [x for x in p1 if x.startswith("###") and "BUY Q" in x][0]
        h2 = [x for x in p2 if x.startswith("###") and "BUY Q" in x][0]
        # 5000/246=20.3 -> 20 ; 1000/246=4.06 -> 10 (min lot)
        self.assertIn("Q 20", h1)
        self.assertIn("Q 10", h2)
        self.assertIn("###₹5000 risk per stock", p1)
        self.assertIn("###₹1000 risk per stock", p2)

    def test_compute_targets_2r_3r(self):
        self.assertEqual(se.compute_targets(1875, 23), (1921, 1944))

    def test_candlestick_patterns(self):
        def row(o, h, l, c):
            return pd.DataFrame([{"Open": o, "High": h, "Low": l, "Close": c}])

        # body 6.25% of range → DOJI branch
        self.assertIn("DOJI", se.identify_candlestick_pattern(row(100, 104, 96, 100.5)))
        # body 23% of range (>20% doji threshold, <=30%), body at top,
        # lower shadow 3.3x body, no upper wick → HAMMER
        self.assertEqual(se.identify_candlestick_pattern(row(100, 101.5, 95, 101.5)), "HAMMER")
        # body = 100% of range → MARUBOZU
        self.assertEqual(se.identify_candlestick_pattern(row(100, 110, 100, 110)), "BULLISH MARUBOZU")

    def test_format_watchlist_header_clean(self):
        # 08 Sep 2026 (user): uncluttered — max 3 stars, no candle/buildup/tag tail
        item = {
            "sl_pts": 19, "sl_price": 463, "sl_label": "EMA20",
            "t1": 520, "t2": 539, "price": 482, "qty": 260,
            "candle": "BULLISH MARUBOZU", "buildup": "Long Buildup",
            "context_tag": "[VCP COIL]", "stars": 5,
        }
        self.assertEqual(
            se.format_watchlist_header(item),
            "⭐⭐⭐ 🟢 BUY Q 260 • SL 19 • SL ₹ 463 (EMA20) • T1 ₹ 520 • T2 ₹ 539 • ₹ 482",
        )

    def test_download_yahoo_batched_retries_silent_nan(self):
        # 08 Sep 2026: Yahoo rate-limits often return all-NaN frames WITHOUT
        # raising — the batched downloader must re-fetch the empty tickers
        # instead of silently dropping half the universe.
        import pandas as pd
        real_yf = se.yf
        state = {"calls": 0}

        class FakeYF:
            @staticmethod
            def download(tickers, **kw):
                state["calls"] += 1
                idx = pd.date_range("2020-01-01", periods=60)
                cols = {}
                for t in tickers:
                    cols[(t, "Close")] = ([float("nan")] * 60 if state["calls"] == 1
                                          else [100.0] * 60)
                return pd.DataFrame(cols, index=idx)

        se.yf = FakeYF
        try:
            frames = se._download_yahoo_batched(["AAA.NS", "BBB.NS"], batch_size=10)
        finally:
            se.yf = real_yf
        self.assertIn("AAA.NS", frames)
        self.assertIn("BBB.NS", frames)
        self.assertGreaterEqual(state["calls"], 2, "empty tickers must be retried")

    def test_build_watchlist_payload_total_stocks(self):
        # 08 Sep 2026: 'Last updated' line must carry the total stock count
        ai = [{"clean_symbol": "AAA", "ai_stars": 3, "sl_pts": 5, "sl_price": 95, "price": 100}]
        rest = [{"clean_symbol": "BBB", "stars": 4, "sl_pts": 10, "sl_price": 490, "price": 500}]
        p = se.build_watchlist_payload(ai, rest, risk=5000)
        self.assertIn("· Total Stocks 2", p[0])

    def test_load_preloaded_market_data_missing(self):
        # 08 Sep 2026 merge: no MARKET_DATA_FILE → None (standalone behaviour)
        import os as _os
        _os.environ.pop("MARKET_DATA_FILE", None)
        self.assertIsNone(se._load_preloaded_market_data())

    def test_weak_evening_star_gate(self):
        # 08 Sep 2026 (user, OBEROIRLTY 07 Sep shape): bearish star-like last
        # candle closing below all prev-3 closes → weak → skipped.
        base = {
            "Open":  [101.0, 103.0, 105.0, 105.0],
            "High":  [103.0, 105.0, 108.0, 108.0],
            "Low":   [100.0, 102.0, 104.0, 100.0],
            "Close": [103.0, 105.0, 107.0, 100.5],
        }
        self.assertTrue(se.is_weak_evening_star(pd.DataFrame(base)))
        # same shape but last close above prev-3 closes → not weak
        ok = dict(base); ok["Close"] = [103.0, 105.0, 107.0, 106.0]
        self.assertFalse(se.is_weak_evening_star(pd.DataFrame(ok)))
        # bullish last candle (no star) → not weak
        bull = dict(base)
        bull["Open"] = [101.0, 103.0, 105.0, 100.0]
        bull["Close"] = [103.0, 105.0, 107.0, 103.0]
        bull["High"] = [103.0, 105.0, 108.0, 103.5]
        self.assertFalse(se.is_weak_evening_star(pd.DataFrame(bull)))


if __name__ == "__main__":
    unittest.main()
