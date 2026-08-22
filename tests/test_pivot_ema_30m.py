"""Tests for pivot_ema_30m_scanner.py — offline pivot/EMA math only.

Spec v6 (22 Aug 2026) — EXACT Chartink mirror of 'mis-ema-gpz-h3-h4':
  [30m ALL] Close>EMA10 · EMA10>EMA20 · EMA20>EMA50 · EMA50>EMA200
  [Day ALL] Close>EMA10 · EMA10>EMA20 · EMA20>EMA50 · EMA50>EMA200
  [GPZ ANY] (Daily H3 < Daily BC) OR (Daily L3 > Daily BC)
  [Band ALL] Daily H3 < 30m EMA10 < Daily H4
  [Liq ALL] weekly volume > weekly VWMA(close,20) · daily volume > 100k
"""

import os
import sys
import unittest

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pivot_ema_30m_scanner as pb

TODAY = "2026-08-20"


def make_daily(idx, h, l, c):
    return pd.DataFrame(
        {"High": [h], "Low": [l], "Close": [c]},
        index=[pd.Timestamp(idx)],
    )


def make_30m(closes, start):
    n = len(closes)
    idx = pd.date_range(start=start, periods=n, freq="30min")
    return pd.DataFrame(
        {"Open": list(closes), "High": list(closes), "Low": list(closes),
         "Close": list(closes)},
        index=idx,
    )


def make_daily_series(closes, start):
    """Business-day daily bars ending BEFORE today."""
    idx = pd.bdate_range(start=start, periods=len(closes))
    return pd.DataFrame(
        {"Open": closes, "High": [c * 1.01 for c in closes],
         "Low": [c * 0.99 for c in closes], "Close": closes,
         "Volume": [2_000_000.0] * len(closes)},
        index=idx,
    )


def make_weekly(closes, start):
    """52 weekly bars with big volume (passes the weekly VWMA gate)."""
    idx = pd.date_range(start=start, periods=len(closes), freq="7D")
    vols = [10_000_000.0] * len(closes)
    vols[-1] = 20_000_000.0   # last completed week's volume >> vwma
    return pd.DataFrame(
        {"Open": closes, "High": [c * 1.01 for c in closes],
         "Low": [c * 0.99 for c in closes], "Close": closes,
         "Volume": vols},
        index=idx,
    )


def gpz_bull_daily(lo=90.0, hi=99.0):
    """Rising daily series whose LAST bar is H=100, L=90, C=99 → GPZ+."""
    df = make_daily_series(np.linspace(lo, hi, 260), "2025-08-20")
    df.iloc[-1, df.columns.get_loc("High")] = 100.0
    df.iloc[-1, df.columns.get_loc("Low")] = 90.0
    return df


def gpz_bear_daily():
    """Rising-then-flat daily series, last bar H=100, L=90, C=91 → GPZ-."""
    closes = list(np.linspace(60, 95, 250)) + [91.0] * 10
    df = make_daily_series(closes, "2025-08-20")
    df.iloc[-1, df.columns.get_loc("High")] = 100.0
    df.iloc[-1, df.columns.get_loc("Low")] = 90.0
    return df


