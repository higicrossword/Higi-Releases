import json
import os
import subprocess
import unittest
from pathlib import Path
from unittest.mock import patch

import decode as d
import length_ocr as ocr
from test_decode import EXPECTED, LENGTHS, mock


class Evidence(unittest.TestCase):
    def test_independent(self):
        self.assertEqual(ocr.consensus([".(4,3) ab", "(4,3)", "noise"]), [4, 3])
        for third in ["(3,4)", "(7)"]:
            self.assertIsNone(ocr.consensus(["(4,3)", "(4,3)", third]))
        self.assertIsNone(ocr.consensus(["7(4,3)", "(4,3)", "(4,3"]))

    def test_safe_edits(self):
        text = {
            "H1": "טקסט (מ) (3.4):",
            "H2": "טקסט (4,3)",
            "V1": "קצה (65);",
            "V2": "קטע ש6)",
            "V3": "ידני (5):",
            "V4": "ראה 1",
            "V5": "מלל (4,3):",
        }
        original = text.copy()
        result = {"manual": ["V3"], "segments": {k: [[], []] for k in text}}
        sizes = {k: 7 for k in text}
        sizes["V1"] = 5
        sizes["V2"] = 6
        flags = d.warnings(text, sizes)
        with patch.object(
            ocr,
            "read_edges",
            return_value={"H1": [3, 4], "V1": [5], "V2": [6], "V5": [3, 4]},
        ) as read:
            evidence = ocr.review(Path("."), result, text, flags, sizes)
            files = read.call_args.args[0]
            self.assertEqual(set(files), {"H1", "V1", "V2", "V5"})
            self.assertEqual(files["H1"], Path("H1-1.png"))
        self.assertEqual(text, original | {"H1": "טקסט (מ) (3,4)", "V1": "קצה (5)"})
        self.assertEqual(evidence["H1"]["original"], original["H1"])
        self.assertFalse(evidence["V2"]["applied"])

    def test_no_guess(self):
        for fail in [
            FileNotFoundError(),
            subprocess.TimeoutExpired("ocr", 1),
            lambda files: {"H1": [4]},
        ]:
            with patch.object(ocr, "read_edges", side_effect=fail):
                text = {"H1": "משהו (4)"}
                self.assertFalse(
                    ocr.review(
                        Path("."),
                        {"segments": {"H1": [[]]}},
                        text,
                        {"H1": "length_mismatch"},
                        LENGTHS,
                    )
                )
                self.assertEqual(text["H1"], "משהו (4)")


class Contract(unittest.TestCase):
    def reply(self, count=1, **changes):
        body = mock(d.MODELS[1])
        part = body["candidates"][0]["content"]["parts"][0]
        root = json.loads(part["text"])
        root["printed_counts"] = {"horizontal": count, "vertical": 1}
        root["horizontal"][0].update(
            text="הגדרה (מ)", lengths_right_to_left=[4, "3"], printed_lengths=[3, 4]
        )
        root["horizontal"][0].update(changes)
        root["vertical"][0].update(text="דוגמה", word_lengths_rtl=[3])
        part["text"] = json.dumps(root)
        return body

    def test_verified(self):
        self.assertEqual(
            d.parse_response(d.MODELS[1], EXPECTED, self.reply()),
            {"H1": "הגדרה (מ) (3,4)", "V1": "דוגמה (3)"},
        )

    def test_conflict_falls_through(self):
        for bad in [
            {"count": 2},
            {"printed_lengths": []},
            {"printed_lengths": [4, 3]},
            {"text": "הגדרה (4.3)"},
            {"lengths_right_to_left": [True, 3]},
        ]:

            def replay(model, request, bad=bad):
                if model == d.MODELS[1]:
                    return self.reply(**bad)
                if model == d.MODELS[2]:
                    return mock(model)
                raise KeyError()

            _, log = d.chain(EXPECTED, b"fixture", replay, LENGTHS)
            self.assertEqual(
                log[-2:], [[d.MODELS[1], "rejected"], [d.MODELS[2], "accepted"]]
            )

    def test_workers(self):
        for model in d.MODELS[::2]:
            obj = d.request(model, EXPECTED, b"fixture", "GUEST_AVISHAI")
            self.assertFalse(obj["diagnosticModelOverride"])
            self.assertNotIn("title", obj)
            self.assertTrue(
                d.request(model, EXPECTED, b"fixture", d.MAARIV)["title"].startswith(
                    "Maariv:"
                )
            )

    @unittest.skipUnless(os.getenv("HIGI_QA_ENGINE"), "private QA engine")
    def test_real_prompt(self):
        for series in ("GUEST_AVISHAI", d.MAARIV):
            for model, limit in zip(d.MODELS[1::2], [16000, 8192], strict=True):
                req = d.request(
                    model,
                    {"H": ["H10", "H2"], "V": []},
                    b"test",
                    series,
                    os.environ["HIGI_QA_ENGINE"],
                )
                image, part = req["contents"][0]["parts"]
                self.assertIn("inline_data", image)
                self.assertEqual(req["generationConfig"]["maxOutputTokens"], limit)
                for field in [
                    "printed_lengths",
                    "printed_counts",
                    "lengths_right_to_left",
                    "מאוזן: 2, 10",
                    "מאונך: אין",
                ]:
                    self.assertIn(field, part["text"])
                self.assertEqual(
                    "מעריב, עודד רוזן." in part["text"], series == d.MAARIV
                )
