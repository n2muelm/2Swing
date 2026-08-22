"""Tests for raj_setups.py — offline, synthetic frames only."""

import os
import sys
import unittest

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import raj_setups as raj
import swing_exp_mixed as mix


def make_daily(closes, start="2025-08-01", high_off=0.01, low_off=0.01,
               vols=None):
    n = len(closes)
    idx = pd.bdate_range(start=start, periods=n)
    vols = vols if vols is not None else [2_000_000.0] * n
    return pd.DataFrame(
        {"Open": closes, "High": [c * (1 + high_off) for c in closes],
         "Low": [c * (1 - low_off) for c in closes], "Close": closes,
         "Volume": vols},
        index=idx,
    )


class TemplateStateTests(unittest.TestCase):
    def test_uptrend_passes_all_eight(self):
        # long steady uptrend, price near 52w high
        closes = np.linspace(100.0, 250.0, 280)
        df = make_daily(closes)
        st = raj.template_state(df, rs_rank=85.0)
        self.assertTrue(st["ok"])
        self.assertEqual(st["passed"], 8)

    def test_weak_rs_breaks_template(self):
        closes = np.linspace(100.0, 250.0, 280)
        df = make_daily(closes)
        st = raj.template_state(df, rs_rank=20.0)
        self.assertEqual(st["passed"], 7)  # everything but rs_top_quartile

    def test_downtrend_fails(self):
        closes = np.linspace(250.0, 100.0, 280)
        df = make_daily(closes)
        st = raj.template_state(df, rs_rank=85.0)
        self.assertLess(st["passed"], 4)

    def test_short_history_not_ok(self):
        df = make_daily(np.linspace(100, 200, 150))
        self.assertFalse(raj.template_state(df, 85.0)["ok"])


class FreshPassTests(unittest.TestCase):
    def test_fresh_pass_fires_after_recent_fails(self):
        # 300 bars: downtrend then sharp recovery — template fails historically,
        # passes today
        closes = list(np.linspace(100.0, 60.0, 270)) + list(np.linspace(70.0, 260.0, 30))
        df = make_daily(closes)
        fp = raj.trend_template_fresh_pass(df, rs_rank=90.0)
        self.assertTrue(fp, "expected a fresh pass")
        self.assertEqual(fp["passed_today"], 8)
        self.assertGreaterEqual(fp["failed_days"], 2)

    def test_longstanding_pass_is_not_fresh(self):
        # whole history is a clean uptrend → template has been passing for weeks
        closes = np.linspace(100.0, 250.0, 300)
        df = make_daily(closes)
        fp = raj.trend_template_fresh_pass(df, rs_rank=90.0)
        self.assertEqual(fp, {})

    def test_failing_today_is_not_fresh(self):
        closes = np.linspace(250.0, 100.0, 300)
        df = make_daily(closes)
        self.assertEqual(raj.trend_template_fresh_pass(df, rs_rank=90.0), {})


class VwapReclaimTests(unittest.TestCase):
    def _sess(self, closes, vols=None):
        n = len(closes)
        idx = pd.date_range("2026-08-20 09:15", periods=n, freq="30min")
        vols = vols if vols is not None else [100_000.0] * n
        return pd.DataFrame(
            {"Open": closes, "High": [c * 1.01 for c in closes],
             "Low": [c * 0.99 for c in closes], "Close": closes,
             "Volume": vols},
            index=idx,
        )

    def test_reclaim_fires(self):
        # dip below VWAP early, close above it; daily close > SMA20
        closes = [100.0, 95.0, 94.0, 96.0, 98.0, 102.0, 103.0, 104.0]
        df30 = self._sess(closes)
        daily = make_daily(np.linspace(90.0, 105.0, 60))  # rising → C > SMA20
        vw = raj.vwap_reclaim(df30, daily)
        self.assertTrue(vw)
        self.assertGreater(vw["sessionClose"], vw["vwap"])
        self.assertLess(vw["sessionLow"], vw["vwap"])

    def test_no_dip_below_vwap(self):
        closes = [100.0, 101.0, 102.0, 103.0, 104.0, 105.0, 106.0, 107.0]
        df30 = self._sess(closes)
        # every bar's low stays ABOVE the session VWAP (≈103.5) — no dip
        df30["Low"] = 103.8
        daily = make_daily(np.linspace(90.0, 105.0, 60))
        self.assertEqual(raj.vwap_reclaim(df30, daily), {})

    def test_downtrend_daily_rejected(self):
        closes = [100.0, 95.0, 94.0, 96.0, 98.0, 102.0, 103.0, 104.0]
        df30 = self._sess(closes)
        daily = make_daily(np.linspace(120.0, 90.0, 60))  # falling → C < SMA20
        self.assertEqual(raj.vwap_reclaim(df30, daily), {})

    def test_short_session_rejected(self):
        df30 = self._sess([100.0, 101.0])
        daily = make_daily(np.linspace(90.0, 105.0, 60))
        self.assertEqual(raj.vwap_reclaim(df30, daily), {})