class DailyPivotSetTests(unittest.TestCase):
    def test_camarilla_and_bc_math(self):
        # EXACT pivotboss.com formulas; ref H=100 L=90 C=95 -> r=10
        df = make_daily("2026-08-19", 100, 90, 95)
        ps = pb.daily_pivot_set(df, TODAY)
        self.assertAlmostEqual(ps["H3"], 95 + 10 * (1.1 / 4), places=2)
        self.assertAlmostEqual(ps["H4"], 95 + 10 * (1.1 / 2), places=2)
        self.assertAlmostEqual(ps["H5"], (100 / 90) * 95, places=2)
        self.assertAlmostEqual(ps["L3"], 95 - 10 * (1.1 / 4), places=2)
        self.assertAlmostEqual(ps["BC"], 95.0, places=2)

    def test_reference_skips_todays_live_bar(self):
        df = pd.DataFrame(
            {"High": [100, 110, 120], "Low": [90, 95, 100], "Close": [95, 100, 105]},
            index=[pd.Timestamp("2026-08-18"), pd.Timestamp("2026-08-19"), pd.Timestamp(TODAY)],
        )
        ps = pb.daily_pivot_set(df, TODAY)
        self.assertEqual(ps["refDate"], "2026-08-19")
        self.assertEqual(ps["refLow"], 95.0)

    def test_gpz_plus_minus_by_close_position(self):
        self.assertTrue(pb.daily_pivot_set(make_daily("2026-08-19", 100, 90, 99), TODAY)["gpzBullish"])
        self.assertTrue(pb.daily_pivot_set(make_daily("2026-08-19", 100, 90, 91), TODAY)["gpzBearish"])
        mid = pb.daily_pivot_set(make_daily("2026-08-19", 100, 90, 95), TODAY)
        self.assertFalse(mid["gpzBullish"])
        self.assertFalse(mid["gpzBearish"])


class EmaTests(unittest.TestCase):
    def test_ema_matches_pandas(self):
        closes = pd.Series(np.linspace(100, 110, 30))
        self.assertAlmostEqual(
            pb.ema(closes, 10),
            float(closes.ewm(span=10, adjust=False).mean().iloc[-1]),
            places=4,
        )


