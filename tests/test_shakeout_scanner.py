"""2Swing-Exp — Prakhar Shakeout scan condition tests (offline)."""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import numpy as np
import pandas as pd

import shakeout_scanner as sh


def make_df(n=260, drift=0.001, vol=350_000.0, tight_from=-10):
    """Gentle uptrend; last bars engineered for specific tests."""
    idx = pd.date_range("2025-01-01", periods=n, freq="D")
    close = pd.Series([100.0 * (1.0 + drift) ** i for i in range(n)], index=idx)
    high = close * 1.002
    low = close * 0.998
    o = close * 0.9995
    v = pd.Series([vol] * n, index=idx)
    df = pd.DataFrame({"Open": o, "High": high, "Low": low, "Close": close, "Volume": v})
    # force a tight 3/5/23-day band + demand tail on the last bars
    # (skipped when tight_from >= n)
    base = float(close.iloc[min(tight_from, n) - 1])
    for i in range(min(tight_from, n), n):
        df.iloc[i, df.columns.get_loc("Close")] = base
        df.iloc[i, df.columns.get_loc("Open")] = base * 0.999
        df.iloc[i, df.columns.get_loc("High")] = base * 1.005
        df.iloc[i, df.columns.get_loc("Low")] = base * 0.990
    # last bar: open & close in top 35% of range (demand tail)
    last = df.index[-1]
    rng = 0.015 * base
    df.loc[last, "Low"] = base
    df.loc[last, "Open"] = base + 0.70 * rng
    df.loc[last, "Close"] = base + 0.75 * rng
    df.loc[last, "High"] = base + rng
    return df


class ShakeoutConditionTests(unittest.TestCase):
    def test_pass_case(self):
        df = make_df(drift=0.0015)
        w52 = float(df["High"].iloc[-250:].max()) * 1.05  # close within 15% of 52w high
        res = sh.evaluate_shakeout(df, w52, mcap_cr=5000.0)
        self.assertTrue(res["pass"], res.get("checks"))

    def test_extended_above_16pct_fails(self):
        df = make_df(drift=0.008, tight_from=999)  # no flat band -> close runs far above EMA50
        res = sh.evaluate_shakeout(df, float(df["High"].max()) * 1.1, mcap_cr=5000.0)
        self.assertFalse(res["checks"]["c_not_extended_16pct"])

    def test_range3_violation_fails(self):
        df = make_df()
        # widen last 3 days so the 3-day range cap breaks
        base = float(df["Close"].iloc[-4])
        for i in range(-3, 0):
            df.iloc[i, df.columns.get_loc("High")] = base * 1.12
            df.iloc[i, df.columns.get_loc("Low")] = base * 0.90
        res = sh.evaluate_shakeout(df, float(df["High"].max()) * 1.05, mcap_cr=5000.0)
        self.assertFalse(res["checks"]["c_range3_lte_1_14"])

    def test_demand_tail_required(self):
        df = make_df()
        last = df.index[-1]
        # close in the BOTTOM of the range -> demand tail fails
        df.loc[last, "Low"] = 100.0
        df.loc[last, "High"] = 104.0
        df.loc[last, "Open"] = 101.0
        df.loc[last, "Close"] = 100.3
        res = sh.evaluate_shakeout(df, 200.0, mcap_cr=5000.0)
        self.assertFalse(res["checks"]["c_close_demand_tail"])
        self.assertFalse(res["checks"]["c_open_demand_tail"])

    def test_below_85pct_of_52w_high_fails(self):
        df = make_df()
        # 52w high way above current close -> fails near-high clause
        res = sh.evaluate_shakeout(df, float(df["Close"].iloc[-1]) * 1.30, mcap_cr=5000.0)
        self.assertFalse(res["checks"]["c_near_52w_high"])

    def test_mcap_bounds(self):
        df = make_df()
        w52 = float(df["High"].max()) * 1.05
        self.assertFalse(sh.evaluate_shakeout(df, w52, mcap_cr=80.0)["checks"]["c_mcap_gt_100"])
        self.assertFalse(sh.evaluate_shakeout(df, w52, mcap_cr=45000.0)["checks"]["c_mcap_lte_40000"])

    def test_short_history_returns_empty(self):
        self.assertEqual(sh.evaluate_shakeout(make_df(n=30), 100.0, 1000.0), {})

    def test_row_format(self):
        row = {
            "clean_symbol": "USHAMART", "qty": 100, "sl_pts": 15, "sl_price": 486.0,
            "price": 501.5, "demand_tail_pct": 85.2, "ext50_pct": 0.5,
        }
        line = sh.format_shakeout_row(row)
        self.assertIn("BUY Q 100", line)
        self.assertIn("DT 85%", line)
        self.assertIn("EXT50 +0.5%", line)


if __name__ == "__main__":
    unittest.main()
