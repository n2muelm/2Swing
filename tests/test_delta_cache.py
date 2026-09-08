"""2Swing delta-cache tests (08 Sep 2026 speed fix #3).

merge_delta: append-only daily-bar merge for the incremental pkl update.
validate_prev_pkl: loud staleness/health gates before trusting a cache.
"""
import os
import sys
import unittest

import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import fetch_market_data as fmd


def make_frame(start, n, close0=100.0, step=1.0):
    idx = pd.bdate_range(start, periods=n)
    return pd.DataFrame({
        "Open": [close0] * n, "High": [close0] * n, "Low": [close0] * n,
        "Close": [close0 + step * i for i in range(n)],
        "Volume": [1e6] * n,
    }, index=idx)


def _last_market_day():
    """Most recent weekday <= today (IST) — the newest bar date the market
    could have. Used instead of hard-coded dates so these tests never rot
    with the calendar (09 Sep 2026: hard-coded 2026-09-08 fixture failed
    once IST rolled to 09 Sep)."""
    from zoneinfo import ZoneInfo
    today = pd.Timestamp.now(tz=ZoneInfo("Asia/Kolkata")).normalize().tz_localize(None)
    while today.dayofweek >= 5:
        today -= pd.Timedelta(days=1)
    return today


class TestMergeDelta(unittest.TestCase):
    def test_normal_delta_appends_new_days(self):
        old = {"A.NS": make_frame("2026-08-20", 7)}          # ends Aug 28
        new = {"A.NS": make_frame("2026-08-26", 5)}          # Aug 26..Sep 1 (overlap)
        merged, stats = fmd.merge_delta(old, new)
        self.assertEqual(merged["A.NS"].index[-1], pd.Timestamp("2026-09-01"))
        self.assertFalse(merged["A.NS"].index.duplicated().any())
        self.assertEqual(merged["A.NS"].index.is_monotonic_increasing, True)
        self.assertGreater(len(merged["A.NS"]), len(old["A.NS"]))
        self.assertEqual(stats["updated"], 1)

    def test_overlap_rows_take_fresh_values(self):
        old = make_frame("2026-08-20", 7).copy()
        new = make_frame("2026-08-27", 4)
        overlap_date = pd.Timestamp("2026-08-28")
        new.loc[overlap_date, "Close"] = 999.0
        old.loc[overlap_date, "Close"] = 101.0
        merged, _ = fmd.merge_delta({"A.NS": old}, {"A.NS": new})
        self.assertEqual(merged["A.NS"].loc[overlap_date, "Close"], 999.0)

    def test_holiday_noop(self):
        old = {"A.NS": make_frame("2026-08-20", 7)}
        last3 = old["A.NS"].iloc[-3:]
        merged, stats = fmd.merge_delta(old, {"A.NS": last3})
        pd.testing.assert_frame_equal(merged["A.NS"], old["A.NS"], check_freq=False)
        self.assertEqual(stats, {"updated": 0, "unchanged": 1, "added": 0})

    def test_5y_trim(self):
        old = {"A.NS": make_frame("2020-01-01", 1300)}
        merged, _ = fmd.merge_delta(old, {})
        self.assertLessEqual(len(merged["A.NS"]), fmd.MAX_BARS)
        self.assertEqual(len(merged["A.NS"]), fmd.MAX_BARS)

    def test_ticker_missing_from_delta_kept(self):
        old = {"A.NS": make_frame("2026-08-20", 7), "B.NS": make_frame("2026-08-20", 7)}
        merged, stats = fmd.merge_delta(old, {"A.NS": make_frame("2026-08-28", 2)})
        pd.testing.assert_frame_equal(merged["B.NS"], old["B.NS"])
        self.assertEqual(stats["unchanged"], 1)

    def test_new_ticker_added_when_enough_bars(self):
        old = {"A.NS": make_frame("2026-08-20", 7)}
        merged, stats = fmd.merge_delta(old, {"C.NS": make_frame("2025-01-01", 60)})
        self.assertIn("C.NS", merged)
        self.assertEqual(stats["added"], 1)

    def test_new_ticker_rejected_when_too_short(self):
        old = {"A.NS": make_frame("2026-08-20", 7)}
        merged, stats = fmd.merge_delta(old, {"C.NS": make_frame("2026-08-20", 5)})
        self.assertNotIn("C.NS", merged)
        self.assertEqual(stats["added"], 0)

    def test_empty_new_keeps_all_old(self):
        old = {"A.NS": make_frame("2026-08-20", 7), "B.NS": make_frame("2026-08-20", 7)}
        merged, stats = fmd.merge_delta(old, {})
        pd.testing.assert_frame_equal(merged["A.NS"], old["A.NS"])
        pd.testing.assert_frame_equal(merged["B.NS"], old["B.NS"])
        self.assertEqual(stats, {"updated": 0, "unchanged": 2, "added": 0})


class TestValidatePrevPkl(unittest.TestCase):
    def _prev(self, last_day=None, n_tickers=100):
        if last_day is None:
            last_day = _last_market_day()
        # 70 business days ENDING at last_day (previously a fixed-start frame
        # whose end date drifted stale as the calendar moved)
        idx = pd.bdate_range(end=pd.Timestamp(last_day), periods=70)
        nifty = pd.DataFrame({
            "Open": [100.0] * 70, "High": [100.0] * 70, "Low": [100.0] * 70,
            "Close": [100.0 + i for i in range(70)], "Volume": [1e6] * 70,
        }, index=idx)
        frames = {"^NSEI": nifty}
        for i in range(n_tickers):
            frames[f"T{i}.NS"] = make_frame("2026-06-01", 70)
        return {"frames": frames, "symbols": [f"T{i}" for i in range(n_tickers)]}

    def test_fresh_cache_valid(self):
        prev = self._prev()   # last bar = most recent market day (<= 2d old)
        self.assertIsNone(fmd.validate_prev_pkl(prev, prev["symbols"]))

    def test_stale_cache_rejected(self):
        prev = self._prev(_last_market_day() - pd.Timedelta(days=7))   # 7d old
        reason = fmd.validate_prev_pkl(prev, prev["symbols"])
        self.assertIsNotNone(reason)
        self.assertIn("stale", reason)

    def test_missing_nifty_rejected(self):
        prev = self._prev()
        del prev["frames"]["^NSEI"]
        self.assertIsNotNone(fmd.validate_prev_pkl(prev, prev["symbols"]))

    def test_thin_cache_rejected(self):
        prev = self._prev(n_tickers=10)   # 11 frames vs a 100-name universe
        big_universe = [f"X{i}" for i in range(100)]
        self.assertIsNotNone(fmd.validate_prev_pkl(prev, big_universe))

    def test_short_nifty_rejected(self):
        prev = self._prev()
        prev["frames"]["^NSEI"] = prev["frames"]["^NSEI"].iloc[-10:]
        self.assertIsNotNone(fmd.validate_prev_pkl(prev, prev["symbols"]))


if __name__ == "__main__":
    unittest.main(verbosity=2)
