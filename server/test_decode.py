import json
import unittest

import decode as d

EXPECTED = {"H": ["H1"], "V": ["V1"]}
LENGTHS = {"H1": 7, "V1": 3}


def mock(model):
    if model.startswith("gemini"):
        value = {
            "horizontal": [{"number": 1, "text": "מילה ראשונה (3,4)"}],
            "vertical": [{"number": 1, "text": "דוגמה (3)"}],
        }
        return {
            "candidates": [
                {
                    "finishReason": "STOP",
                    "content": {"parts": [{"text": json.dumps(value)}]},
                }
            ]
        }
    return {
        "model": model,
        "across": [
            {"number": 1, "clue": "מילה ראשונה", "length": "3,4", "lengthRtl": "4,3"}
        ],
        "down": [{"number": 1, "clue": "דוגמה (3)"}],
    }


class Decode(unittest.TestCase):
    def test_order_and_stop(self):
        for winner in range(4):
            calls = []

            def transport(model, request, calls=calls, winner=winner):
                calls.append(model)
                self.assertTrue(request)
                if len(calls) <= winner:
                    raise TimeoutError
                return mock(model)

            text, history = d.chain(EXPECTED, b"image", transport, LENGTHS)
            self.assertEqual(text["H1"], "מילה ראשונה (3,4)")
            self.assertEqual(calls, list(d.MODELS[: winner + 1]))
            self.assertEqual(history[-1], [calls[-1], "accepted"])

    def test_exhaust(self):
        text, history = d.chain(
            EXPECTED, b"x", lambda m, r: {"error": "invalid"}, LENGTHS
        )
        self.assertEqual((text, len(history)), ({}, 4))

    def test_reject_bad_model_or_schema(self):
        for change in [
            {"down": []},
            {"model": "foreign"},
            {"down": [{"number": 2, "clue": "בדיקה (3)"}]},
        ]:
            with self.assertRaises(ValueError):
                d.parse_response(d.MODELS[0], EXPECTED, mock(d.MODELS[0]) | change)

    def test_duplicate(self):
        body = mock(d.MODELS[0])
        body["across"] *= 2
        with self.assertRaises(ValueError):
            d.parse_response(d.MODELS[0], EXPECTED, body)

    def test_rtl(self):
        body = mock(d.MODELS[0])
        body["across"][0]["lengthRtl"] = "3,4"
        with self.assertRaises(ValueError):
            d.parse_response(d.MODELS[0], EXPECTED, body)

    def test_wrong_sum(self):
        text, history = d.chain(
            EXPECTED, b"x", lambda m, r: mock(m), LENGTHS | {"V1": 4}
        )
        self.assertEqual(text, {})
        self.assertEqual(
            history,
            [
                [d.MODELS[0], "rejected"],
                [d.MODELS[1], "repair"],
                [d.MODELS[1], "rejected"],
                [d.MODELS[2], "rejected"],
                [d.MODELS[3], "rejected"],
            ],
        )

    def test_slots(self):
        rows = ["..#...", "..####", "##...."]
        self.assertEqual(
            d.slots(rows), {"H1": 3, "H2": 2, "V2": 2, "V3": 2, "H4": 2, "H5": 4}
        )

    def test_link(self):
        self.assertEqual(
            d.warnings({"V1": "ראה 3 מאוזן"}, LENGTHS), {"V1": "linked_review"}
        )


class Maariv(unittest.TestCase):
    def test_board_order(self):
        model = d.MODELS[0]
        for source_order in (True, False):
            for lines, field, logical in [
                ([], "3,4", [3, 4]),
                ([], "3,\n4", [4, 3]),
                (["1. מילה ראשונה (4,", "3)"], "3,4", [4, 3]),
                (["1. מילה", "ראשונה (3,4)"], "3,4", [3, 4]),
                (["1. אחרת (4,", "3)"], "3,4", [3, 4]),
            ]:
                reply = mock(model)
                reply["across"][0]["length"] = field
                text = d.parse_response(
                    model, EXPECTED, reply, d.MAARIV, lines, source_order
                )["H1"]
                parts = d.parts(text.split()[-1])
                self.assertEqual(parts if source_order else parts[::-1], logical)
                self.assertEqual(
                    d.parse_response(model, EXPECTED, reply, "GUEST_AVISHAI", lines)[
                        "H1"
                    ],
                    "מילה ראשונה (3,4)",
                )

    def test_fallback_scope(self):
        def provider(model, request):
            if model == d.MODELS[0]:
                self.assertTrue(request["title"].startswith("Maariv:"))
                raise ConnectionError
            self.assertIn("tuple", request["contents"][0]["parts"][-1]["text"])
            return mock(model)

        text, history = d.chain(EXPECTED, b"test", provider, LENGTHS, d.MAARIV)
        self.assertEqual(text["H1"], "מילה ראשונה (3,4)")
        self.assertEqual(len(history), 2)
