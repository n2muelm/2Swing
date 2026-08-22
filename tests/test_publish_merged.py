#!/usr/bin/env python3
"""Unit tests for publish_merged_2swing.py — desk order and 1:1 caption formats."""

import unittest

import publish_merged_2swing as pub


EXP2_HIT = {
    "symbol": "MUNJALAU",
    "score": 12,
    "retest": {
        "doji": True,
        "ema10": 112.78,
        "low": 112.21,
        "close": 115.13,
        "retestDate": "2026-08-20",
    },
}

EXP_SIGNAL = {
    "symbol": "TITAN",
    "score": 12,
    "rs": 4.5,
    "price": 5080.0,
    "sl": 4968.0,
}

MAIN_PAYLOAD = [
    "###Last updated: 22.08.26 08:46 AM IST",
    "###₹5000 risk per stock",
    "###Order: 🧪 AI first, then 2Swing · ⭐⭐⭐→⭐",
    "###" + "🔶" * 22,
    "###🧪 AI · stage2 + coil + dry + ≥12 + RS",
    "###⭐⭐⭐ TEST 🟢 row",
    "NSE:TEST",
]


class TestDeskRows(unittest.TestCase):
    def test_exp2_caption_matches_locked_format(self):
        rows = pub.build_exp2_rows({"hits": [EXP2_HIT]})
        self.assertEqual(len(rows), 1)
        ticker, caption = rows[0]
        self.assertEqual(ticker, "NSE:MUNJALAU")
        self.assertIn("⭐⭐⭐ 🔥 EMA10-DOJI x12", caption)
        self.assertIn("🟢 BUY Q", caption)
        self.assertIn("EMA10 ₹112.78", caption)
        self.assertTrue(caption.endswith("MUNJALAU"))

    def test_exp2_retest_icon_when_not_doji(self):
        hit = dict(EXP2_HIT)
        hit["retest"] = dict(EXP2_HIT["retest"], doji=False)
        rows = pub.build_exp2_rows({"hits": [hit]})
        self.assertIn("⭐ EMA10-RETEST", rows[0][1])

    def test_exp_caption_matches_rsvcp_format(self):
        rows = pub.build_exp_rows({"signals": [EXP_SIGNAL]})
        self.assertEqual(len(rows), 1)
        ticker, caption = rows[0]
        self.assertEqual(ticker, "NSE:TITAN")
        self.assertTrue(caption.startswith("⭐⭐⭐ RS-VCP 🟢 BUY Q"))
        self.assertIn("x12", caption)
        self.assertIn("RS +4.5%", caption)
        self.assertTrue(caption.endswith("TITAN"))

    def test_empty_data_is_safe(self):
        self.assertEqual(pub.build_exp2_rows(None), [])
        self.assertEqual(pub.build_exp2_rows({}), [])
        self.assertEqual(pub.build_exp_rows(None), [])
        self.assertEqual(pub.build_exp_rows({}), [])


class TestMainDesk(unittest.TestCase):
    def test_main_desk_strips_only_header_trio(self):
        lines = pub.main_desk_lines({"tvPayload": MAIN_PAYLOAD})
        # first three header lines dropped, the main tape kept verbatim
        self.assertEqual(lines, MAIN_PAYLOAD[3:])

    def test_main_desk_missing_mirror(self):
        lines = pub.main_desk_lines({"symbols": []})
        self.assertEqual(len(lines), 1)
        self.assertIn("pending", lines[0])

    def test_account_main_lines_prefers_account_payload(self):
        data = {
            "tvPayload": MAIN_PAYLOAD,
            "tvPayloadsByAccount": {
                "TradingView Account 2": ["###Last updated: x", "###₹1000 risk per stock",
                                          "###Order: z", "###A2-LINE", "NSE:ACC2"]
            },
        }
        a2 = pub.account_main_lines(data, "TradingView Account 2")
        self.assertEqual(a2, ["###A2-LINE", "NSE:ACC2"])
        a1 = pub.account_main_lines(data, "TradingView Account 1")
        self.assertEqual(a1, MAIN_PAYLOAD[3:])


class TestCompose(unittest.TestCase):
    def test_desk_order_and_headers(self):
        payload = pub.compose(
            [("NSE:A", "EXP2-ROW")],
            [("NSE:B", "EXP-ROW")],
            ["###MLINE1", "NSE:C"],
            5000,
        )
        joined = "\n".join(payload)
        i1 = joined.index("2Swing-exp2")
        i2 = joined.index("2Swing-Exp ·")
        i3 = joined.index("###3️⃣ 2Swing ·")
        self.assertTrue(i1 < i2 < i3, "desk order must stay exp2 → Exp → 2Swing")
        # rows present in right order
        self.assertTrue(joined.index("EXP2-ROW") < joined.index("EXP-ROW") < joined.index("###MLINE1"))
        # unique separators (TradingView drops duplicate ### lines)
        seps = [x for x in payload if x.startswith("###🔶")]
        self.assertEqual(len(seps), len(set(seps)))

    def test_empty_desks_show_honest_notes(self):
        payload = pub.compose([], [], ["###X"], 5000)
        self.assertIn("###0 doji-retest × VCP 11/12 setups right now", payload)
        self.assertIn("###0 RS-VCP setups right now (regime gate may be closed)", payload)


if __name__ == "__main__":
    unittest.main()
