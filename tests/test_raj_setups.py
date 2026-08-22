"""Tests for raj_setups.py + swing_exp_mixed.py (offline, synthetic frames)."""

import os
import sys
import unittest

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import raj_setups as raj
import swing_exp_mixed as mix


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


class Ema10RetestTests(unittest.TestCase):
    def test_25pct_body_now_counts_as_doji(self):
        # new user spec: body <= 30% + wicks >= 70% -> a 25%-body candle
        # with long wicks IS a doji now (the old 20% rule rejected it)
        closes = list(np.linspace(80.0, 110.0, 40)) + [115.0, 119.0, 120.0, 118.0, 114.9, 115.2]
        n = len(closes)
        idx = pd.bdate_range("2026-06-01", periods=n)
        df = pd.DataFrame(
            {"Open": [c * 1.01 for c in closes],
             "High": [c * 1.02 for c in closes],
             "Low": [c * 0.99 for c in closes],
             "Close": closes},
            index=idx)
        ema = float(df["Close"].ewm(span=10, adjust=False).mean().iloc[-2])
        last = df.index[-2]
        df.loc[last, "Low"] = ema * 0.995            # touch the line
        rng = df.loc[last, "High"] - df.loc[last, "Low"]
        mid = (df.loc[last, "High"] + df.loc[last, "Low"]) / 2
        df.loc[last, "Open"] = mid + rng * 0.125     # body = 25% of range
        df.loc[last, "Close"] = mid - rng * 0.125
        df.loc[df.index[-1], "Close"] = ema * 1.01   # hold near the line
        df.loc[df.index[-1], "Open"] = ema * 1.005
        df.loc[df.index[-1], "Low"] = ema * 1.02     # above the touch band
        df.loc[df.index[-1], "High"] = ema * 1.04
        out = mix.ema10_retest(df)
        self.assertTrue(out)
        self.assertTrue(out["doji"])                 # 25% body + 75% wicks


    def _frame(self, closes):
        n = len(closes)
        idx = pd.bdate_range("2026-06-01", periods=n)
        return pd.DataFrame(
            {"Open": [c * 1.01 for c in closes],
             "High": [c * 1.02 for c in closes],
             "Low": [c * 0.99 for c in closes],
             "Close": closes},
            index=idx,
        )

    def test_munjalau_style_fires(self):
        # run-up, retest-doji on EMA10, then a final bar holding near the line
        closes = list(np.linspace(80.0, 110.0, 40)) + [115.0, 119.0, 120.0, 118.0, 114.9, 115.2]
        df = self._frame(closes)
        ema = float(df["Close"].ewm(span=10, adjust=False).mean().iloc[-2])
        df.loc[df.index[-2], "Low"] = ema * 0.995          # retest bar dips 0.5% under
        df.loc[df.index[-2], "Open"] = df.loc[df.index[-2], "Close"] + 0.05  # doji body
        df.loc[df.index[-1], "Close"] = ema * 1.01         # hold near the line
        df.loc[df.index[-1], "Open"] = ema * 1.005
        df.loc[df.index[-1], "Low"] = ema * 1.02           # above the touch band
        df.loc[df.index[-1], "High"] = ema * 1.04
        out = mix.ema10_retest(df)
        self.assertTrue(out)
        self.assertTrue(out["doji"])
        self.assertGreater(out["close"], out["ema10"])
        self.assertLessEqual(out["lastExtPct"], 5.0)

    def test_retest_closing_below_rejected(self):
        closes = list(np.linspace(80.0, 110.0, 40)) + [115.0, 119.0, 120.0, 118.0, 112.0]
        df = self._frame(closes)
        ema = float(df["Close"].ewm(span=10, adjust=False).mean().iloc[-1])
        df.loc[df.index[-1], "Low"] = ema * 0.995
        df.loc[df.index[-1], "Close"] = ema * 0.99   # closed BELOW the line
        df.loc[df.index[-1], "Open"] = ema * 0.99 + 0.5
        self.assertEqual(mix.ema10_retest(df), {})

    def test_no_runup_rejected(self):
        df = self._frame([100.0] * 45)                # flat — no extension
        ema = float(df["Close"].ewm(span=10, adjust=False).mean().iloc[-1])
        df.loc[df.index[-1], "Low"] = ema * 0.995
        self.assertEqual(mix.ema10_retest(df), {})

    def test_no_touch_rejected(self):
        closes = list(np.linspace(80.0, 110.0, 40)) + [115.0, 119.0, 120.0, 118.0, 117.0]
        self.assertEqual(mix.ema10_retest(self._frame(closes)), {})

    def test_extended_last_candle_rejected(self):
        # retest fires but the LAST candle has run >5% above EMA10/EMA20
        # -> extension guard rejects (user spec: no chasing)
        closes = list(np.linspace(80.0, 110.0, 40)) + [115.0, 119.0, 120.0, 118.0, 114.9, 127.0]
        df = self._frame(closes)
        ema = float(df["Close"].ewm(span=10, adjust=False).mean().iloc[-2])
        df.loc[df.index[-2], "Low"] = ema * 0.995      # retest touches the line
        df.loc[df.index[-2], "Open"] = df.loc[df.index[-2], "Close"] + 0.05
        self.assertEqual(mix.ema10_retest(df), {})     # last candle too extended

    def test_above_ema20_but_ok_vs_ema10_accepted(self):
        # user rule: only EMA10 matters — a name 5%+ over EMA20 but within
        # 5% of EMA10 still qualifies
        closes = list(np.linspace(80.0, 110.0, 40)) + [115.0, 119.0, 120.0, 118.0, 114.9, 116.0]
        df = self._frame(closes)
        e10 = df["Close"].ewm(span=10, adjust=False).mean()
        e20 = df["Close"].ewm(span=20, adjust=False).mean()
        last_close = df["Close"].iloc[-1]
        assert last_close > e20.iloc[-1] * 1.05, "fixture: must be >5% above EMA20"
        assert last_close <= e10.iloc[-1] * 1.05, "fixture: must be within 5% of EMA10"
        ema = float(e10.iloc[-2])
        df.loc[df.index[-2], "Low"] = ema * 0.995      # retest touches EMA10
        df.loc[df.index[-2], "Open"] = df.loc[df.index[-2], "Close"] + 0.05  # doji
        df.loc[df.index[-1], "Low"] = ema * 1.02       # hold bar above touch band
        df.loc[df.index[-1], "High"] = ema * 1.04
        out = mix.ema10_retest(df)
        self.assertTrue(out)

    def test_non_doji_retest_flagged(self):
        closes = list(np.linspace(80.0, 110.0, 40)) + [115.0, 119.0, 120.0, 118.0, 114.9, 115.2]
        df = self._frame(closes)
        ema = float(df["Close"].ewm(span=10, adjust=False).mean().iloc[-2])
        df.loc[df.index[-2], "Low"] = ema * 0.995
        df.loc[df.index[-2], "Open"] = df.loc[df.index[-2], "Close"] * 0.96  # big body
        df.loc[df.index[-1], "Close"] = ema * 1.01
        df.loc[df.index[-1], "Open"] = ema * 1.005
        df.loc[df.index[-1], "Low"] = ema * 1.02    # hold bar above the touch band
        df.loc[df.index[-1], "High"] = ema * 1.04
        out = mix.ema10_retest(df)
        self.assertTrue(out)
        self.assertFalse(out["doji"])


if __name__ == "__main__":
    unittest.main()
