#!/usr/bin/env python3
"""Unit tests for publish_merged_2swing.py — 7-section order (user, 08 Sep 2026:
doji-retest FIRST) and 1:1 caption formats."""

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
    def test_exp2_caption_clean_format(self):
        # 08 Sep 2026 (user): plain ⭐⭐⭐ (max 3), SL with (EMAxx) label, no clutter
        rows = pub.build_exp2_rows({"hits": [EXP2_HIT]})
        self.assertEqual(len(rows), 1)
        ticker, caption = rows[0]
        self.assertEqual(ticker, "NSE:MUNJALAU")
        self.assertTrue(caption.startswith("⭐⭐⭐ 🟢 BUY Q"))
        self.assertIn("SL ₹ 112 (EMA", caption)
        self.assertNotIn("EMA10-DOJI", caption)
        self.assertNotIn("🔥", caption)
        self.assertNotIn("x12", caption)
        self.assertTrue(caption.endswith("MUNJALAU"))

    def test_exp2_doji_and_retest_same_clean_caption(self):
        # no 🔥/⭐ DOJI-vs-RETEST marker in narration (section header says it all)
        hit = dict(EXP2_HIT, retest={k: v for k, v in EXP2_HIT["retest"].items() if k != "doji"})
        rows = pub.build_exp2_rows({"hits": [hit]})
        self.assertIn("⭐⭐⭐ 🟢 BUY Q", rows[0][1])
        self.assertNotIn("EMA10-RETEST", rows[0][1])
        self.assertIn("(EMA", rows[0][1])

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
        lines = pub.main_desk_lines(None)
        self.assertEqual(len(lines), 1)
        self.assertIn("no mirror yet", lines[0])
        lines2 = pub.main_desk_lines({"something": 1})  # truthy data, no tvPayload mirror
        self.assertEqual(len(lines2), 1)
        self.assertIn("pending", lines2[0])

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
    """Order contract (user, 08 Sep 2026):
    1️⃣ 2Swing-exp2 (doji-retest) → 2️⃣ 2Swing ⭐⭐⭐ → 3️⃣ 2Swing ⭐⭐ →
    4️⃣ 2Swing-AI ⭐⭐⭐ → 5️⃣ 2Swing-AI ⭐⭐ → 6️⃣ 2Swing ⭐ → 7️⃣ 2Swing-Exp."""

    TAPE = [
        "###2Swing",
        "###" + "🔶" * 23,
        "###2Swing · ⭐⭐⭐",
        "###CAP3 🟢 row", "NSE:T3",
        "###" + "🔶" * 24,
        "###2Swing · ⭐⭐",
        "###CAP2 🟢 row", "NSE:T2",
        "###" + "🔶" * 25,
        "###2Swing · ⭐",
        "###CAP1 🟢 row", "NSE:T1",
    ]

    AI = [
        "###🧪 AI · stage2 + coil + dry + ≥12 + RS",
        "###" + "🔶" * 24,
        "###🧪 AI · ⭐⭐⭐",
        "###AICAP3 🟢 row", "NSE:A3",
        "###" + "🔶" * 25,
        "###🧪 AI · ⭐⭐",
        "###AICAP2 🟢 row", "NSE:A2",
    ]

    def test_new_seven_section_order(self):
        payload = pub.compose([("NSE:E2", "EXP2-ROW")], [("NSE:E", "EXP-ROW")], self.AI, self.TAPE, 5000)
        joined = "\n".join(payload)
        i1 = joined.index("###1️⃣ 2Swing-exp2")
        i2 = joined.index("###2️⃣ 2Swing · ⭐⭐⭐")
        i3 = joined.index("###3️⃣ 2Swing · ⭐⭐")
        i4 = joined.index("###4️⃣ 2Swing-AI · ⭐⭐⭐")
        i5 = joined.index("###5️⃣ 2Swing-AI · ⭐⭐")
        i6 = joined.index("###6️⃣ 2Swing · ⭐")
        i7 = joined.index("###7️⃣ 2Swing-Exp")
        self.assertTrue(i1 < i2 < i3 < i4 < i5 < i6 < i7,
                        "order must be doji → 2Swing 3★ → 2★ → AI 3★ → AI 2★ → 2Swing 1★ → Exp")
        self.assertTrue(
            joined.index("EXP2-ROW") < joined.index("NSE:T3") < joined.index("NSE:T2")
            < joined.index("NSE:A3") < joined.index("NSE:A2") < joined.index("NSE:T1")
            < joined.index("EXP-ROW"),
            "stocks must follow the 08 Sep sequence (doji first)",
        )
        seps = [x for x in payload if x.startswith("###🔶")]
        self.assertEqual(len(seps), len(set(seps)), "separators must be unique")

    def test_dedupe_first_section_wins(self):
        ai = self.AI + ["###" + "🔶" * 26, "###AIDUP 🟢 row", "NSE:T3"]
        payload = pub.compose([], [], ai, list(self.TAPE), 5000)
        # NSE:T3 exists in 2️⃣ (tape 3★) AND in AI — only the 2️⃣ copy may survive
        self.assertEqual(payload.count("NSE:T3"), 1)
        joined = "\n".join(payload)
        self.assertTrue(joined.index("NSE:T3") < joined.index("###4️⃣ 2Swing-AI · ⭐⭐⭐"))

    def test_dedupe_doji_section_wins_over_tape(self):
        # doji is 1️⃣ now — a symbol in BOTH doji and the main tape must appear
        # only once, in the doji section (first-section-wins).
        payload = pub.compose([("NSE:T3", "DOJI-ROW")], [], [], list(self.TAPE), 5000)
        self.assertEqual(payload.count("NSE:T3"), 1)
        joined = "\n".join(payload)
        self.assertTrue(joined.index("NSE:T3") < joined.index("###2️⃣ 2Swing · ⭐⭐⭐"),
                        "doji copy must come first")
        self.assertIn("DOJI-ROW", joined)

    def test_empty_desk_notes(self):
        payload = pub.compose([], [], [], [], 5000)
        for note in ("###0 2Swing ⭐⭐⭐ picks right now",
                     "###0 2Swing ⭐⭐ picks right now",
                     "###0 AI ⭐⭐⭐ picks today (waiting on today's 2Swing main run)",
                     "###0 AI ⭐⭐ picks today (waiting on today's 2Swing main run)",
                     "###0 2Swing ⭐ picks right now",
                     "###0 doji-retest × VCP 11/12 setups right now",
                     "###0 RS-VCP setups right now (regime gate may be closed)"):
            self.assertIn(note, payload)

    def test_no_star_headers_fallback_verbatim(self):
        # no '###2Swing · ⭐⭐⭐'-style split headers → whole tape in 1️⃣, whole AI in 3️⃣
        payload = pub.compose(
            [("NSE:A", "EXP2-ROW")],
            [("NSE:B", "EXP-ROW")],
            ["###🧪 AI · hdr", "###AI-ROW", "NSE:C"],
            ["###2Swing", "###SWING-ROW", "NSE:D"],
            5000,
        )
        joined = "\n".join(payload)
        self.assertTrue(joined.index("###SWING-ROW") < joined.index("###4️⃣ 2Swing-AI · ⭐⭐⭐"))
        self.assertTrue(joined.index("###AI-ROW") < joined.index("###5️⃣ 2Swing-AI · ⭐⭐"))
        self.assertTrue(joined.index("EXP2-ROW") < joined.index("###2️⃣ 2Swing · ⭐⭐⭐"))
        self.assertTrue(joined.index("EXP2-ROW") < joined.index("EXP-ROW"))

    def test_compose_for_account_uses_account_sized_tape(self):
        data = {"tvPayload": MAIN_PAYLOAD}
        p = pub.compose_for_account([("NSE:A", "R")], [], data, "TradingView Account 1")
        self.assertIn("###⭐⭐⭐ TEST2 🟢 SWING-row", p)
        self.assertIn("###⭐⭐⭐ TEST 🟢 AI-row", p)


    def test_compose_header_has_total_stocks(self):
        # 08 Sep 2026: 'Last updated' line must carry the total stock count
        exp2_rows = [("NSE:AAA", "c1"), ("NSE:BBB", "c2")]
        exp_rows = [("NSE:CCC", "c3")]
        p = pub.compose(exp2_rows, exp_rows, [], [], risk=5000)
        self.assertIn("Last updated", p[0])
        self.assertIn("· Total Stocks 3", p[0])

    def test_compose_failed_desk_shows_warning(self):
        # 08 Sep 2026 merge: a crashed desk must show a visible ⚠️ line, not a silent zero
        p = pub.compose([], [], [], [], risk=5000, failed=["2Swing-exp2"])
        self.assertTrue(any("⚠️ 2Swing-exp2 desk FAILED" in l for l in p))

    def test_compose_failed_main_desk_shows_warning(self):
        p = pub.compose([], [], [], [], risk=5000, failed=["2Swing"])
        self.assertTrue(any("⚠️ 2Swing main desk FAILED" in l for l in p))

    def test_load_local_desk_data_all_missing(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            exp2, exp, main_d, failed = pub.load_local_desk_data(d)
            self.assertIsNone(exp2)
            self.assertEqual(sorted(failed), sorted([pub.DESK_EXP2_NAME, pub.DESK_EXP_NAME, "2Swing"]))

    def test_load_local_desk_data_present(self):
        import json, tempfile
        from datetime import datetime, timedelta, timezone
        fresh_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        fresh_ist = (datetime.now(timezone.utc) + timedelta(hours=5, minutes=30)).strftime("%d.%m.%y %I:%M %p IST")
        with tempfile.TemporaryDirectory() as d:
            with open(f"{d}/{pub.EXP_RESULTS_FILE}", "w") as f:
                json.dump({"generatedAt": fresh_iso, "hits": []}, f)
            with open(f"{d}/{pub.RSVCP_RESULTS_FILE}", "w") as f:
                json.dump({"generatedAt": fresh_iso, "symbols": []}, f)
            with open(f"{d}/{pub.MAIN_RESULTS_PATH}", "w") as f:
                json.dump({"lastUpdated": fresh_ist, "tvPayload": ["###x"]}, f)
            exp2, exp, main_d, failed = pub.load_local_desk_data(d)
            self.assertEqual(failed, [])
            self.assertEqual(main_d["tvPayload"], ["###x"])

    def test_load_local_desk_data_stale_marks_failed(self):
        """A desk file older than STALE_AFTER_HOURS means the desk was SKIPPED
        this run (an earlier step failed and GH Actions skipped the rest).
        It must be marked FAILED — never published as fresh (a stale list
        under a new 'Last updated' timestamp would be a silent regression)."""
        import json, tempfile
        from datetime import datetime, timedelta, timezone
        old_iso = (datetime.now(timezone.utc) - timedelta(hours=9)).strftime("%Y-%m-%dT%H:%M:%SZ")
        with tempfile.TemporaryDirectory() as d:
            with open(f"{d}/{pub.EXP_RESULTS_FILE}", "w") as f:
                json.dump({"generatedAt": old_iso, "hits": []}, f)
            with open(f"{d}/{pub.RSVCP_RESULTS_FILE}", "w") as f:
                json.dump({"generatedAt": old_iso, "symbols": []}, f)
            with open(f"{d}/{pub.MAIN_RESULTS_PATH}", "w") as f:
                json.dump({"lastUpdated": "01.01.26 12:00 AM IST", "tvPayload": ["###x"]}, f)
            exp2, exp, main_d, failed = pub.load_local_desk_data(d)
            self.assertIsNone(exp2)
            self.assertIsNone(exp)
            self.assertIsNone(main_d)
            self.assertEqual(sorted(failed), sorted([pub.DESK_EXP2_NAME, pub.DESK_EXP_NAME, "2Swing"]))


if __name__ == "__main__":
    unittest.main()