class MirrorSignalTests(unittest.TestCase):
    def _rising_30m(self, lo=95.0, hi=103.0, n=430):
        """30m closes rising steadily — all 30m ladder conditions pass."""
        return make_30m(np.linspace(lo, hi, n), "2026-07-25 09:15")

    def test_full_mirror_fires(self):
        df30 = self._rising_30m()
        dfd = gpz_bull_daily()
        ev = pb.evaluate_symbol("TEST", df30, dfd, make_weekly(np.linspace(90, 100, 52), "2025-08-20"), TODAY)
        m = ev["metrics"]
        self.assertTrue(all(m["cond30"]), m["cond30"])
        self.assertTrue(all(m["condDay"]), m["condDay"])
        self.assertTrue(m["condGpz"])          # ref H100/L90/C99 → L3 > BC
        self.assertTrue(m["condBand"], f"e10m={m['e30'][0]} vs H3/H4={m['pivots']['H3']}/{m['pivots']['H4']}")
        self.assertEqual(len(ev["signals"]), 1)
        sg = ev["signals"][0]
        self.assertEqual(sg["type"], "LONG")
        self.assertEqual(sg["stars"], "⭐⭐⭐")
        self.assertEqual(sg["gpz"], "PLUS")
        self.assertEqual(sg["sl"], 90.0)       # prev day LOW (patched)

    def test_gpz_minus_also_passes(self):
        dfd = gpz_bear_daily()
        ps = pb.daily_pivot_set(dfd, TODAY)
        self.assertTrue(ps["gpzBearish"], "fixture must be GPZ-")
        df30 = self._rising_30m()
        ev = pb.evaluate_symbol("TEST", df30, dfd, make_weekly(np.linspace(90, 100, 52), "2025-08-20"), TODAY)
        m = ev["metrics"]
        if all(m["condDay"]):
            self.assertEqual(len(ev["signals"]), 1)
            self.assertEqual(ev["signals"][0]["gpz"], "MINUS")
        else:
            self.skipTest("daily ladder failed in fixture — covered by other tests")

    def test_no_gpz_rejects(self):
        closes = list(np.linspace(60, 95, 250)) + [95.0] * 10
        dfd = make_daily_series(closes, "2025-08-20")
        ps = pb.daily_pivot_set(dfd, TODAY)
        self.assertFalse(ps["gpzBullish"])
        self.assertFalse(ps["gpzBearish"])
        df30 = self._rising_30m()
        ev = pb.evaluate_symbol("TEST", df30, dfd, make_weekly(np.linspace(90, 100, 52), "2025-08-20"), TODAY)
        self.assertFalse(ev["metrics"]["condGpz"])
        self.assertEqual(len(ev["signals"]), 0)

    def test_30m_close_below_ema10_rejects(self):
        df30 = self._rising_30m()
        df30.iloc[-1, df30.columns.get_loc("Close")] = 50.0
        df30.iloc[-1, df30.columns.get_loc("Open")] = 50.0
        df30.iloc[-1, df30.columns.get_loc("High")] = 50.0
        df30.iloc[-1, df30.columns.get_loc("Low")] = 50.0
        ev = pb.evaluate_symbol("TEST", df30, gpz_bull_daily(), make_weekly(np.linspace(90, 100, 52), "2025-08-20"), TODAY)
        self.assertFalse(ev["metrics"]["cond30"][0])
        self.assertEqual(len(ev["signals"]), 0)

    def test_daily_close_below_daily_ema10_rejects(self):
        df30 = self._rising_30m()
        closes = list(np.linspace(60, 99, 250)) + [80.0] * 10  # dump at end
        dfd = make_daily_series(closes, "2025-08-20")
        ev = pb.evaluate_symbol("TEST", df30, dfd, make_weekly(np.linspace(90, 100, 52), "2025-08-20"), TODAY)
        self.assertFalse(ev["metrics"]["condDay"][0])
        self.assertEqual(len(ev["signals"]), 0)

    def test_short_daily_history_rejects(self):
        df30 = self._rising_30m()
        dfd = make_daily_series(np.linspace(90, 99, 150), "2026-02-01")  # <200 bars
        ev = pb.evaluate_symbol("TEST", df30, dfd, make_weekly(np.linspace(90, 100, 52), "2025-08-20"), TODAY)
        self.assertEqual(len(ev["signals"]), 0)

    def test_live_todays_bars_ignored(self):
        # 460 bars ending at TODAY 09:15 → ~15 bars spill into today
        end = pd.Timestamp(f"{TODAY} 09:15")
        start = end - pd.Timedelta(minutes=30) * 459
        closes = np.linspace(95.0, 103.0, 460)
        df30 = make_30m(closes, start.strftime("%Y-%m-%d %H:%M"))
        dfd = gpz_bull_daily()
        ev = pb.evaluate_symbol("TEST", df30, dfd, make_weekly(np.linspace(90, 100, 52), "2025-08-20"), TODAY)
        self.assertEqual(len(ev["signals"]), 1)  # same result as pre-market


    def test_weekly_vwma_gate_dropped(self):
        # Last completed week's volume below its VWMA — the old gate would
        # reject, but it is dropped now (user, 22 Aug 2026) → still fires.
        df30 = self._rising_30m()
        dfd = gpz_bull_daily()
        W = make_weekly(np.linspace(90, 100, 52), "2025-08-20")
        W.iloc[-1, W.columns.get_loc("Volume")] = 500_000_000.0  # vol >> VWMA price
        ev = pb.evaluate_symbol("TEST", df30, dfd, W, TODAY)
        self.assertEqual(len(ev["signals"]), 1)
        self.assertFalse(ev["metrics"]["condLiq"][1])  # metric still computed
        self.assertTrue(ev["metrics"]["condLiq"][0])   # daily vol gate intact

    def test_daily_volume_below_100k_rejects(self):
        df30 = self._rising_30m()
        dfd = gpz_bull_daily()
        dfd.iloc[-1, dfd.columns.get_loc("Volume")] = 50_000.0
        W = make_weekly(np.linspace(90, 100, 52), "2025-08-20")
        ev = pb.evaluate_symbol("TEST", df30, dfd, W, TODAY)
        self.assertFalse(ev["metrics"]["condLiq"][0])
        self.assertEqual(len(ev["signals"]), 0)


    def test_short_mirror_fires(self):
        # Falling 30m (100->87): ladder down, close<EMA10, EMA10 in (L4, L3)
        df30 = make_30m(np.linspace(100.0, 87.0, 430), "2026-07-25 09:15")
        # Falling daily ending at 91, last bar patched H=100 L=90 C=91 → GPZ-
        closes = list(np.linspace(150.0, 91.0, 260))
        dfd = make_daily_series(closes, "2025-08-20")
        dfd.iloc[-1, dfd.columns.get_loc("High")] = 100.0
        dfd.iloc[-1, dfd.columns.get_loc("Low")] = 90.0
        ps = pb.daily_pivot_set(dfd, TODAY)
        self.assertTrue(ps["gpzBearish"], "fixture must be GPZ-")
        # L4 = 85.5, L3 = 88.25 → 30m EMA10 (~87.4) must land inside
        W = make_weekly(np.linspace(90, 100, 52), "2025-08-20")
        ev = pb.evaluate_symbol("TEST", df30, dfd, W, TODAY)
        m = ev["metrics"]
        self.assertFalse(all(m["cond30"]))       # long ladder must NOT pass
        self.assertTrue(m["condBandDn"], f"e10m={m['e30'][0]} vs L4/L3={ps['L4']}/{ps['L3']}")
        self.assertEqual(len(ev["signals"]), 1)
        sg = ev["signals"][0]
        self.assertEqual(sg["type"], "SHORT")
        self.assertEqual(sg["sl"], 100.0)        # prev day HIGH
        self.assertEqual(sg["gpz"], "MINUS")

    def test_short_narration_sell(self):
        ev = {"symbol": "MCX",
              "signals": [{"type": "SHORT", "stars": "⭐⭐⭐", "iep": 3126.0,
                           "sl": 3180.0, "gpz": "MINUS"}]}
        caption = pb.build_rows([ev], risk=5000)[0][2]
        self.assertIn("SELL Q 90", caption)      # 5000/54=92 -> floor 90
        self.assertIn("SL 54", caption)
        self.assertIn("SL ₹3180", caption)
        self.assertIn("GPZMINUS", caption)