class PegHoldTests(unittest.TestCase):
    def _gap_frame(self, gap_pct=0.06, vol_ratio=3.0, fill=False):
        n = 90
        closes = list(np.linspace(100.0, 120.0, n))
        vols = [1_000_000.0] * n
        gap_i = n - 5  # gap day, 4 bars after it
        pre_close = closes[gap_i - 1]
        closes[gap_i] = pre_close * (1 + gap_pct)
        vols[gap_i] = 1_000_000.0 * vol_ratio
        if fill:
            closes[gap_i + 1] = pre_close * 0.99  # fills the gap next day
        df = make_daily(closes, vols=vols)
        return df

    def test_held_gap_fires(self):
        peg = raj.peg_hold(self._gap_frame())
        self.assertTrue(peg)
        self.assertTrue(peg["held"])
        self.assertGreaterEqual(peg["gapPct"], 5.0)
        self.assertGreaterEqual(peg["volRatio"], 2.0)

    def test_filled_gap_not_held(self):
        peg = raj.peg_hold(self._gap_frame(fill=True))
        self.assertTrue(peg)          # gap event still found…
        self.assertFalse(peg["held"])  # …but the hold test failed

    def test_no_gap_returns_empty(self):
        df = make_daily(np.linspace(100.0, 120.0, 90))
        self.assertEqual(raj.peg_hold(df), {})


if __name__ == "__main__":
    unittest.main()

class MixedSelectionTests(unittest.TestCase):
    def _vcp(self, sym, stars=4):
        return {"clean_symbol": sym, "tv_symbol": f"NSE:{sym}",
                "stars": stars, "qty": 10, "sl_pts": 5, "sl_price": 100,
                "t1": 110, "t2": 115, "price": 105,
                "context_tag": "[VCP COIL]", "buildup": None,
                "candle": "HAMMER"}

    def _fresh(self, sym):
        return {"clean_symbol": sym, "close": 105.0, "sma50": 100.0}

    def _vwap(self, sym):
        return {"clean_symbol": sym, "sessionClose": 104.0, "sessionLow": 99.0}

    def _peg(self, sym):
        return {"clean_symbol": sym, "close": 105.0, "preGapClose": 95.0,
                "gapDate": "2026-08-18"}

    def _raj(self, fresh=(), vwap=(), peg=()):
        return {"FRESH": [self._fresh(s) for s in fresh],
                "VWAP": [self._vwap(s) for s in vwap],
                "PEG": [self._peg(s) for s in peg]}

    def test_fresh_standalone_dropped(self):
        # intersection: Raj-only names (no VCP) are NOT rows
        mixed, dropped_vcp, dropped_fresh = mix.build_mixed([], self._raj(fresh=("AAA",)))
        self.assertNotIn("AAA", mixed)
        self.assertEqual(dropped_fresh, 1)

    def test_vcp_with_confirmation_kept(self):
        mixed, dropped_vcp, dropped_fresh = mix.build_mixed(
            [self._vcp("BBB")], self._raj(vwap=("BBB",)))
        self.assertIn("BBB", mixed)
        self.assertEqual(mixed["BBB"]["family"], "VCP")
        self.assertIn("VWAP", mixed["BBB"]["tags"])

    def test_unconfirmed_vcp_dropped(self):
        mixed, dropped_vcp, dropped_fresh = mix.build_mixed([self._vcp("CCC")], self._raj())
        self.assertNotIn("CCC", mixed)
        self.assertEqual(dropped_vcp, 1)

    def test_vwap_only_dropped(self):
        mixed, dropped_vcp, dropped_fresh = mix.build_mixed([], self._raj(vwap=("DDD",)))
        self.assertNotIn("DDD", mixed)

    def test_fresh_wins_over_vcp_with_tags(self):
        mixed, dropped_vcp, dropped_fresh = mix.build_mixed(
            [self._vcp("EEE")], self._raj(fresh=("EEE",), vwap=("EEE",)))
        self.assertEqual(mixed["EEE"]["family"], "FRESH")
        self.assertEqual(set(mixed["EEE"]["tags"]), {"FRESH", "VCP", "VWAP"})


class MixedPayloadTests(unittest.TestCase):
    def test_section_headers_appear_once(self):
        import swing_exp_mixed as mix
        from collections import Counter
        mixed = {
            "AAA": {"family": "VCP", "tags": ["VCP"], "tv_symbol": "NSE:AAA",
                    "caption": "⭐⭐⭐ BUY Q 10 • ₹ 100"},
            "BBB": {"family": "FRESH", "tags": ["FRESH"], "tv_symbol": "NSE:BBB",
                    "caption": "⭐⭐⭐ BUY Q 20 • ₹ 200"},
            "CCC": {"family": "VCP", "tags": ["VCP"], "tv_symbol": "NSE:CCC",
                    "caption": "⭐⭐⭐ BUY Q 30 • ₹ 300"},
            "DDD": {"family": "VWAP", "tags": ["VWAP"], "tv_symbol": "NSE:DDD",
                    "caption": "⭐⭐ BUY Q 40 • ₹ 400"},
        }
        payload, count = mix.build_payload(mixed)
        self.assertEqual(count, 4)
        c = Counter(payload)
        for line, n in c.items():
            self.assertEqual(n, 1, f"duplicate line: {line!r}")
        # family grouping: VCP block is contiguous
        fam_positions = [payload.index(f"###{f}") for f in ("FRESH", "VCP", "VWAP")]
        self.assertEqual(fam_positions, sorted(fam_positions))
        self.assertEqual(payload.count("###VCP"), 1)


if __name__ == "__main__":
    unittest.main()
