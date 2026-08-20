"""2Swing-Exp — Prakhar HIGH ROC + STRONG FLAGS engine tests (offline)."""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import numpy as np
import pandas as pd

import prakhar_scanners as pk


def make_df(n=600, drift=0.002, vol=350_000.0, big_day_every=10):
    """Uptrend with a >4% up day every N sessions (for ROC's big-day counter)."""
    idx = pd.date_range("2024-01-01", periods=n, freq="D")
    close = pd.Series([100.0 * (1.0 + drift) ** i for i in range(n)], index=idx)
    for i in range(1, n):
        if i % big_day_every == 0:
            close.iloc[i] = close.iloc[i - 1] * 1.045
    high = close * 1.004
    low = close * 0.996
    o = close * 0.999
    v = pd.Series([vol] * n, index=idx)
    return pd.DataFrame({"Open": o, "High": high, "Low": low, "Close": close, "Volume": v})


class RocEngineTests(unittest.TestCase):
    def test_pass_case(self):
        df = make_df(n=1300, big_day_every=8)  # ~62 big days in last 500
        res = pk.evaluate_roc(df, mcap_cr=5000.0, fno_set=set(), symbol="TEST")
        self.assertTrue(res["pass"], res.get("checks"))
        self.assertGreaterEqual(res["big_days"], 50)

    def test_too_few_big_days_fails(self):
        df = make_df(n=1300, big_day_every=1000)  # zero big days
        res = pk.evaluate_roc(df, mcap_cr=5000.0, fno_set=set(), symbol="TEST")
        self.assertFalse(res["checks"]["c_big_days_ge_50"])

    def test_fno_exclusion_fails(self):
        df = make_df(n=1300, big_day_every=8)
        res = pk.evaluate_roc(df, mcap_cr=5000.0, fno_set={"TEST"}, symbol="TEST")
        self.assertFalse(res["checks"]["c_cash_only"])
        self.assertFalse(res["pass"])

    def test_below_ema50_fails(self):
        df = make_df(n=1300, big_day_every=8)
        df.iloc[-1, df.columns.get_loc("Close")] = float(df["Close"].iloc[-2]) * 0.80
        res = pk.evaluate_roc(df, mcap_cr=5000.0, fno_set=set(), symbol="TEST")
        self.assertFalse(res["checks"]["c_above_ema50"])

    def test_mcap_floor(self):
        df = make_df(n=1300, big_day_every=8)
        res = pk.evaluate_roc(df, mcap_cr=200.0, fno_set=set(), symbol="TEST")
        self.assertFalse(res["checks"]["c_mcap_ge_300"])

    def test_short_history_empty(self):
        self.assertEqual(pk.evaluate_roc(make_df(n=300), 1000.0, set(), "X"), {})


class FlagEngineTests(unittest.TestCase):
    def _flag_df(self):
        """Engineered strong-flag pattern:
        - old spike (210) at -110 → 250-day max as of 15 sessions ago
        - decay to 120 by -16 (EMAs falling → c_early_15ago passes)
        - rally leg -15..-8 (+4%/day → ~165), below the old 210 spike
        - flag -7..-1 rising +0.5%/day (keeps EMA10/EMA20 hot, no blow-off)
        - rally volume 600k during -19..-6 (above SMA20 as of -15)"""
        n = 320
        idx = pd.date_range("2024-01-01", periods=n, freq="D")
        close = pd.Series([130.0] * n, index=idx, dtype=float)
        close.iloc[-110] = 210.0
        # gentle decay from -109 to -16: 210 -> 120
        start = 205.0
        for i, j in enumerate(range(-109, -15)):
            close.iloc[j] = start * (0.995 ** i)
        close.iloc[-15] = 120.0
        # rally leg -14..-8 at +4%/day
        for i in range(-14, -7):
            close.iloc[i] = close.iloc[i - 1] * 1.04
        # flag -7..-1: +0.5%/day
        for i in range(-7, 0):
            close.iloc[i] = close.iloc[i - 1] * 1.005
        high = close * 1.002
        low = close * 0.998
        o = close * 0.9995
        vol = pd.Series([350_000.0] * n, index=idx)
        for j in range(-19, -5):
            vol.iloc[j] = 600_000.0
        return pd.DataFrame({"Open": o, "High": high, "Low": low, "Close": close, "Volume": vol})

    def test_pass_case(self):
        df = self._flag_df()
        w52 = 200.0  # close (~163.5) is >80% of this → passes
        res = pk.evaluate_flag(df, mcap_cr=5000.0, w52_high=w52)
        self.assertTrue(res["pass"], res.get("checks"))

    def test_blow_off_day_fails(self):
        df = self._flag_df()
        df.iloc[-1, df.columns.get_loc("Close")] = float(df["Close"].iloc[-2]) * 1.06
        res = pk.evaluate_flag(df, 5000.0, float(df["High"].max()) * 1.05)
        self.assertFalse(res["checks"]["c_no_blowoff_5d"])

    def test_wide_flag_range_fails(self):
        df = self._flag_df()
        for i in range(-5, 0):
            df.iloc[i, df.columns.get_loc("High")] = float(df["Close"].iloc[i - 1]) * 1.06
            df.iloc[i, df.columns.get_loc("Low")] = float(df["Close"].iloc[i - 1]) * 0.94
        res = pk.evaluate_flag(df, 5000.0, float(df["High"].max()) * 1.2)
        self.assertFalse(res["checks"]["c_range3_le_1_05"])

    def test_below_80pct_of_52w_fails(self):
        df = self._flag_df()
        res = pk.evaluate_flag(df, 5000.0, float(df["Close"].iloc[-1]) * 1.35)
        self.assertFalse(res["checks"]["c_near_52w_80pct"])

    def test_no_rally_leg_fails(self):
        df = self._flag_df()
        # flatten the rally leg so Close[-5] is NOT 30% above Close[-15]
        df.iloc[-15:-5, df.columns.get_loc("Close")] = 120.0
        df.iloc[-5, df.columns.get_loc("Close")] = 121.0
        res = pk.evaluate_flag(df, 5000.0, float(df["High"].max()) * 1.3)
        self.assertFalse(res["checks"]["c_rally_leg"])

    def test_short_history_empty(self):
        self.assertEqual(pk.evaluate_flag(make_df(n=100), 1000.0, 200.0), {})


class FnoSetTests(unittest.TestCase):
    def test_load_fno_set_has_names(self):
        s = pk.load_fno_set()
        # repo ships dhan_nse_fno_lot_size.csv (211 symbols)
        self.assertGreater(len(s), 100)
        self.assertNotIn("NIFTY", s)
        self.assertIn("RELIANCE", s)


if __name__ == "__main__":
    unittest.main()
