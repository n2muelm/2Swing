"""Sector-RS prefilter tests (user rule 23 Aug 2026): strong + slightly-weaker
sectors kept, weakest cut, untagged symbols always in play."""
import numpy as np
import pandas as pd
import unittest

import swing_exp_mixed as m


def _frame(slope_per_day, n=400):
    idx = pd.date_range("2025-01-01", periods=n, freq="B")
    base = 100.0 * np.cumprod(np.full(n, 1.0 + slope_per_day))
    return pd.DataFrame({"Close": base}, index=idx)


class SectorPrefilterTests(unittest.TestCase):
    NIFTY = pd.Series(np.full(400, 24000.0),
                      index=pd.date_range("2025-01-01", periods=400, freq="B"))

    def setUp(self):
        self.frames = {
            "STRONG1": _frame(0.002), "STRONG2": _frame(0.0018),
            "MID1": _frame(0.0004),
            "WEAK1": _frame(-0.0012),
            "NOTAG": _frame(0.001),
        }
        self.sectors = {"STRONG1": {"SECT_A"}, "STRONG2": {"SECT_A"},
                        "MID1": {"SECT_B"}, "WEAK1": {"SECT_C"}, "NOTAG": set()}

    def test_strong_and_mid_kept_weakest_cut(self):
        allowed, meta = m.sector_prefilter(self.frames, self.NIFTY, self.sectors,
                                           strong_n=1, keep=2 / 3)
        self.assertEqual(meta["strong"], ["SECT_A"])
        self.assertEqual(meta["skipped"], ["SECT_C"])
        self.assertIn("STRONG1", allowed)
        self.assertIn("MID1", allowed)
        self.assertNotIn("WEAK1", allowed)

    def test_untagged_symbol_always_kept(self):
        allowed, meta = m.sector_prefilter(self.frames, self.NIFTY, self.sectors,
                                           strong_n=3, keep=1 / 3)
        self.assertIn("NOTAG", allowed)

    def test_multi_tag_stock_survives_via_any_strong_sector(self):
        sectors = dict(self.sectors)
        sectors["WEAK1"] = {"SECT_C", "SECT_A"}   # rides along with strong sector
        allowed, meta = m.sector_prefilter(self.frames, self.NIFTY, sectors,
                                           strong_n=1, keep=2 / 3)
        self.assertIn("WEAK1", allowed)           # multi-membership respected
        self.assertEqual(meta["skipped"], ["SECT_C"])

    def test_short_data_passes_through(self):
        short = {"X": pd.DataFrame({"Close": [1.0, 1.1]})}
        allowed, meta = m.sector_prefilter(short, self.NIFTY, {"X": {"SEC_X"}}, strong_n=4)
        self.assertIn("note", meta)


if __name__ == "__main__":
    unittest.main()