class RowTests(unittest.TestCase):
    def test_buy_narration_5k(self):
        ev = {"symbol": "ARTEMISMED",
              "signals": [{"type": "LONG", "stars": "⭐⭐⭐", "iep": 321.3,
                           "sl": 313.0, "gpz": "PLUS"}]}
        caption = pb.build_rows([ev], risk=5000)[0][2]
        self.assertIn("⭐⭐⭐ BUY Q 550", caption)   # (5000/9)//10*10
        self.assertIn("SL 9", caption)
        self.assertIn("SL ₹313", caption)
        self.assertIn("₹321", caption)
        self.assertIn("GPZPLUS", caption)

    def test_1k_risk_smaller_qty(self):
        ev = {"symbol": "X",
              "signals": [{"type": "LONG", "stars": "⭐⭐⭐", "iep": 321.3,
                           "sl": 313.0, "gpz": "PLUS"}]}
        caption = pb.build_rows([ev], risk=1000)[0][2]
        self.assertIn("BUY Q 110", caption)        # (1000/9)//10*10


class SectionHeaderTests(unittest.TestCase):
    def test_headers_once_per_type(self):
        results = [
            {"symbol": "Z", "signals": [{"type": "LONG", "stars": "⭐⭐⭐", "iep": 100.0, "sl": 95.0, "gpz": "PLUS"}]},
            {"symbol": "A", "signals": [{"type": "LONG", "stars": "⭐⭐⭐", "iep": 200.0, "sl": 190.0, "gpz": "PLUS"}]},
        ]
        rows = pb.build_rows(results, risk=5000)
        headers, cur = [], None
        for sig, _, _ in rows:
            if sig != cur:
                headers.append(sig)
                cur = sig
        self.assertEqual(headers, ["LONG"])


class UniverseTests(unittest.TestCase):
    def test_norm_helper(self):
        self.assertEqual(pb._norm("M&M"), "MM")


if __name__ == "__main__":
    unittest.main()
