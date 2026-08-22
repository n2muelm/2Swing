#!/usr/bin/env python3
"""Unit tests for publish_merged_2swing.py — 4-desk order and 1:1 caption formats."""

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
    "###⭐⭐⭐ TEST 🟢 AI-row",
    "NSE:AITEST",
    "###" + "🔶" * 23,
    "###2Swing",
    "###⭐⭐⭐ TEST2 🟢 SWING-row",
    "NSE:SWTEST",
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
        self.assertEqual(lines, MAIN_PAYLOAD[3:])

    def test_main_desk_missing_mirror(self):
        lines = pub.main_desk_lines({"symbols": []})
        self.assertEqual(len(lines), 1)
        self.assertIn("pending", lines[0])

    def test_split_main_desk_fourth_desk_is_full_tape(self):
        ai, swing = pub.split_main_desk(MAIN_PAYLOAD[3:])
        # AI region: header + row(s); ⚠ trailing separator before '###2Swing' is dropped
        self.assertEqual(ai, ["###🧪 AI · stage2 + coil + dry + ≥12 + RS",
                              "###⭐⭐⭐ TEST 🟢 AI-row", "NSE:AITEST"])
        # Swing tape starts exactly at the '###2Swing' section header
        self.assertEqual(swing, MAIN_PAYLOAD[8:])

    def test_split_main_desk_no_ai(self):
        ai, swing = pub.split_main_desk(["###2Swing", "###row", "NSE:X"])
        self.assertEqual(ai, [])
        self.assertEqual(swing, ["###2Swing", "###row", "NSE:X"])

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
    def test_four_desk_order(self):
        payload = pub.compose(
            [("NSE:A", "EXP2-ROW")],
            [("NSE:B", "EXP-ROW")],
            ["###🧪 AI · hdr", "###AI-ROW", "NSE:C"],
            ["###2Swing", "###SWING-ROW", "NSE:D"],
            5000,
        )
        joined = "\n".join(payload)
        i1 = joined.index("###1️⃣ 2Swing-exp2")
        i2 = joined.index("###2️⃣ 2Swing-Exp")
        i3 = joined.index("###3️⃣ 2Swing-AI")
        i4 = joined.index("###4️⃣ 2Swing")
        self.assertTrue(i1 < i2 < i3 < i4, "order must be exp2 → Exp → AI → 2Swing")
        self.assertTrue(
            joined.index("EXP2-ROW") < joined.index("EXP-ROW") < joined.index("AI-ROW") < joined.index("SWING-ROW")
        )
        seps = [x for x in payload if x.startswith("###🔶")]
        self.assertEqual(len(seps), len(set(seps)), "separators must be unique")
        # the "most stocks" note marks the last desk header
        self.assertTrue(any("###4️⃣" in x for x in payload))
        self.assertTrue(any("most stocks" in x for x in payload))

    def test_empty_desk_notes(self):
        payload = pub.compose([], [], [], ["###2Swing", "###X"], 5000)
        self.assertIn("###0 doji-retest × VCP 11/12 setups right now", payload)
        self.assertIn("###0 RS-VCP setups right now (regime gate may be closed)", payload)
        self.assertIn("###0 AI picks today (waiting on today's 2Swing main run)", payload)

    def test_compose_for_account_uses_account_sized_tape(self):
        data = {"tvPayload": MAIN_PAYLOAD}
        p = pub.compose_for_account([("NSE:A", "R")], [], data, "TradingView Account 1")
        self.assertIn("###⭐⭐⭐ TEST2 🟢 SWING-row", p)
        self.assertIn("###⭐⭐⭐ TEST 🟢 AI-row", p)


if __name__ == "__main__":
    unittest.main()
