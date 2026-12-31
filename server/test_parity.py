import io
import json
import os
import unittest

from PIL import Image, ImageDraw

import decode
from analyze import keys
from check_drafts import publisher, verify_press

ENGINE = os.getenv("HIGI_QA_ENGINE")
ROWS = ["............." if y % 2 == 0 else ".#.#.#.#.#.#." for y in range(13)]


def image(edits=()):
    im = Image.new("RGB", (840, 840), "white")
    draw = ImageDraw.Draw(im)
    for y, row in enumerate(ROWS):
        for x, cell in enumerate(row):
            black = (cell == "#") != ((x, y) in edits)
            draw.rectangle(
                (30 + x * 60, 30 + y * 60, 90 + x * 60, 90 + y * 60),
                fill="black" if black else None,
                outline="black",
                width=3,
            )
    buf = io.BytesIO()
    im.save(buf, "PNG")
    return buf.getvalue()


def article(typo=False):
    paragraphs = []
    for direction, title in zip("HV", ["מאוזן:", "מאונך:"], strict=True):
        numbers = [k[1:] for k in keys(ROWS)[direction]]
        section = "." + numbers[0] + " טקסט לבדיקה"
        for n in numbers[1:]:
            section += " \u202a." + n + " (13)\u202c טקסט לבדיקה"
        section += " (8)" if typo and direction == "V" else " (13)"
        paragraphs.extend(
            [{"type": "title", "text": title}, {"type": "text", "text": section}]
        )
    paragraphs.append({"type": "image", "imageId": "testGridImage123"})
    return json.dumps({"paragraphs": paragraphs}).encode()


class Guard(unittest.TestCase):
    def test_no_grid(self):
        with self.assertRaises(ValueError):
            publisher(None, "json", article(), ROWS)

    def test_duplicate_direction(self):
        data = json.loads(article())
        data["paragraphs"] += data["paragraphs"][:2]
        with self.assertRaisesRegex(ValueError, "ambiguous section"):
            verify_press(None, b"", json.dumps(data), ROWS)


@unittest.skipUnless(ENGINE, "rebuilt Kotlin helper required")
class Parity(unittest.TestCase):
    def test_annotated_boundary(self):
        data = json.loads(article())
        second = keys(ROWS)["H"][1][1:]
        section = data["paragraphs"][1]
        section["text"] = section["text"].replace(
            "\u202a." + second + " (13)\u202c", "(13)(מ) ." + second, 1
        )
        clues = publisher(ENGINE, "json", json.dumps(data), ROWS, image())
        self.assertIn("(מ)", clues["H_1"])
        self.assertIn("H_" + second, clues)

    def test_press_valid(self):
        self.assertEqual(len(publisher(ENGINE, "json", article(), ROWS, image())), 14)

    def test_no_repair_for_typo(self):
        with self.assertRaisesRegex(ValueError, "unverified"):
            verify_press(ENGINE, image(), article(True), ROWS)

    def test_independent_grid_disagrees(self):
        with self.assertRaisesRegex(ValueError, "unverified"):
            verify_press(ENGINE, image(), article(), ROWS[::-1][1:])

    def test_unique_repair(self):
        self.assertTrue(
            verify_press(ENGINE, image([(4, 4)]), article(), ROWS)[0].startswith(
                "VERIFIED auto_repaired"
            )
        )

    def test_two_black_cells(self):
        status, _ = verify_press(ENGINE, image([(4, 4), (8, 8)]), article(), ROWS)
        self.assertEqual(status, "VERIFIED auto_repaired_unique_minimal_grid")

    def test_three_black_cells(self):
        with self.assertRaisesRegex(ValueError, "unverified"):
            verify_press(ENGINE, image([(2, 2), (4, 4), (8, 8)]), article(), ROWS)

    def test_links(self):
        lengths = decode.slots(ROWS)
        text = {k: "מבחן (13)" for k in lengths}
        primary, second = keys(ROWS)["H"][:2]
        text[primary] = f'עם "{second[1:]} מאוזן": בדיקה (13,13)'
        text[second] = f'ראו "{primary[1:]} מאוזן"'
        flags, links = decode.assess(text, ROWS, ENGINE)
        self.assertEqual(flags, {})
        self.assertEqual(set(links[0]["members"]), {primary, second})
        self.assertEqual(links[0]["printed"], 26)
        text[primary] = text[primary].replace("(13,13)", "(13,12)")
        self.assertEqual(
            decode.assess(text, ROWS, ENGINE)[0][second], "unresolved_reference"
        )

    def test_wrong_link_advances_provider_then_stops(self):
        expected = keys(ROWS)
        main, other = expected["H"][:2]

        def reply(model, _request):
            gem = model == decode.MODELS[1]
            fields = ("horizontal", "vertical") if gem else ("across", "down")
            part = "text" if gem else "clue"
            data = {}
            for d, field in zip("HV", fields, strict=True):
                items = []
                for key in expected[d]:
                    text = "דוגמה (13)"
                    if key == main:
                        text = f'עם "{other[1:]} מאוזן" מבחן (13,{13 if gem else 12})'
                    if key == other:
                        text = f'ראו "{main[1:]} מאוזן"'
                    items.append({"number": int(key[1:]), part: text})
                data[field] = items
            if not gem:
                return data
            return {
                "candidates": [
                    {
                        "finishReason": "STOP",
                        "content": {"parts": [{"text": json.dumps(data)}]},
                    }
                ]
            }

        text, attempts = decode.chain(
            expected, b"fixture", reply, decode.slots(ROWS), engine=ENGINE, rows=ROWS
        )
        self.assertEqual(
            attempts, [[decode.MODELS[0], "rejected"], [decode.MODELS[1], "accepted"]]
        )
        self.assertTrue(text[main].endswith("(13,13)"))
