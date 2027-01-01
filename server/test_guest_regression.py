"""Synthetic, offline regression fixtures; no puzzle contents or provider calls."""
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image
import analyze
import decode
from test_parity import ROWS

ENGINE = os.getenv("HIGI_QA_ENGINE")


class Annotation(unittest.TestCase):
    def test_all_models_keep_annotation(self):
        for model in decode.MODELS:
            gem = model.startswith("gemini")
            field = "horizontal" if gem else "across"
            key = "text" if gem else "clue"
            text = 'בדיקה (3,4) [ש"כ]'
            root = {field: [{"number": 1, key: text, "length": "3,4"}]}
            expected = {"H": ["H1"], "V": []}
            self.assertEqual(decode.parse_root(model, expected, root, "", (), False),
                             {"H1": text})
            self.assertEqual(decode.warnings({"H1": text}, {"H1": 7}), {})
            self.assertEqual(decode.warnings({"H1": text}, {"H1": 8}),
                             {"H1": "length_mismatch"})
            root[field][0]["length"] = "4,3"
            with self.assertRaisesRegex(ValueError, "conflict"):
                decode.parse_root(model, expected, root, "", (), False)

    def test_arbitrary_suffix_not_length(self):
        for suffix in ("טקסט", "[לא ידוע]", "(2027)"):
            self.assertEqual(decode.warnings({"H1": "בדיקה (3,4) " + suffix}, {"H1": 7}),
                             {"H1": "missing_length"})

    def test_maariv_reorder_preserves_annotation(self):
        text = 'בדיקה (3,4) [ש"כ]'
        root = {"across": [{"number": 1, "clue": text, "length": "3,4"}]}
        parsed = decode.parse_root(decode.MODELS[0], {"H": ["H1"], "V": []},
                                   root, decode.MAARIV, (), False)
        self.assertEqual(parsed["H1"], 'בדיקה (4,3) [ש"כ]')

    def test_rejection_diagnostics(self):
        diagnostics = []
        decode.chain({"H":["H1"], "V":[]}, b"x", lambda m,r: {"error":"private"},
                     {"H1": 7}, diagnostics=diagnostics)
        self.assertEqual(len(diagnostics), 4)
        self.assertTrue(all(x["stage"] == "response_schema" for x in diagnostics))
        self.assertNotIn("private", json.dumps(diagnostics))


@unittest.skipUnless(ENGINE, "private QA engine")
class Compound(unittest.TestCase):
    def test_parenthesized_reference_needs_verified_link(self):
        expected = analyze.keys(ROWS)
        main, other = expected["H"][:2]
        text = {k: "בדיקה (13)" for k in decode.slots(ROWS)}
        text[main] = f'עם {other[1:]} מאוזן: בדיקה (13,13) [ש"כ]'
        text[other] = f'(ראו {main[1:]} מאוזן)'
        original = text.copy()
        flags, groups = decode.assess(text, ROWS, ENGINE)
        self.assertFalse(flags)
        self.assertEqual(set(groups[0]["members"]), {main, other})
        self.assertEqual(text, original)
        text[main] = text[main].replace("13,13", "13,12")
        self.assertTrue(decode.assess(text, ROWS, ENGINE)[0])
        text = original | {other: "(ראו 999 מאוזן)"}
        self.assertTrue(decode.assess(text, ROWS, ENGINE)[0])
        self.assertEqual(decode.validation_text("(ראו 1 מאוזן) וזו הגדרה"), "(ראו 1 מאוזן) וזו הגדרה")

    def test_all_provider_schemas(self):
        expected = analyze.keys(ROWS)
        main, other = expected["H"][:2]
        text = {k: "בדיקה (13)" for k in decode.slots(ROWS)}
        text[main] = f'עם {other[1:]} מאוזן: בדיקה (13,13) [ש"כ]'
        text[other] = f'(ראו {main[1:]} מאוזן)'
        for winner in decode.MODELS:
            def transport(model, req):
                if model != winner:
                    raise TimeoutError
                gem = model.startswith("gemini")
                fields = ("horizontal","vertical") if gem else ("across","down")
                key = "text" if gem else "clue"
                root = {f: [{"number":int(k[1:]), key:text[k]} for k in expected[d]]
                        for d,f in zip("HV", fields)}
                return {"candidates":[{"finishReason":"STOP","content":{"parts":[{"text":json.dumps(root)}]}}]} if gem else root
            out, attempts = decode.chain(expected, b"fixture", transport, decode.slots(ROWS),
                                         engine=ENGINE, rows=ROWS)
            self.assertEqual(out, text)
            self.assertEqual(attempts[-1], [winner, "accepted"])


class Geometry(unittest.TestCase):
    def test_extension_only_guest(self):
        grid = {"bounds":[0,0,400,400]}
        from sources import REQUIRED
        for series in REQUIRED:
            original = analyze.zones(series, grid, 1000, 1000)
            extended = analyze.zones(series, grid, 1000, 1000, guest_extended=True)
            if series == "GUEST_AVISHAI":
                self.assertEqual(original["H"][0][-1], 850)
                self.assertEqual(extended["H"][0][-1], 940)
            else:
                self.assertEqual(original, extended)
